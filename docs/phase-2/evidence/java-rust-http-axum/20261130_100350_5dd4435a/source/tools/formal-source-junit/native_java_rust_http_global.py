"""Original Java participant and formal Rust Launcher/RM share one authoritative XID."""
import argparse,datetime,json,os,re,subprocess,uuid
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,BASE,GUARD,MIGRATIONS,IMAGE,PASSWORD,need,put,save,sha,port,wait,reg,support
from rm_host_process_proxy import ProcessWireProxy
from http_business_proxy import HttpBusinessProxy

TEST='original_java_and_rust_share_global_over_http'


def run(versions,shapes,modes,axum=False):
    stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence'/('java-rust-http-axum' if axum else 'java-rust-http-global')/stamp;out.mkdir(parents=True)
    work=Path('D:/codex-builds')/('java-rust-http-global-'+stamp);work.mkdir(parents=True)
    print('JAVA_RUST_HTTP_GLOBAL '+str(out),flush=True)
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',PYTHONDONTWRITEBYTECODE='1',DOCKER_CONFIG='D:/Temp/seata-docker-config',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    for key in ['JAVA_TOOL_OPTIONS','JDK_JAVA_OPTIONS','_JAVA_OPTIONS','SEATA_CONFIG_NAME','SEATA_ENV']:env.pop(key,None)
    commands=[];tc=rust=java=relay=http=axum_process=None;container=None
    def command(label,argv,data=None,timeout=240):
        value=subprocess.run(list(map(str,argv)),cwd=work,env=env,input=data,capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        put(out/(label+'.stdout'),value.stdout);put(out/(label+'.stderr'),value.stderr);commands.append(dict(label=label,argv=list(map(str,argv)),exit_code=value.returncode));save(out/'commands.json',commands)
        need(value.returncode==0,label+': '+(value.stdout+value.stderr)[-3000:].decode(errors='replace'));return value.stdout
    sources=[ROOT/'tools/formal-source-junit/JavaHttpGlobalParticipant.java',GUARD,*sorted((ROOT/'compat/java/src/main/java/io/github/easy4j/seata/rust/jdbc').glob('*.java'))]
    inputs=[*sources,ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__),ROOT/'docs/phase-2/java-rust-http-global-contract.md',ROOT/'tools/formal-source-junit/http_business_proxy.py',ROOT/'tools/formal-source-junit/validate_java_rust_http_global.py',ROOT/'tools/formal-source-junit/rm_host_process_proxy.py',ROOT/'tools/formal-source-junit/rm_host_recovery_proxy.py',ROOT/'tools/formal-source-junit/java_writer_jdbc_profile_tc.py',ROOT/'tools/formal-source-junit/SqlMatrixUndoOracle.java',ROOT/'tools/java-go-at-shared-lock/proxy.py',ROOT/'tools/java-go-at-shared-lock/wire.py',ROOT/'tools/go-java-v1-real-at/verify.py',ROOT/'tools/formal-tc-lock-coverage/live.py',Path(reg.__file__),Path(support.__file__),BASE/'catalog.json',BASE/'dependencies.json']
    for directory in ['crates','third_party']:inputs += [p for p in (ROOT/directory).rglob('*') if p.is_file()]
    if axum:inputs += [ROOT/'docs/phase-2/axum-http-propagation-contract.md',ROOT/'tools/formal-source-junit/windows_tcp_table.py']
    template=ROOT/'docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml';inputs.append(template)
    frozen={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(inputs))};save(out/'source-inputs.json',frozen)
    for name in frozen:put(out/'source'/name,(ROOT/name).read_bytes())
    try:
        need(command('java-pin',['git','-C',reg.ORACLE,'rev-parse','HEAD']).decode().strip()==reg.PIN,'Original Java pin differs')
        command('branch-status-source',['git','-C',reg.ORACLE,'show',reg.PIN+':core/src/main/java/org/apache/seata/core/model/BranchStatus.java'])
        command('java-report-source',['git','-C',reg.ORACLE,'show',reg.PIN+':rm-datasource/src/main/java/org/apache/seata/rm/datasource/ConnectionProxy.java'])
        jar=reg.ORACLE/'server/target/seata-server.jar';need(sha(jar)==reg.JAR_SHA,'Original TC changed')
        jars=[]
        for row in json.loads((BASE/'dependencies.json').read_bytes()):
            path=Path(row['path']);need(sha(path)==row['sha256'],'Original dependency differs')
            if not path.name.startswith(('spring-','mockito-','byte-buddy-','objenesis-','lombok-')):jars.append(path)
        for artifact in ['spring-webmvc','spring-web','spring-core','spring-context','spring-beans','spring-expression','spring-jcl','spring-test']:
            source=Path('C:/Users/hnxyh/.m2/repository/org/springframework')/artifact/'5.3.39'/(artifact+'-5.3.39.jar');target=work/source.name;put(target,source.read_bytes());jars.append(target)
        for name in ['TransactionPropagationInterceptor','HandlerInterceptorAdapter','XidResource']:
            relative='extensions/rpc/seata-http/src/main/java/org/apache/seata/integration/http/'+name+'.java'
            raw=command('original-'+name,['git','-C',reg.ORACLE,'show',reg.PIN+':'+relative]);target=work/'oracle'/relative;put(target,raw);sources.append(target)
        save(out/'dependencies.json',[dict(path=str(p),sha256=sha(p)) for p in [jar,*jars]])
        classes=work/'classes';classes.mkdir();cp=os.pathsep.join(map(str,jars))
        argfile=work/'compile.args';put(argfile,'\n'.join('"'+str(a).replace('\\','/')+'"' for a in ['-encoding','UTF-8','-cp',cp,'-d',classes,*sources,ROOT/'tools/formal-source-junit/SqlMatrixUndoOracle.java']))
        command('compile-java',[reg.JAVA.with_name('javac.exe'),'@'+str(argfile)])
        for path in classes.rglob('*.class'):put(out/'classes'/path.relative_to(classes),path.read_bytes())
        binaries={};axum_binaries={}
        for version in versions:
            env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
            command('rustc-'+version,['rustc','+'+version+'.0','--version'])
            raw=command('build-'+version,['cargo','+'+version+'.0','test','--offline','--locked','--manifest-path',ROOT/'Cargo.toml','-p','seata-client','--features','experimental_changed_commit','--test','live_java_http_global','--no-run','--message-format=json'])
            artifacts=[json.loads(line) for line in raw.splitlines() if line.startswith(b'{')];binary,=[Path(a['executable']) for a in artifacts if a.get('executable') and a['target']['name']=='live_java_http_global']
            target=work/('rust-'+version+'.exe');put(target,binary.read_bytes());binaries[version]=dict(path=str(target),sha256=sha(target))
            if axum:
                raw=command('build-axum-'+version,['cargo','+'+version+'.0','test','--offline','--locked','--manifest-path',ROOT/'Cargo.toml','-p','seata-axum','--test','live_java_http','--no-run','--message-format=json'])
                artifacts=[json.loads(line) for line in raw.splitlines() if line.startswith(b'{')];binary,=[Path(a['executable']) for a in artifacts if a.get('executable') and a['target']['name']=='live_java_http']
                target=work/('axum-'+version+'.exe');put(target,binary.read_bytes());axum_binaries[version]=dict(path=str(target),sha256=sha(target))
        save(out/'binaries.json',binaries)
        if axum:save(out/'axum-binaries.json',axum_binaries)
        db_port,tc_port=port(),port();need(db_port!=tc_port,'Port overlap');data=work/'data';data.mkdir()
        container=command('create',['docker','create','--pull=never','--name','same-global-'+stamp.replace('_','-'),'--label','seata.fixture.owner='+stamp,'--mount','type=bind,source='+data.as_posix()+',target=/var/lib/mysql','-p','127.0.0.1:'+str(db_port)+':3306','-e','MYSQL_ROOT_PASSWORD='+PASSWORD,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=admission',IMAGE]).decode().strip()
        command('start',['docker','start',container]);command('ready',['docker','exec',container,'mysqladmin','-h127.0.0.1','-uroot','-p'+PASSWORD,'--wait=60','ping'])
        sql=['docker','exec','-e','MYSQL_PWD='+PASSWORD,container,'mysql','-uroot','-N','-B','-e']
        original={name:command(name+'-schema',['git','-C',reg.ORACLE,'show',reg.PIN+':'+path]) for name,path in [('server','script/server/db/mysql.sql'),('undo','script/client/at/db/mysql.sql')]}
        ddl=b'USE admission;\n'+original['server']+original['undo']
        for name in ['001_seata_rs_at_branch_v1.sql','002_seata_rs_at_registration_origin.sql','003_seata_rs_at_commit_decision.sql','004_seata_rs_at_first_phase_witness.sql','005_seata_rs_at_resource_binding.sql','006_seata_rs_at_commit_attempt.sql','007_seata_rs_at_commit_report_started.sql','011_seata_rs_at_tinyint_profile_binding.sql','013_seata_rs_at_undo_checksum.sql','021_seata_rs_at_jdbc_profile_binding.sql']:ddl+=(MIGRATIONS/name).read_bytes()+b'\n'
        ddl+=b'CREATE DATABASE java_admission; USE java_admission;\n'+original['undo']
        for name in ['005_seata_rs_at_resource_binding.sql','011_seata_rs_at_tinyint_profile_binding.sql','021_seata_rs_at_jdbc_profile_binding.sql']:ddl+=(MIGRATIONS/name).read_bytes()+b'\n'
        for schema in ['admission','java_admission']:
            resource='jdbc:mysql://127.0.0.1:'+str(db_port)+'/'+schema
            ddl+=("INSERT INTO "+schema+".seata_rs_at_resource_binding(slot,resource_id,tinyint1_is_bit,jdbc_profile) VALUES(1,X'"+resource.encode().hex()+"',1,1); CREATE TABLE "+schema+".same_global_records(id INT PRIMARY KEY,v INT NOT NULL) ENGINE=InnoDB; INSERT INTO "+schema+".same_global_records VALUES(1,"+('10' if schema=='admission' else '100')+");\n").encode()
        command('schema',['docker','exec','-i','-e','MYSQL_PWD='+PASSWORD,container,'mysql','-uroot'],data=ddl)
        server_uuid=command('server-facts',sql+['SELECT @@server_uuid,VERSION()']).decode().split('\t')[0]
        resource='jdbc:mysql://127.0.0.1:'+str(db_port)+'/admission'
        config=re.sub(r'service-port: \d+','service-port: '+str(tc_port),template.read_text(encoding='utf-8'))
        config=re.sub(r'path: .*?/logs','path: '+work.as_posix()+'/logs',config)
        config=re.sub(r'jdbc:mysql://127\.0\.0\.1:\d+/admission',resource,config)
        put(work/'application.yml',config);put(out/'application.yml',config)
        args=[reg.JAVA,'-XX:ActiveProcessorCount=2','-Xmx512m','-Duser.timezone=UTC','-Djava.io.tmpdir=D:/Temp','-Duser.home='+str(work),'-Dspring.config.location=file:'+(work/'application.yml').as_posix(),'-Dloader.path='+next(p for p in jars if p.name=='mysql-connector-java-8.0.27.jar').as_posix(),'-cp',jar,'org.springframework.boot.loader.launch.PropertiesLauncher','-h','127.0.0.1']
        save(out/'tc-command.json',dict(argv=list(map(str,args)),sha256=sha(jar)));tc=support.spawn(args,work,env,out,'tc');support.wait_owned(tc,tc_port,env)
        observations=[]
        for version in versions:
            for shape in shapes:
                for mode in modes:
                    label=version+'-'+shape+'-'+mode;folder=out/label;folder.mkdir();listener=port();relay=ProcessWireProxy(folder,listener,tc_port);relay.start()
                    command(label+'-reset',sql+['UPDATE admission.same_global_records SET v=10; UPDATE java_admission.same_global_records SET v=100; DELETE FROM admission.undo_log; DELETE FROM java_admission.undo_log; DELETE FROM admission.seata_rs_at_commit_attempt; DELETE FROM admission.seata_rs_at_branch_v1'])
                    schema='admission' if shape=='shared' else 'java_admission';java_resource='jdbc:mysql://127.0.0.1:'+str(db_port)+'/'+schema
                    save(folder/'java-config.json',dict(endpoint='127.0.0.1:'+str(listener),schema=schema,server_uuid=server_uuid,resource=java_resource,password=PASSWORD,mode=mode))
                    jargv=[reg.JAVA,'-XX:ActiveProcessorCount=2','-Duser.timezone=UTC','-Djava.io.tmpdir=D:/Temp','-Duser.home='+str(work),'-Xlog:class+load=info:file='+(folder/'java-class-load.log').as_posix(),'-cp',os.pathsep.join([str(classes),cp]),'JavaHttpGlobalParticipant',folder]
                    java=support.spawn(jargv,work,env,folder,'java');save(folder/'java-command.json',dict(argv=list(map(str,jargv)),pid=java.pid))
                    wait((folder/'java-http-ready.json').exists,java,label+' Java HTTP ready');ready=json.loads((folder/'java-http-ready.json').read_bytes())
                    business_port=ready['port']
                    if axum:
                        argv=[axum_binaries[version]['path'],'owned_axum_java_relay','--ignored','--exact','--nocapture']
                        axum_process=support.spawn(argv,work,env|dict(SEATA_AXUM_OUT=str(folder),SEATA_AXUM_JAVA_PORT=str(ready['port'])),folder,'axum')
                        save(folder/'axum-command.json',dict(argv=argv,pid=axum_process.pid,sha256=axum_binaries[version]['sha256']))
                        wait((folder/'axum-ready.json').exists,axum_process,label+' Axum ready');axum_ready=json.loads((folder/'axum-ready.json').read_bytes())
                        need(axum_ready['pid']==axum_process.pid and axum_ready['context'] is None,'Axum startup identity/context differs');business_port=axum_ready['port']
                    http=HttpBusinessProxy(folder,port(),business_port,mode=='response_lost');http.start()
                    extra=dict(SEATA_HTTP_BUSINESS_PORT=str(http.listener.getsockname()[1]),SEATA_MYSQL_PORT=str(db_port),SEATA_MYSQL_DATABASE='admission',SEATA_MYSQL_PASSWORD=PASSWORD,SEATA_SAME_GLOBAL_OUT=str(folder),SEATA_SAME_GLOBAL_MODE=mode,SEATA_SAME_GLOBAL_SHAPE=shape,SEATA_SAME_GLOBAL_ENDPOINT='127.0.0.1:'+str(listener))
                    argv=[binaries[version]['path'],TEST,'--ignored','--exact','--nocapture'];rust=support.spawn(argv,work,env|extra,folder,'rust')
                    save(folder/'rust-command.json',dict(argv=argv,pid=rust.pid,sha256=binaries[version]['sha256']))
                    wait((folder/'rust-phase.json').exists,rust,label+' Rust phase');phase=json.loads((folder/'rust-phase.json').read_bytes())
                    if axum:
                        from windows_tcp_table import tcp_rows
                        wait((folder/'axum-request.json').exists,axum_process,label+' Axum handler')
                        request=json.loads((folder/'axum-request.json').read_bytes());need(request['xid']==phase['xid'] and request['role']=='Participant' and not request['deadline_known'] and request['requests']==request['outbound_xid_values']==1,'Axum context/header ownership differs')
                        need(axum_process.poll() is None and java.poll() is None,'Native HTTP owner exited before kernel observation')
                        save(folder/'axum-native-tcp.json',dict(axum=tcp_rows(pid=axum_process.pid),java=tcp_rows(pid=java.pid)))
                        put(folder/'axum-forward-release','original front/back sockets observed')
                    wait((folder/'java-phase.json').exists,java,label+' Java phase');jphase=json.loads((folder/'java-phase.json').read_bytes());need(jphase['xid']==phase['xid'],'Participant started another global')
                    command(label+'-held',sql+["SELECT xid,branch_id,resource_id,status FROM admission.branch_table ORDER BY branch_id; SELECT xid,branch_id,resource_id,table_name,pk FROM admission.lock_table ORDER BY branch_id; SELECT v FROM admission.same_global_records; SELECT v FROM java_admission.same_global_records"])
                    where="xid=X'"+phase['xid'].encode().hex()+"' AND branch_id="+str(phase['branch_id'])
                    raw=command(label+'-rust-undo',sql+["SELECT HEX(u.rollback_info),HEX(b.undo_sha256),b.first_phase_committed,b.jdbc_profile FROM admission.undo_log u JOIN admission.seata_rs_at_branch_v1 b ON b.xid=CAST(u.xid AS BINARY) AND b.branch_id=u.branch_id WHERE u."+where.replace(' AND branch_id=',' AND u.branch_id=')+" AND u.log_status=0"]).decode().strip().split('\t')
                    need(bytes.fromhex(raw[0])==(folder/'rust.undo.json').read_bytes() and raw[1].lower()==phase['checksum'] and raw[2:]==['1','1'],'Independent Rust atomic Undo/SHA differs')
                    if mode!='java_failure':
                        jraw=command(label+'-java-undo',sql+["SELECT HEX(rollback_info) FROM "+schema+".undo_log WHERE xid=X'"+phase['xid'].encode().hex()+"' AND branch_id="+str(jphase['branch_id'])+" AND log_status=0"]).decode().strip()
                        need(bytes.fromhex(jraw)==(folder/'java.undo.json').read_bytes(),'Independent original Java Undo differs')
                    wait(http.response_ready.is_set,rust,label+' original HTTP response');need(not http.errors,'HTTP recorder failed')
                    save(folder/'held-boundary.json',dict(sequence=len(relay.events),http_sequence=len(http.events),rust_pid=rust.pid,java_pid=java.pid))
                    http.release.set();wait((folder/'http-observation.json').exists,rust,label+' actual HTTP result')
                    put(folder/'end-release','both original branches observed');wait((folder/'rust-finished.json').exists,rust,label+' original global end',seconds=75)
                    deadline=__import__('time').monotonic()+45;attempt=0
                    while True:
                        attempt+=1;counts=command(label+'-cleanup-'+str(attempt),sql+['SELECT (SELECT COUNT(*) FROM admission.global_table),(SELECT COUNT(*) FROM admission.branch_table),(SELECT COUNT(*) FROM admission.lock_table),(SELECT COUNT(*) FROM admission.undo_log WHERE log_status=0),(SELECT COUNT(*) FROM java_admission.undo_log WHERE log_status=0)']).strip()
                        if counts==b'0\t0\t0\t0\t0':break
                        need(rust.poll() is None and java.poll() is None and __import__('time').monotonic()<deadline,'Original participants did not finish cleanup');__import__('time').sleep(.1)
                    final=command(label+'-final',sql+['SELECT v FROM admission.same_global_records; SELECT v FROM java_admission.same_global_records']).decode().splitlines()
                    expected=[str(31 if shape=='shared' else 11),str(120 if shape=='separate' else 100)] if mode=='commit' else ['10','100'];need(final==expected,'Same-global final business differs')
                    command(label+'-rust-terminal',sql+["SELECT phase,terminal,commit_terminal,first_phase_committed,HEX(undo_sha256) FROM admission.seata_rs_at_branch_v1 WHERE "+where])
                    save(folder/'final-boundary.json',dict(sequence=len(relay.events),rust_pid=rust.pid,java_pid=java.pid))
                    put(folder/'rust-stop','final observed');put(folder/'java-stop','final observed')
                    need(rust.wait(timeout=20)==0 and java.wait(timeout=20)==0,'Original participant exit differs');rust=java=None
                    if axum:
                        put(folder/'axum-stop','original global terminal observed');need(axum_process.wait(timeout=20)==0,'Axum relay exit differs');axum_process=None
                    http.close();need(not http.errors,'Owned HTTP recorder failed');http=None
                    relay.close();relay=None;observations.append(dict(version=version,shape=shape,mode=mode,rust=phase,java=jphase,final=final));save(out/'observations.json',observations);print('HTTP_GLOBAL_CASE_PASS '+label,flush=True)
        command('java-oracle',[reg.JAVA,'-Duser.timezone=UTC','-Djava.io.tmpdir=D:/Temp','-cp',os.pathsep.join([str(classes),cp]),'SqlMatrixUndoOracle',out])
        need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Same-global frozen source drift')
        save(out/'result.json',dict(status='passed',versions=versions,shapes=shapes,modes=modes,globals=len(observations),tc_sha256=sha(jar),mocks=False,axum=axum,scope='same original XID over actual HTTP with Rust launcher and original Java HTTP/RM participant'))
    except Exception as error:save(out/'result.json',dict(status='incomplete_evidence',reason=str(error)));raise
    finally:
        support.stop(rust);support.stop(java);support.stop(axum_process)
        if http:http.close()
        if relay:relay.close()
        support.stop(tc)
        if container:
            identity=json.loads(command('cleanup-identity',['docker','inspect',container]))[0]
            need(identity['Id']==container and identity['Image']==IMAGE and identity['Config']['Labels']['seata.fixture.owner']==stamp,'Owned MySQL cleanup identity differs')
            command('stop-mysql',['docker','stop','--time=15',container],timeout=45)
            if axum:command('remove-mysql',['docker','rm',container])
        save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('JAVA_RUST_HTTP_GLOBAL_PASS '+str(out),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--versions',nargs='+',default=['1.99','1.85']);parser.add_argument('--shapes',nargs='+',default=['shared','separate']);parser.add_argument('--modes',nargs='+',default=['commit','rollback','java_failure','response_lost']);parser.add_argument('--axum',action='store_true');args=parser.parse_args();run(args.versions,args.shapes,args.modes,args.axum)
