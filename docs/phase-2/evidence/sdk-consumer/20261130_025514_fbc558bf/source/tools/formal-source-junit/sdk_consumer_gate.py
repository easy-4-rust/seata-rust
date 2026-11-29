"""Actual exported independent Cargo workspace, dual toolchains and cold MySQL authentication."""
import datetime,importlib.util,json,os,shutil,subprocess,tomllib,uuid,zipfile
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,IMAGE,PASSWORD,need,put,save,sha,port
from mysql_auth_wire_proxy import AuthProxy
TARGET='x86_64-pc-windows-msvc'

def load_exporter():
    spec=importlib.util.spec_from_file_location('sdk_export_gate',ROOT/'tools/export_sdk.py');value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value

def run():
    stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8];out=ROOT/'docs/phase-2/evidence/sdk-consumer'/stamp;out.mkdir(parents=True)
    work=Path('D:/codex-builds')/('sdk-consumer-'+stamp);work.mkdir();print('SDK_CONSUMER_GATE '+str(out),flush=True)
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',PYTHONDONTWRITEBYTECODE='1',DOCKER_CONFIG='D:/Temp/seata-docker-config',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    for key in ['CARGO_BUILD_TARGET','RUSTC_WRAPPER','RUSTC_WORKSPACE_WRAPPER','RUSTC','RUSTDOC','RUSTFLAGS','CARGO_ENCODED_RUSTFLAGS']:env.pop(key,None)
    commands=[];container=None;proxy=None;exporter=load_exporter()
    inputs=[ROOT/'tools/export_sdk.py',ROOT/'tools/sdk_consumer/main.rs',ROOT/'tools/tests/test_export_sdk.py',ROOT/'docs/phase-2/sdk-consumer-export-contract.md',Path(__file__),ROOT/'tools/formal-source-junit/mysql_auth_wire_proxy.py',ROOT/'tools/formal-source-junit/java_writer_jdbc_profile_tc.py']
    frozen={p.relative_to(ROOT).as_posix():sha(p) for p in inputs};save(out/'source-inputs.json',frozen)
    for name in frozen:put(out/'source'/name,(ROOT/name).read_bytes())
    put(out/'tdd-red.log',Path('D:/Temp/seata-export-red.log').read_bytes());put(out/'zip-mode-red.log',Path('D:/Temp/seata-export-mode-red.log').read_bytes());put(out/'extracted-red.log',Path('D:/Temp/seata-export-extracted-red.log').read_bytes())
    put(out/'standalone-red.log',Path('D:/Temp/seata-export-standalone-red.log').read_bytes())
    def command(label,argv,cwd=ROOT,codes=(0,),extra=None,timeout=600):
        print(label,flush=True);value=subprocess.run(list(map(str,argv)),cwd=cwd,env=env|(extra or {}),capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        put(out/(label+'.stdout'),value.stdout);put(out/(label+'.stderr'),value.stderr);commands.append(dict(label=label,argv=list(map(str,argv)),cwd=str(cwd),exit_code=value.returncode));save(out/'commands.json',commands)
        need(value.returncode in codes,label+': '+(value.stdout+value.stderr)[-3500:].decode(errors='replace'));return value
    try:
        command('packaging-tests',['python','-B','-m','unittest','discover','-s','tools/tests','-p','test_export_sdk.py','-v'])
        sealed=exporter.export(ROOT,work/'sealed');duplicate=exporter.export(ROOT,work/'duplicate');need((sealed/'sdk-bundle.zip').read_bytes()==(duplicate/'sdk-bundle.zip').read_bytes(),'Actual SDK ZIP is not reproducible')
        descriptor=exporter.verify(sealed);put(out/'sdk-bundle.zip',(sealed/'sdk-bundle.zip').read_bytes());put(out/'bundle.json',(sealed/'bundle.json').read_bytes());put(out/'consumer-Cargo.toml',(sealed/'app/Cargo.toml').read_bytes());put(out/'consumer-main.rs',(sealed/'app/src/main.rs').read_bytes())
        save(out/'reproducibility.json',dict(first=str(sealed),second=str(duplicate),first_sha256=sha(sealed/'sdk-bundle.zip'),second_sha256=sha(duplicate/'sdk-bundle.zip'),members=len(descriptor['members'])))
        relocated=work/'relocated';relocated.mkdir()
        with zipfile.ZipFile(sealed/'sdk-bundle.zip') as archive:
            for member in archive.infolist():need((relocated/member.filename).resolve().is_relative_to(relocated.resolve()),'ZIP escape')
            archive.extractall(relocated)
        exporter.verify(relocated);command('standalone-verifier',['python','-B',relocated/'verify_bundle.py','--verify',relocated]);app=relocated/'app'
        # 原锁作版本种子；唯一非 locked 步骤只初始化独立应用锁。
        env['CARGO_TARGET_DIR']=str(ROOT.parent/'.seata-target-nodebug')
        command('initialize-app-lock',['cargo','+1.99.0','check','--offline','--all-features'],cwd=app)
        old=tomllib.loads((sealed/'sdk/Cargo.lock').read_text())['package'];new=tomllib.loads((app/'Cargo.lock').read_text())['package']
        pinned={(p['name'],p.get('source'),p['version']) for p in old}
        need(all(p['name']=='seata-sdk-consumer' or (p['name'],p.get('source'),p['version']) in pinned for p in new),'Application initialization changed a seeded dependency version')
        put(out/'consumer-Cargo.lock',(app/'Cargo.lock').read_bytes());save(out/'lock-initialization.json',dict(seed_sha256=sha(sealed/'sdk/Cargo.lock'),application_sha256=sha(app/'Cargo.lock'),existing_dependency_versions_unchanged=True))
        # 负向控制直接证明依赖 crate 的根 patch 不会被应用继承。
        control=work/'unpatched';(control/'src').mkdir(parents=True)
        put(control/'Cargo.toml','[package]\nname="seata-unpatched-consumer"\nversion="0.0.0"\nedition="2021"\n[workspace]\nresolver="2"\n[dependencies]\nseata-db-mysql={path='+json.dumps((relocated/'sdk/crates/seata_db_mysql').as_posix())+'}\n')
        put(control/'Cargo.lock',(sealed/'sdk/Cargo.lock').read_bytes());put(control/'src/main.rs','fn main() {}\n')
        value=command('unpatched-metadata',['cargo','+1.99.0','metadata','--offline','--format-version=1','--filter-platform',TARGET],cwd=control);negative=json.loads(value.stdout)
        need(any(p['name']=='rsa' for p in negative['packages']) and next(p for p in negative['packages'] if p['name']=='sqlx-mysql')['source'].startswith('registry+'),'Unpatched consumer did not expose actual dependency regression')
        gate='''#[allow(dead_code)]
fn check(value: seata_db_mysql::MySqlCommitCheckedTransaction, observer: &seata_db_mysql::MySqlDataSourceManager) {
    std::mem::drop(value.commit_changed(observer));
}
fn main() {}
'''
        put(app/'src/bin/commit_gate.rs',gate);put(out/'commit-gate.rs',gate)
        db_port=port();data=work/'mysql-data';data.mkdir()
        container=command('create-mysql',['docker','create','--pull=never','--name','sdk-consumer-'+stamp.replace('_','-'),'--label','seata.fixture.owner='+stamp,'--mount','type=bind,source='+data.as_posix()+',target=/var/lib/mysql','-p','127.0.0.1:'+str(db_port)+':3306','-e','MYSQL_ROOT_PASSWORD='+PASSWORD,'-e','MYSQL_DATABASE=consumer_sdk',IMAGE]).stdout.decode().strip()
        command('start-mysql',['docker','start',container]);command('mysql-ready',['docker','exec',container,'mysqladmin','-h127.0.0.1','-uroot','-p'+PASSWORD,'--wait=60','ping'])
        observations=[]
        for version in ['1.99','1.85']:
            env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'));base=['cargo','+'+version+'.0']
            version_info=command(version+'-rustc',['rustc','+'+version+'.0','-vV']);need(('host: '+TARGET).encode() in version_info.stdout,'Unexpected consumer build host')
            closed=command(version+'-commit-closed',base+['check','--offline','--locked','--bin','commit_gate'],cwd=app,codes=(101,))
            need(b'no method named `commit_changed`' in closed.stderr and b'E0599' in closed.stderr,'Default COMMIT failed for unrelated reason')
            command(version+'-commit-explicit',base+['check','--offline','--locked','--all-features','--bin','commit_gate'],cwd=app)
            command(version+'-strict',base+['clippy','--offline','--locked','--all-targets','--all-features','--','-D','warnings'],cwd=app)
            for profile in ['default','expanded']:
                label=version+'-'+profile;features=['--all-features'] if profile=='expanded' else []
                value=command(label+'-metadata',base+['metadata','--offline','--locked','--format-version=1','--filter-platform',TARGET,*features],cwd=app);metadata=json.loads(value.stdout)
                need(Path(metadata['workspace_root']).resolve()==app.resolve() and len(metadata['workspace_members'])==1,'Application did not own its workspace')
                packages=metadata['packages'];need(not any(p['name']=='rsa' for p in packages),'Repaired consumer still resolves rsa')
                for name,path in descriptor['patches'].items():
                    candidates=[p for p in packages if p['name']==name];need(len(candidates)==1 and candidates[0]['source'] is None and Path(candidates[0]['manifest_path']).resolve()==(relocated/'sdk'/path/'Cargo.toml').resolve(),'Wrong patch instance: '+name)
                for package in packages:
                    if package['name'].startswith('seata-') and package['name']!='seata-sdk-consumer':need(Path(package['manifest_path']).resolve().is_relative_to((relocated/'sdk').resolve()),'Consumer used original checkout SDK')
                db=next(p for p in packages if p['name']=='seata-db-mysql');node=next(n for n in metadata['resolve']['nodes'] if n['id']==db['id']);need(('experimental_changed_commit' in node['features'])==(profile=='expanded'),'COMMIT default feature changed')
                value=command(label+'-build',base+['build','--offline','--locked','--bin','seata-sdk-consumer','--message-format=json',*features],cwd=app)
                executable=next(Path(r['executable']) for line in value.stdout.splitlines() if (r:=json.loads(line)).get('executable'));binary=work/(label+'.exe');put(binary,executable.read_bytes())
                command(label+'-run',[binary],cwd=app)
                user='sdk_'+version.replace('.','')+'_'+profile;command(label+'-account',['docker','exec','-e','MYSQL_PWD='+PASSWORD,container,'mysql','-uroot','-e',"CREATE USER '"+user+"'@'%' IDENTIFIED WITH caching_sha2_password BY '"+PASSWORD+"'; GRANT SELECT ON consumer_sdk.* TO '"+user+"'@'%'"])
                folder=out/label;folder.mkdir();proxy=AuthProxy(folder,port(),db_port);proxy.start()
                extra=dict(SEATA_CONSUMER_MYSQL_PORT=str(proxy.socket.getsockname()[1]),SEATA_CONSUMER_MYSQL_USER=user,SEATA_CONSUMER_MYSQL_PASSWORD=PASSWORD,SEATA_CONSUMER_MYSQL_DATABASE='consumer_sdk')
                value=command(label+'-mysql',[binary],cwd=app,extra=extra)
                proxy.close();proxy=None;need(b'SDK_CONSUMER_MYSQL_CONNECTED 8.4.13' in value.stdout and b'SDK_CONSUMER_CONTEXT_AND_ORM_OK' in value.stdout,'Exported runtime did not reach actual SDK session/context')
                packets=json.loads((folder/'mysql-auth-frames.json').read_bytes());bodies=[(p['direction'],bytes.fromhex(p['frame_hex'])[4:]) for p in packets if p['event']=='packet']
                need(('server-to-client',b'\x01\x04') in bodies and ('client-to-server',b'\x02') in bodies and any(d=='server-to-client' and b.startswith(b'\x01-----BEGIN PUBLIC KEY-----') for d,b in bodies),'Exported driver did not complete cold public-key authentication')
                denied=command(label+'-wrong-password',[binary],cwd=app,extra=extra|dict(SEATA_CONSUMER_MYSQL_PORT=str(db_port),SEATA_CONSUMER_MYSQL_PASSWORD='wrong-fixture-password'),codes=(1,))
                need(b'1045' in denied.stderr and b'SDK_CONSUMER_MYSQL_CONNECTED' not in denied.stdout,'Wrong-password probe failed for unrelated reason')
                observations.append(dict(version=version,profile=profile,binary=str(binary),sha256=sha(binary),application=str(app),cold_auth=True,wrong_password_denied=True));save(out/'observations.json',observations)
        need(sha(app/'Cargo.lock')==sha(out/'consumer-Cargo.lock'),'Locked consumer graph changed')
        exporter.verify(sealed);need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Exported tool inputs changed')
        need(all(sha(ROOT/r['path'][4:])==r['sha256'] for r in descriptor['members'] if r['path'].startswith('sdk/')),'Current SDK differs from exported compiled source')
        save(out/'result.json',dict(status='passed',target=TARGET,profiles=len(observations),cold_auth_sessions=4,wrong_password_denials=4,default_commit_denials=2,all_existing_versions_preserved=True,root_sdk_source_changed=False,whole_workspace_repeated=False,source_commit=descriptor['source_commit']))
        print('SDK_CONSUMER_GATE_PASS '+str(out),flush=True)
    except Exception as error:save(out/'result.json',dict(status='incomplete_evidence',reason=str(error)));raise
    finally:
        if proxy:proxy.close()
        if container:command('stop-mysql',['docker','stop','--time=15',container],timeout=45)
        save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))

if __name__=='__main__':run()
