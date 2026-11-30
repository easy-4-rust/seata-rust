"""Execute GNU rotation filesystem tests in owned offline Linux containers."""
import argparse,hashlib,json,os,re,shutil,subprocess,time,uuid,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
IMAGE='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--version',choices=['1.99','1.85'],required=True)
    parser.add_argument('--build-json',type=Path,required=True);parser.add_argument('--build-log',type=Path,required=True);args=parser.parse_args()
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/linux-host-log-rotation'/('native_'+token);out.mkdir(parents=True)
    work=Path('D:/codex-builds')/('native-rotation-'+token);work.mkdir()
    commands=[];owned=[];results=[]
    def command(label,argv,check=True):
        value=subprocess.run(list(map(str,argv)),cwd=ROOT,capture_output=True,timeout=180,
            env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',DOCKER_CONFIG='D:/Temp/seata-docker-config'))
        (out/(label+'.stdout')).write_bytes(value.stdout);(out/(label+'.stderr')).write_bytes(value.stderr)
        commands.append(dict(label=label,argv=list(map(str,argv)),exit_code=value.returncode));save(out/'commands.json',commands)
        if check:assert value.returncode==0,(label,value.stderr.decode(errors='replace'))
        return value.stdout
    files=command('inputs',['git','ls-files','--cached','--others','--exclude-standard','--','Cargo.toml','Cargo.lock','crates','third_party','examples/mysql_rm_host']).decode().splitlines()
    files+=['tools/formal-source-junit/native_log_rotation.py','docs/phase-1/mysql-rm-host-log-rotation-contract.md']
    frozen={name:sha(ROOT/name) for name in files};save(out/'source-inputs.json',frozen)
    with zipfile.ZipFile(out/'source-inputs.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(frozen):archive.write(ROOT/name,name)
    shutil.copyfile(__file__,out/'runner.py');shutil.copyfile(args.build_json,out/'build.jsonl');shutil.copyfile(args.build_log,out/'build.log')
    compiler=command('compiler',['rustc','+'+args.version+'.0','-Vv']).decode();assert compiler.startswith('rustc '+args.version+'.0 ')
    rows=[json.loads(line) for line in args.build_json.read_text(encoding='utf-8-sig').splitlines() if line.startswith('{')]
    try:
        for case,target,count,extra in [('integration','structured_log_rotation',7,[]),('original-bytes','seata_observability',1,
            ['log_file_worker::tests::rotation_preserves_original_bytes_at_exact_segment_boundary','--exact'])]:
            matches=[r for r in rows if r.get('executable') and r['target']['name']==target]
            assert len(matches)==1
            binary=Path(matches[0]['executable']);raw=binary.read_bytes();assert raw[:6]==b'\x7fELF\x02\x01'
            markers=set(m.decode() for m in re.findall(rb'rustc version[^\x00\n]*',raw));assert len(markers)==1 and next(iter(markers)).startswith('rustc version '+args.version+'.0 ')
            data=work/case;data.mkdir();name='seata-rotation-native-'+case+'-'+token.lower()
            command(case+'-create',['docker','create','--pull=never','--name',name,'--label','seata.rotation-native='+token,
                '--network','none','--read-only','--pids-limit','128','--memory','256m',
                '--mount',f'type=bind,source={binary.parent},target=/b,readonly','--mount',f'type=bind,source={data},target=/out',
                '-e','SEATA_ROTATION_TEST_ROOT=/out','--entrypoint','/b/'+binary.name,IMAGE,*extra,'--nocapture'])
            owned.append(name)
            initial=json.loads(command(case+'-initial',['docker','inspect',name]))[0]
            assert initial['Image']==IMAGE and initial['Config']['Labels']['seata.rotation-native']==token
            command(case+'-start',['docker','start',name]);assert command(case+'-wait',['docker','wait',name]).strip()==b'0'
            logs=command(case+'-logs',['docker','logs',name]);assert f'test result: ok. {count} passed; 0 failed; 0 ignored;'.encode() in logs
            stopped=json.loads(command(case+'-stopped',['docker','inspect',name]))[0]
            assert stopped['Id']==initial['Id'] and stopped['State']['ExitCode']==0 and not stopped['State']['OOMKilled']
            results.append(dict(case=case,passed=count,binary=str(binary),sha256=sha(binary),compiler_marker=next(iter(markers)),data=str(data),container_id=initial['Id']))
        assert frozen=={name:sha(ROOT/name) for name in frozen}
        save(out/'result.json',dict(status='passed',Rust=args.version,cases=results,actual_linux_tests=8,whole_plan_complete=False))
    finally:
        for name in reversed(owned):
            identity=json.loads(command('cleanup-identity-'+name,['docker','inspect',name]))[0]
            assert identity['Config']['Labels']['seata.rotation-native']==token and identity['Image']==IMAGE
            if identity['State']['Running']:command('stop-'+name,['docker','stop','--time','5',name])
            command('remove-'+name,['docker','rm',name])
        save(out/'cleanup.json',dict(owned_containers_removed=owned,data_retained=str(work)))
        save(out/'catalog.json',{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'})
    print(out,flush=True)


if __name__=='__main__':main()
