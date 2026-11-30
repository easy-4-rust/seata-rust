"""Export committed SDK sources and qualify the native page executor from a relocated app root."""
import hashlib,importlib.util,json,os,subprocess,time,uuid,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]


def main():
    spec=importlib.util.spec_from_file_location('export_axum_sdk',ROOT/'tools/export_sdk.py');exporter=importlib.util.module_from_spec(spec);spec.loader.exec_module(exporter)
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/rbatis-derived-pagination'/('sdk_'+token);out.mkdir(parents=True)
    (out/'runner.py').write_bytes(Path(__file__).read_bytes())
    work=Path('E:/codex-builds')/('seata-derived-page-sdk-'+token);work.mkdir()
    env={k:v for k,v in os.environ.items() if not k.startswith('SEATA_CONSUMER_MYSQL_')}
    env.update(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),TEMP='D:/Temp',TMP='D:/Temp',CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[];observations=[]
    def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
    def command(label,argv,cwd):
        value=subprocess.run(list(map(str,argv)),cwd=cwd,env=env,capture_output=True,timeout=600)
        (out/(label+'.stdout')).write_bytes(value.stdout);(out/(label+'.stderr')).write_bytes(value.stderr)
        commands.append(dict(label=label,argv=list(map(str,argv)),cwd=str(cwd),exit_code=value.returncode));save(out/'commands.json',commands)
        assert value.returncode==0,(label,value.stderr[-2500:]);return value.stdout
    source_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip()
    first=exporter.export(ROOT,work/'sealed');second=exporter.export(ROOT,work/'duplicate')
    assert (first/'sdk-bundle.zip').read_bytes()==(second/'sdk-bundle.zip').read_bytes()
    relocated=work/'relocated';relocated.mkdir()
    with zipfile.ZipFile(first/'sdk-bundle.zip') as archive:
        assert all((relocated/p.filename).resolve().is_relative_to(relocated.resolve()) for p in archive.infolist());archive.extractall(relocated)
    descriptor=exporter.verify(relocated);assert descriptor['source_commit']==source_commit
    (out/'bundle.json').write_bytes((first/'bundle.json').read_bytes());(out/'sdk-bundle.zip').write_bytes((first/'sdk-bundle.zip').read_bytes())
    (out/'consumer-Cargo.toml').write_bytes((relocated/'app/Cargo.toml').read_bytes());(out/'consumer-main.rs').write_bytes((relocated/'app/src/main.rs').read_bytes())
    save(out/'reproducibility.json',dict(first=str(first),second=str(second),relocated=str(relocated),sha256=sha(first/'sdk-bundle.zip')))
    app=relocated/'app';env['CARGO_TARGET_DIR']=str(ROOT.parent/'.seata-target-nodebug')
    command('initialize-app-lock',['cargo','+1.99.0','check','--offline','--all-features'],app)
    (out/'consumer.Cargo.lock').write_bytes((app/'Cargo.lock').read_bytes())
    for version in ['1.99.0','1.85.0']:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99.0' else '.seata-target-nodebug-185'))
        for profile in ['default','axum']:
            label=version+'-'+profile;features=[] if profile=='default' else ['--features','axum']
            command(label+'-build',['cargo','+'+version,'build','--offline','--locked',*features,'--message-format=json'],app)
            tree=command(label+'-tree',['cargo','+'+version,'tree','--offline','--locked','--edges','normal',*features],app)
            assert (b'seata-axum v0.1.0' in tree)==(profile=='axum') and (b'axum v0.8.9' in tree)==(profile=='axum')
            metadata=json.loads(command(label+'-metadata',['cargo','+'+version,'metadata','--offline','--locked','--format-version=1','--filter-platform','x86_64-pc-windows-msvc',*features],app))
            assert Path(metadata['workspace_root'])==app and len(metadata['workspace_members'])==1
            if profile=='axum':
                adapter,=[p for p in metadata['packages'] if p['name']=='seata-axum'];assert adapter['source'] is None and Path(adapter['manifest_path'])==relocated/'sdk/crates/seata_axum/Cargo.toml'
            output=command(label+'-run',['cargo','+'+version,'run','--offline','--locked',*features],app)
            assert b'SDK_CONSUMER_RBATIS_PAGE_TYPE_OK' in output and b'SDK_CONSUMER_CONTEXT_AND_ORM_OK' in output and (b'SDK_CONSUMER_AXUM_HEADERS_OK' in output)==(profile=='axum')
            observations.append(dict(Rust=version,profile=profile,axum_enabled=profile=='axum',my_sql_probe_executed=False))
    (out/'runner.py').write_bytes(Path(__file__).read_bytes())
    save(out/'result.json',dict(status='passed',source_commit=source_commit,target='x86_64-pc-windows-msvc',observations=observations,reproducible=True,application_root_relocated=True,
        normal_application_import_does_not_enable_axum=True,database_transactions_executed=0,whole_plan_complete=False))
    save(out/'catalog.json',{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'})
    print(out,flush=True)


if __name__=='__main__':main()
