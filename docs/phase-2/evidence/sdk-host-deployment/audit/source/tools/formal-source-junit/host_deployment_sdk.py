"""Qualify an opt-in deployment bundle after relocation, without deploying services."""
import hashlib,importlib.util,json,os,re,shutil,subprocess,time,uuid,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
IMAGE='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


def main():
    spec=importlib.util.spec_from_file_location('host_sdk_exporter',ROOT/'tools/export_sdk.py');sdk=importlib.util.module_from_spec(spec);spec.loader.exec_module(sdk)
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/sdk-host-deployment'/token;out.mkdir(parents=True)
    work=Path('E:/codex-builds')/('sdk-host-deployment-'+token);work.mkdir()
    print(out,flush=True)
    def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
    source_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip()
    one=sdk.export(ROOT,work/'sealed',with_host_deployment=True)
    two=sdk.export(ROOT,work/'duplicate',with_host_deployment=True)
    plain=sdk.export(ROOT,work/'default')
    assert not sdk.verify(plain).get('host_deployment',False) and not (plain/'DEPLOYMENT.md').exists()
    assert (one/'sdk-bundle.zip').read_bytes()==(two/'sdk-bundle.zip').read_bytes()
    moved=work/'relocated';moved.mkdir()
    with zipfile.ZipFile(one/'sdk-bundle.zip') as archive:
        assert all((moved/p.filename).resolve().is_relative_to(moved.resolve()) for p in archive.infolist())
        archive.extractall(moved)
    descriptor=sdk.verify(moved);assert descriptor['host_deployment'] is True and descriptor['source_commit']==source_commit
    for name in ['bundle.json','sdk-bundle.zip','DEPLOYMENT.md']:
        shutil.copyfile(one/name,out/name)
    save(out/'default-bundle.json',sdk.verify(plain))
    for name in sdk.HOST_FILES+sdk.HOST_CONFIGS:
        original=subprocess.check_output(['git','show',source_commit+':'+name],cwd=ROOT)
        assert (moved/'sdk'/name).read_bytes()==original
    assert source_commit in (moved/'DEPLOYMENT.md').read_text(encoding='utf-8')
    env={k:v for k,v in os.environ.items() if not k.startswith('SEATA_')}
    for key in ['RUSTC','RUSTDOC','RUSTC_WRAPPER','RUSTC_WORKSPACE_WRAPPER','RUSTFLAGS','CARGO_ENCODED_RUSTFLAGS']:env.pop(key,None)
    env.update(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),TEMP='D:/Temp',TMP='D:/Temp',DOCKER_CONFIG='D:/Temp/seata-docker-config',
        CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[];observations=[]
    def command(label,args,settings):
        with (out/(label+'.stdout')).open('wb') as stdout,(out/(label+'.stderr')).open('wb') as stderr:
            result=subprocess.run(list(map(str,args)),cwd=moved/'sdk',env=settings,stdout=stdout,stderr=stderr,timeout=900)
        commands.append(dict(label=label,argv=list(map(str,args)),cwd=str(moved/'sdk'),exit_code=result.returncode));save(out/'commands.json',commands)
        assert result.returncode==0,(label,(out/(label+'.stderr')).read_bytes()[-2500:])
        return (out/(label+'.stdout')).read_bytes()
    native=env.copy()
    artifacts=work/'artifacts';artifacts.mkdir()
    for platform in ['windows','gnu']:
        for version in ['1.99','1.85']:
            settings=native.copy();tool=version+'.0'
            settings['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
            target=[]
            if platform=='gnu':
                tool='stable' if version=='1.99' else '1.85.0';target=['--target','x86_64-unknown-linux-gnu']
                settings.update(CARGO_TARGET_DIR=str(ROOT.parent/('.seata-linux-runtime-target' if version=='1.99' else '.seata-linux-runtime-target-185')),
                    CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER='D:/Temp/seata-linux-cc.cmd',CC_x86_64_unknown_linux_gnu='D:/Temp/seata-linux-cc.cmd',
                    AR_x86_64_unknown_linux_gnu=str(ROOT.parent/'.seata-node-linux/zig-ar.cmd'),ZIG_GLOBAL_CACHE_DIR=str(ROOT.parent/'.seata-node-linux/zig-global'),ZIG_LOCAL_CACHE_DIR=str(ROOT.parent/'.seata-node-linux/zig-local'))
                if version=='1.85':settings['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS']='--sysroot='+(ROOT.parent/'.seata-linux-185-sysroot').as_posix()
            label=platform+'-'+version
            compiler=command(label+'-rustc',['rustc','+'+tool,'--version'],settings)
            assert ('rustc '+version+'.0 ').encode() in compiler
            raw=command(label+'-build',['cargo','+'+tool,'build','--offline','--locked',*target,'-p','seata-mysql-rm-host','--message-format=json'],settings)
            records=[json.loads(line) for line in raw.splitlines() if line.startswith(b'{')]
            original,=[Path(r['executable']) for r in records if r.get('executable') and r['target']['name']=='seata-mysql-rm-host']
            binary=artifacts/(label+('.exe' if platform=='windows' else '.elf'));shutil.copyfile(original,binary)
            data=binary.read_bytes();assert data[:2]==b'MZ' if platform=='windows' else data[:6]==b'\x7fELF\x02\x01'
            if platform=='windows':args=[binary,'--help']
            else:args=['docker','run','--rm','--pull=never','--label','seata.sdk-host='+token,'--network','none','--read-only','--pids-limit','64','--memory','256m',
                '--mount','type=bind,source='+binary.as_posix()+',target=/host,readonly','--entrypoint','/host',IMAGE,'--help']
            output=command(label+'-help',args,settings)
            assert b'--client-config' in output and b'--host-config' in output and b'"event":"started"' not in output
            tree=command(label+'-features',['cargo','+'+tool,'tree','--offline','--locked',*target,'-p','seata-mysql-rm-host','--edges','normal,features'],settings)
            assert b'experimental_changed_commit' not in tree
            observations.append(dict(platform=platform,version=version,binary=str(binary),sha256=sha(binary),normal_host=True,help_executed=True))
            print('SDK_HOST_PASS '+label,flush=True)
    sdk.verify(moved);sdk.verify(one)
    save(out/'result.json',dict(status='passed',source_commit=source_commit,first=str(one),duplicate=str(two),relocated=str(moved),
        zip_sha256=sha(one/'sdk-bundle.zip'),observations=observations,host_deployment=True,default_profile_unchanged=True,
        database_transactions=0,services_deployed=0,whole_plan_complete=False))
    shutil.copyfile(__file__,out/'executed-runner.py');shutil.copyfile(ROOT/'tools/export_sdk.py',out/'exporter.py')
    save(out/'catalog.json',{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'})
    print('SDK_HOST_DEPLOYMENT_PASS',flush=True)


if __name__=='__main__':main()
