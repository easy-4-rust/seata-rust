"""Own original Java 2.5 TM traffic through an explicit opaque mTLS bridge to Rust TC."""
import hashlib,json,os,shutil,socket,subprocess,tarfile,time,uuid,zipfile,sys
from pathlib import Path
from tc250_runtime import MYSQL
from java250_tm_wire_verify import verify
ROOT=Path(__file__).resolve().parents[2]
JAVA=Path('D:/Java/jdk-17.0.12/bin/java.exe')
JAVAC=JAVA.with_name('javac.exe')
LIB=Path('D:/codex-builds/seata-official-250-preparation-20261201/original-server/lib')
ARCHIVE=LIB.parent.parent/'apache-seata-2.5.0-incubating-src.tar.gz'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.write_bytes((json.dumps(v,indent=2)+'\n').encode())
def port():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]
def main():
    version=sys.argv[1] if len(sys.argv)>1 else '1.99';batch=sys.argv[2] if len(sys.argv)>2 else 'false';assert version in ['1.99','1.85'] and batch in ['true','false'];tool='stable' if version=='1.99' else '1.85.0';target=ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185')
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8];out=ROOT/'docs/phase-5/evidence'/('java250-rust-tm-'+token);work=Path('D:/codex-builds')/('java250-rust-tm-'+token);out.mkdir(parents=True);work.mkdir();(work/'data').mkdir();(work/'classes').mkdir();(work/'tmp').mkdir();(work/'java-home').mkdir();commands=[];db='java250-rust-tm-'+token.replace('_','-');created=False;tc=None;migrated=False
    env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config',TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_TARGET_DIR=str(target),CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0')
    for key in ['JAVA_TOOL_OPTIONS','JDK_JAVA_OPTIONS','_JAVA_OPTIONS','SEATA_CONFIG_NAME','SEATA_ENV']:env.pop(key,None)
    def command(label,argv,expected=0,extra=None,timeout=120):
        r=subprocess.run(list(map(str,argv)),cwd=work,env=env|(extra or {}),capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW);(out/(label+'.stdout')).write_bytes(r.stdout);(out/(label+'.stderr')).write_bytes(r.stderr);commands.append(dict(label=label,argv=list(map(str,argv)),exit_code=r.returncode,environment=extra or {}));save(out/'commands.json',commands)
        if expected is not None and r.returncode!=expected:raise RuntimeError(label+': '+(r.stdout+r.stderr)[-2400:].decode(errors='replace'))
        return r
    save(out/'profile.json',dict(rust_version=version,java_tm_merge=batch,jdk=str(JAVA),jdk_sha256=sha(JAVA),transport='explicit opaque mTLS bridge',java_original_version='2.5.0'))
    print('JAVA250_RUST_TM '+str(out),flush=True)
    try:
        assert sha(ARCHIVE)=='65a6495a6f17aae8f7219dcc96ffd3303d9df33aec2fe55cc33d3e9656a15aa1'
        with tarfile.open(ARCHIVE,'r:gz') as t:source=t.extractfile('apache-seata-2.5.0-incubating-src/tm/src/main/java/org/apache/seata/tm/DefaultTransactionManager.java').read()
        original=work/'DefaultTransactionManager.java';original.write_bytes(source);(out/'DefaultTransactionManager.java').write_bytes(source)
        inputs=[ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__),ROOT/'tools/formal-source-junit/JavaTcTlsBridge.java',ROOT/'tools/formal-source-junit/Java250TcTmActor.java',ROOT/'docs/phase-5/java250-tm-interop-contract.md',ROOT/'docs/phase-5/tc-merged-dispatch-contract.md',ROOT/'tools/formal-source-junit/java250_tm_wire_verify.py']+[p for p in (ROOT/'server/seata_server').rglob('*') if p.is_file()];inputs += [p for name in ['crates/seata_protocol','crates/seata_transport','third_party/sqlx_mysql'] for p in (ROOT/name).rglob('*') if p.is_file()];source_rows=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in sorted(inputs)];save(out/'source-inputs.json',source_rows)
        with zipfile.ZipFile(out/'source-inputs.zip','w',zipfile.ZIP_DEFLATED) as z:
            for row in source_rows:z.write(ROOT/row['path'],row['path'])
        save(out/'java-dependencies.json',[dict(path=str(p),sha256=sha(p)) for p in sorted(LIB.glob('*.jar'))]);cp=str(work/'classes')+';'+str(LIB/'*')
        command('javac',[JAVAC,'-encoding','UTF-8','-cp',str(LIB/'*'),'-d',work/'classes',original,ROOT/'tools/formal-source-junit/JavaTcTlsBridge.java',ROOT/'tools/formal-source-junit/Java250TcTmActor.java']);command('java-version',[JAVA,'-version'])
        command('pki',['cargo','+'+tool,'test','--offline','--locked','--manifest-path',ROOT/'Cargo.toml','-p','seata-transport','--features','tls','--test','tls_transport','export_java_tls_material','--','--exact','--ignored'],extra=dict(SEATA_TRANSPORT_TLS_MATERIAL=str(work/'pki')),timeout=300)
        dbport=port();tcport=port();password='tc-store-owned-fixture-only';(work/'password').write_text(password)
        config=dict(schema_version=1,listen='127.0.0.1:'+str(tcport),mysql=dict(host='127.0.0.1',port=dbport,database='tc_store',user='root',password_file='password',allow_loopback_plaintext=True,ca_pem_file=None),tls=dict(client_ca_der_files=['pki/root.der'],certificate_der_files=['pki/server.der'],private_key_der_file='pki/server.key.der'),credentials=[dict(application_id='java-sdk',group='interop',client_id='java-tm-instance',role='tm',auth_mode='peer_certificate',peer_certificate_sha256=sha(work/'pki/client.der'),resources=[])],budgets=dict(maximum_connections=16,maximum_requests=128,maximum_pending=8,maximum_frame_bytes=65536,io_timeout_ms=3000,shutdown_timeout_ms=5000,database_connections=8),retry=dict(base_ms=20,maximum_ms=1000,maximum_attempts=20,concurrent=2,batch_size=8,interval_ms=20));save(work/'config.json',config)
        command('mysql-create',['docker','create','--pull=never','--name',db,'--label','seata.java-rust-tm='+token,'--mount',f'type=bind,source={work/"data"},target=/var/lib/mysql','-p',f'127.0.0.1:{dbport}:3306','-e','MYSQL_ROOT_PASSWORD='+password,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=tc_store',MYSQL]);created=True;command('mysql-start',['docker','start',db]);command('mysql-ready',['docker','exec',db,'mysqladmin','-h127.0.0.1','-uroot','-p'+password,'--wait=60','ping'],timeout=150)
        command('tc-build',['cargo','+'+tool,'build','--offline','--locked','--manifest-path',ROOT/'Cargo.toml','-p','seata-server','--features','tls','--bin','seata-server','--message-format=json'],timeout=300);command('rustc',['rustc','+'+tool,'-Vv'])
        executable=target/'debug/seata-server.exe';owned=work/'seata-server.exe';shutil.copyfile(executable,owned);save(out/'tc-artifact.json',dict(path=str(owned),sha256=sha(owned),source_commit=command('git-head',['git','-C',ROOT,'rev-parse','HEAD']).stdout.decode().strip()))
        command('tc-migrate',[owned,'migrate-fresh',work/'config.json']);migrated=True;save(out/'tc-config.json',config);stdout=(out/'tc.stdout').open('wb');stderr=(out/'tc.stderr').open('wb');tc=subprocess.Popen([str(owned),'run',str(work/'config.json'),'--stdin-shutdown'],cwd=work,env=env,stdin=subprocess.PIPE,stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW);deadline=time.monotonic()+15
        while True:
            assert tc.poll() is None,'TC exited before ready';lines=(out/'tc.stdout').read_bytes().splitlines()
            if lines and json.loads(lines[0]).get('event')=='ready':
                assert json.loads(lines[0])['pid']==tc.pid and json.loads(lines[0])['address']==config['listen'];break
            assert time.monotonic()<deadline;time.sleep(.05)
        command('java-actor',[JAVA,'-XX:ActiveProcessorCount=2','-Xmx512m','-Duser.home='+str(work/'java-home'),'-Djava.io.tmpdir='+str(work/'tmp'),'-cp',cp,'Java250TcTmActor','127.0.0.1',str(tcport),work/'pki',work/'actor',batch],timeout=90)
        sql="SELECT g.transaction_id,g.status,r.revision,HEX(g.xid),HEX(payload),HEX(checksum) FROM tc_store.seata_rs_tc_global_v1 g JOIN tc_store.seata_rs_tc_revision_v1 r ON r.xid=g.xid ORDER BY g.transaction_id; SELECT HEX(operation_id),HEX(xid),HEX(digest),revision FROM tc_store.seata_rs_tc_receipt_v1 ORDER BY operation_id; SELECT COUNT(*) FROM tc_store.seata_rs_tc_branch_v1; SELECT COUNT(*) FROM tc_store.seata_rs_tc_row_lock_v1; SELECT COUNT(*) FROM tc_store.seata_rs_tc_lock_claim_v1"
        command('physical',['docker','exec',db,'mysql','-uroot','-p'+password,'--batch','--raw','--skip-column-names','-e',sql]);shutil.copytree(work/'actor',out/'actor');verify(out,batch=='true');assert all(sha(ROOT/r['path'])==r['sha256'] for r in source_rows);save(out/'result.json',dict(status='JAVA250_TM_EXECUTED',whole_plan_complete=False,java_full_sdk_complete=False,go_sdk_complete=False))
    except BaseException as error:save(out/'failure.json',dict(type=type(error).__name__,message=str(error)));raise
    finally:
        if migrated and not (out/'physical.stdout').exists():command('diagnostic-global-count',['docker','exec',db,'mysql','-uroot','-p'+password,'--batch','--skip-column-names','-e','SELECT COUNT(*) FROM tc_store.seata_rs_tc_global_v1'],expected=None)
        if (work/'actor').exists() and not (out/'actor').exists():shutil.copytree(work/'actor',out/'actor')
        if tc is not None:
            if tc.poll() is None:
                try:tc.communicate(input=b'shutdown\n',timeout=10)
                except subprocess.TimeoutExpired:tc.kill();tc.wait(timeout=10)
            stdout.close();stderr.close();save(out/'tc-exit.json',dict(pid=tc.pid,exit_code=tc.returncode))
        if created:
            value=json.loads(command('mysql-inspect',['docker','inspect',db]).stdout)[0];assert value['Image']==MYSQL and value['Config']['Labels']['seata.java-rust-tm']==token;command('mysql-stop',['docker','stop','--time','5',db],expected=None);command('mysql-remove',['docker','rm',db]);missing=command('mysql-absence',['docker','inspect',db],expected=None);save(out/'cleanup.json',dict(owner=token,removed=missing.returncode!=0 and b'no such object' in missing.stderr.lower()))
        save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'])
    print('JAVA250_RUST_TM_PASS '+str(out),flush=True)
if __name__=='__main__':main()
