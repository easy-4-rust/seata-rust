"""Actual external consumers must reject missing or incompatible maintained MySQL profiles."""
import datetime,json,os,shutil,subprocess,tomllib,uuid
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,need,put,save,sha

MARKER='SEATA_AUTH_PROFILE_VERSION'

def run():
    stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8];out=ROOT/'docs/phase-2/evidence/mysql-driver-profile'/stamp;out.mkdir(parents=True)
    work=Path('D:/codex-builds')/('mysql-driver-profile-'+stamp);work.mkdir();print('MYSQL_DRIVER_PROFILE '+str(out),flush=True)
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2',PYTHONDONTWRITEBYTECODE='1')
    for key in ['RUSTC_WRAPPER','RUSTC_WORKSPACE_WRAPPER','RUSTC','RUSTDOC','RUSTFLAGS','CARGO_ENCODED_RUSTFLAGS','CARGO_BUILD_TARGET']:env.pop(key,None)
    inputs=[ROOT/'docs/phase-2/mysql-driver-profile-contract.md',ROOT/'crates/seata_db_mysql/src/mysql_options.rs',ROOT/'third_party/sqlx_mysql/src/lib.rs',ROOT/'third_party/sqlx_mysql/src/connection/auth.rs',ROOT/'third_party/sqlx_mysql/Cargo.toml',ROOT/'third_party/sqlx_mysql/upstream-manifest.json',ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__)]
    inputs += [ROOT/'third_party/sqlx_mysql/src/connection/mod.rs',ROOT/'third_party/sqlx_mysql/src/connection/establish.rs',ROOT/'third_party/sqlx_mysql/peer-close.patch']
    frozen={p.relative_to(ROOT).as_posix():sha(p) for p in inputs};save(out/'source-inputs.json',frozen)
    for name in frozen:put(out/'source'/name,(ROOT/name).read_bytes())
    patches=tomllib.loads((ROOT/'Cargo.toml').read_text())['patch']['crates-io'];commands=[];observations=[]
    def command(label,argv,cwd,codes=(0,)):
        print(label,flush=True);value=subprocess.run(argv,cwd=cwd,env=env,capture_output=True,timeout=600,creationflags=subprocess.CREATE_NO_WINDOW)
        put(out/(label+'.stdout'),value.stdout);put(out/(label+'.stderr'),value.stderr);commands.append(dict(label=label,argv=argv,cwd=str(cwd),exit_code=value.returncode));save(out/'commands.json',commands)
        need(value.returncode in codes,label+': '+value.stderr.decode(errors='replace')[-2500:]);return value
    try:
        for version in ['1.99','1.85']:
            env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
            for mode in ['missing','incompatible','valid']:
                app=work/(version+'-'+mode);(app/'src').mkdir(parents=True);local={name:dict(path=(ROOT/entry['path']).as_posix()) for name,entry in patches.items()}
                if mode=='missing':del local['sqlx-mysql']
                if mode=='incompatible':
                    driver=work/(version+'-wrong-driver');shutil.copytree(ROOT/'third_party/sqlx_mysql',driver);source=driver/'src/lib.rs';raw=source.read_text(encoding='utf-8')
                    before='pub const '+MARKER+': u32 = 1;';need(raw.count(before)==1,'Wrong-profile fixture cannot find real marker');source.write_text(raw.replace(before,'pub const '+MARKER+': u32 = 2;'),encoding='utf-8');local['sqlx-mysql']=dict(path=driver.as_posix());put(out/(version+'-incompatible-driver.rs'),source.read_bytes())
                manifest='[package]\nname="mysql-profile-consumer"\nversion="0.0.0"\nedition="2021"\nrust-version="1.85"\n[workspace]\nresolver="2"\n[dependencies]\nseata-db-mysql={path='+json.dumps((ROOT/'crates/seata_db_mysql').as_posix())+'}\n[features]\nexpanded=["seata-db-mysql/experimental_changed_commit","seata-db-mysql/xa","seata-db-mysql/tcc"]\n[patch.crates-io]\n'+'\n'.join(json.dumps(name)+'={path='+json.dumps(entry['path'])+'}' for name,entry in local.items())+'\n'
                put(app/'Cargo.toml',manifest);put(out/(version+'-'+mode+'-Cargo.toml'),manifest);put(app/'Cargo.lock',(ROOT/'Cargo.lock').read_bytes());put(app/'src/main.rs','fn main() { let _ = std::mem::size_of::<seata_db_mysql::MySqlOptions>(); }\n')
                # 初始化只解析锁，不执行编译；无网络且与实际 Windows 构建主机对齐。
                command(version+'-'+mode+'-resolve',['cargo','+'+version+'.0','metadata','--offline','--format-version=1','--filter-platform','x86_64-pc-windows-msvc','--features','expanded'],app)
                put(out/(version+'-'+mode+'-Cargo.lock'),(app/'Cargo.lock').read_bytes())
                for profile in ['default','expanded']:
                    label=version+'-'+mode+'-'+profile;args=['cargo','+'+version+'.0','check','--offline','--locked'];args += ['--features','expanded'] if profile=='expanded' else []
                    value=command(label,args,app,codes=(0,101))
                    if mode=='valid':need(value.returncode==0,'Correct maintained profile rejected')
                    elif mode=='missing':need(value.returncode==101 and b'E0425' in value.stderr and MARKER.encode() in value.stderr and b'seata-db-mysql' in value.stderr,'Missing maintained MySQL driver was not rejected by the SDK guard')
                    else:need(value.returncode==101 and b'E0080' in value.stderr and b'Seata MySQL requires maintained auth profile 1' in value.stderr,'Incompatible MySQL profile did not fail the intended const assertion')
                    observations.append(dict(version=version,mode=mode,profile=profile,exit_code=value.returncode));save(out/'observations.json',observations)
        need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Driver-profile source changed')
        save(out/'result.json',dict(status='passed',target='x86_64-pc-windows-msvc',cases=len(observations),accepted=4,rejected=8,authentication_bytes_changed=False));print('MYSQL_DRIVER_PROFILE_PASS '+str(out),flush=True)
    except Exception as error:save(out/'result.json',dict(status='incomplete_evidence',reason=str(error)));raise
    finally:save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))

if __name__=='__main__':run()
