"""Original TC retries a real rbatis branch across host death, Undo tampering and byte restoration."""
import argparse
import datetime
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
import uuid
from java_writer_jdbc_profile_tc import ROOT, BASE, MIGRATIONS, IMAGE, PASSWORD, module, need, put, reg, save, sha, support, port, wait
from rm_host_recovery_proxy import RecoveryWireProxy

TOKEN='rm-host-recovery-test-token-1234567890'
TEST='original_tc_retries_same_branch_after_host_crash_and_undo_restore'


def run(versions,directions,tls_renewal=False,database_tls=False,least_privilege=False,access_health=False):
    stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]
    out=ROOT/('docs/phase-2/evidence/mysql-rm-host-renewal' if tls_renewal else 'docs/phase-2/evidence/mysql-rm-host-recovery')/stamp
    if database_tls:
        need(not tls_renewal,'Database TLS and TC renewal have separate acceptance matrices')
        out=ROOT/'docs/phase-2/evidence/mysql-rm-host-database-tls'/stamp
    if least_privilege:
        need(database_tls and not tls_renewal,'Least privilege requires the explicit database TLS profile')
        out=ROOT/'docs/phase-2/evidence/mysql-rm-host-privileges'/stamp
    if access_health:
        need(least_privilege,'Access health requires separated database permissions')
        out=ROOT/'docs/phase-2/evidence/mysql-rm-host-access-health'/stamp
    work=Path('D:/codex-builds')/('mysql-rm-host-recovery-'+stamp)
    out.mkdir(parents=True);work.mkdir(parents=True);print('HOST_RECOVERY '+str(out),flush=True)
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',PYTHONDONTWRITEBYTECODE='1',DOCKER_CONFIG='D:/Temp/seata-docker-config',
        CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    for key in ['JAVA_TOOL_OPTIONS','JDK_JAVA_OPTIONS','_JAVA_OPTIONS','RUSTC','RUSTDOC','SEATA_CONFIG_NAME','SEATA_ENV']:env.pop(key,None)
    commands=[]

    def command(label,argv,data=None,timeout=240,extra_env=None):
        result=subprocess.run(list(map(str,argv)),cwd=work,env=env|(extra_env or {}),input=data,capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        put(out/(label+'.stdout'),result.stdout);put(out/(label+'.stderr'),result.stderr)
        commands.append(dict(label=label,argv=list(map(str,argv)),exit_code=result.returncode));save(out/'commands.json',commands)
        need(result.returncode==0,label+': '+(result.stdout+result.stderr)[-3000:].decode(errors='replace'));return result.stdout

    need(command('java-pin',['git','-C',reg.ORACLE,'rev-parse','HEAD']).decode().strip()==reg.PIN,'Java pin differs')
    command('branch-status-source',['git','-C',reg.ORACLE,'show',reg.PIN+':core/src/main/java/org/apache/seata/core/model/BranchStatus.java'])
    jar=reg.ORACLE/'server/target/seata-server.jar';need(sha(jar)==reg.JAR_SHA,'Original TC differs')
    need(sha(BASE/'catalog.json')=='59b408719803b44b61a0cceed9f43444a2a1de70e1c6386a6ed7fbd25a658799','Dependency baseline differs')
    jars=[]
    for row in json.loads((BASE/'dependencies.json').read_bytes()):
        path=Path(row['path']);need(sha(path)==row['sha256'],'Java dependency differs')
        if not path.name.startswith(('mockito-','byte-buddy-','objenesis-','lombok-')):jars.append(path)
    save(out/'dependencies.json',[dict(path=str(p),sha256=sha(p)) for p in [jar,*jars]])
    template=ROOT/'docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml'
    inputs=[ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__).resolve(),BASE/'catalog.json',BASE/'dependencies.json',template,ROOT/'docs/phase-1/mysql-rm-host-contract.md',
        ROOT/'tools/formal-source-junit/SqlMatrixUndoOracle.java',ROOT/'tools/formal-source-junit/rm_host_recovery_proxy.py',ROOT/'tools/formal-source-junit/validate_rm_host_recovery.py',
        ROOT/'tools/formal-source-junit/java_writer_jdbc_profile_tc.py',ROOT/'tools/formal-tc-lock-coverage/live.py',
        ROOT/'tools/formal-rm-java/validate.py',ROOT/'tools/java-go-at-shared-lock/proxy.py',ROOT/'tools/java-go-at-shared-lock/wire.py',
        ROOT/'tools/go-java-v1-real-at/verify.py',Path(reg.__file__),Path(support.__file__)]
    if tls_renewal:inputs += [ROOT/'docs/phase-1/mysql-rm-host-renewal-contract.md',ROOT/'tools/formal-source-junit/rm_host_tls_frontend.py']
    if database_tls:inputs += [ROOT/'docs/phase-1/mysql-rm-host-database-tls-contract.md',ROOT/'tools/formal-source-junit/rm_host_mysql_tls.py']
    if least_privilege:inputs += [ROOT/'docs/phase-1/mysql-rm-host-privileges-contract.md',ROOT/'tools/formal-source-junit/rm_host_least_privilege.py',ROOT/'tools/formal-source-junit/validate_rm_host_privileges.py',ROOT/'tools/formal-source-junit/rm_host_process_proxy.py',*sorted((ROOT/'deploy/mysql').glob('*'))]
    if access_health:inputs += [ROOT/'docs/phase-1/mysql-rm-host-access-health-contract.md',ROOT/'tools/formal-source-junit/rm_host_access_health.py']
    for directory in ['crates','third_party','examples/mysql_rm_host']:inputs += [p for p in (ROOT/directory).rglob('*') if p.is_file()]
    frozen={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(inputs))};save(out/'source-inputs.json',frozen)
    if least_privilege:
        for name in frozen:put(out/'source'/name,(ROOT/name).read_bytes())
    classes=work/'classes';classes.mkdir();cp=os.pathsep.join(map(str,jars))
    argfile=work/'compile.args';put(argfile,'\n'.join('"'+str(a).replace('\\','/')+'"' for a in ['-encoding','UTF-8','-cp',cp,'-d',classes,ROOT/'tools/formal-source-junit/SqlMatrixUndoOracle.java']))
    command('compile-oracle',[reg.JAVA.with_name('javac.exe'),'@'+str(argfile)])
    for path in classes.rglob('*.class'):put(out/'classes'/path.relative_to(classes),path.read_bytes())
    binaries={}
    for version in versions:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
        command('build-host-'+version,['cargo','+'+version+'.0','build','--offline','--locked','--manifest-path',ROOT/'Cargo.toml','-p','seata-mysql-rm-host'])
        host=work/('host-'+version+'.exe');put(host,(Path(env['CARGO_TARGET_DIR'])/'debug/seata-mysql-rm-host.exe').read_bytes())
        raw=command('build-producer-'+version,['cargo','+'+version+'.0','test','--offline','--locked','--manifest-path',ROOT/'Cargo.toml','-p','seata-client',
            '--features','experimental_changed_commit,tls' if tls_renewal else 'experimental_changed_commit','--test','live_rm_host_recovery','--no-run','--message-format=json'])
        artifacts=[json.loads(line) for line in raw.splitlines() if line.startswith(b'{')]
        original,=[Path(a['executable']) for a in artifacts if a.get('executable') and a['target']['name']=='live_rm_host_recovery']
        producer=work/('producer-'+version+'.exe');put(producer,original.read_bytes())
        binaries[version]=dict(host=dict(path=str(host),sha256=sha(host)),producer=dict(path=str(producer),sha256=sha(producer)))
    save(out/'rust-binaries.json',binaries)
    material=work/'tls';tls_frontend=None
    if tls_renewal:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/'.seata-target-nodebug');env['SEATA_TRANSPORT_TLS_MATERIAL']=str(material)
        command('generate-renewal',['cargo','+1.99.0','test','--offline','--locked','--manifest-path',ROOT/'Cargo.toml','-p','seata-transport',
            '--features','tls','--test','tls_transport','export_renewal_tls_material','--','--ignored','--exact'])
        env.pop('SEATA_TRANSPORT_TLS_MATERIAL',None)
        for name in ['root.der','server.der','client.der','renewed-client.der','peer-trust-binding.bin']:put(out/'certificates'/name,(material/name).read_bytes())
        save(out/'tls-material.json',dict(path=str(material),private_keys_only_in_D=True,
            certificates=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted((out/'certificates').iterdir())]))
        frontend=module('rm_host_renewal_tls_frontend',ROOT/'tools/formal-source-junit/rm_host_tls_frontend.py')
    mysql_material=None
    if database_tls:
        import rm_host_mysql_tls as mysql_tls
        mysql_material=mysql_tls.prepare(work,out,env,command)
    db_port,tc_port=port(),port();need(db_port!=tc_port,'Port overlap');resource='jdbc:mysql://127.0.0.1:'+str(db_port)+'/admission'
    data=work/'data';data.mkdir()
    container=command('create',['docker','create','--pull=never','--name','host-recovery-'+stamp.replace('_','-'),'--label','seata.fixture.owner='+stamp,
        '--mount','type=bind,source='+data.as_posix()+',target=/var/lib/mysql','-p','127.0.0.1:'+str(db_port)+':3306',
        '-e','MYSQL_ROOT_PASSWORD='+PASSWORD,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=admission',
        *(mysql_tls.server_args(mysql_material) if database_tls else []),IMAGE,
        *(mysql_tls.server_options() if database_tls else [])]).decode().strip()
    sql=['docker','exec','-e','MYSQL_PWD='+PASSWORD,container,'mysql','--default-character-set=utf8mb4','-h127.0.0.1','-uroot','-r','-N','-B','admission','-e']
    tc=producer=host=relay=None;handles=[];observations=[]
    try:
        need(command('image',['docker','inspect','--format={{.Image}}',container]).decode().strip()=='sha256:a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902','MySQL image differs')
        command('start',['docker','start',container]);command('ready',['docker','exec',container,'mysqladmin','-h127.0.0.1','-uroot','-p'+PASSWORD,'--wait=60','ping'])
        ddl=b''.join(command(label+'-schema',['git','-C',reg.ORACLE,'show',reg.PIN+':'+path]) for label,path in [('server','script/server/db/mysql.sql'),('undo','script/client/at/db/mysql.sql')])
        for name in ['001_seata_rs_at_branch_v1.sql','002_seata_rs_at_registration_origin.sql','003_seata_rs_at_commit_decision.sql',
            '004_seata_rs_at_first_phase_witness.sql','005_seata_rs_at_resource_binding.sql','006_seata_rs_at_commit_attempt.sql',
            '007_seata_rs_at_commit_report_started.sql','011_seata_rs_at_tinyint_profile_binding.sql','013_seata_rs_at_undo_checksum.sql','021_seata_rs_at_jdbc_profile_binding.sql']:
            ddl+=(MIGRATIONS/name).read_bytes()+b'\n'
        ddl+=("INSERT INTO seata_rs_at_resource_binding(slot,resource_id,tinyint1_is_bit,jdbc_profile) VALUES(1,X'"+resource.encode().hex()+"',1,1)").encode()
        command('schema',['docker','exec','-i','-e','MYSQL_PWD='+PASSWORD,container,'mysql','-uroot','admission'],data=ddl)
        if database_tls:mysql_tls.configure(command,sql,out)
        if least_privilege:
            import rm_host_least_privilege as privilege
            privilege.configure(command,sql,out,work,env,container)
        if access_health:
            import rm_host_access_health as access
            command('access-health-schema',sql+["CREATE TABLE access_health_records(id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,v INT NOT NULL) ENGINE=InnoDB AUTO_INCREMENT=1000; INSERT INTO access_health_records VALUES(1,10); GRANT SELECT,INSERT,DELETE ON admission.access_health_records TO 'host_tls_one'@'%', 'host_tls_two'@'%'; GRANT UPDATE(v) ON admission.access_health_records TO 'host_tls_one'@'%', 'host_tls_two'@'%'"])
        config=re.sub(r'service-port: \d+','service-port: '+str(tc_port),template.read_text())
        config=re.sub(r'path: .*?/logs','path: '+work.as_posix()+'/logs',config)
        config=re.sub(r'jdbc:mysql://127\.0\.0\.1:\d+/admission',resource,config)
        if database_tls:config=mysql_tls.jdbc(config,mysql_material)
        put(work/'application.yml',config);put(out/'application.yml',config)
        args=[reg.JAVA,'-XX:ActiveProcessorCount=2','-Xmx512m','-Duser.timezone=UTC','-Djava.io.tmpdir=D:/Temp','-Duser.home='+str(work),
            '-Dspring.config.location=file:'+(work/'application.yml').as_posix(),'-Dloader.path='+next(p for p in jars if p.name=='mysql-connector-java-8.0.27.jar').as_posix(),
            '-cp',jar,'org.springframework.boot.loader.launch.PropertiesLauncher','-h','127.0.0.1']
        save(out/'tc-command.json',dict(argv=list(map(str,args)),sha256=sha(jar)))
        tc=support.spawn(args,work,env,out,'tc');support.wait_owned(tc,tc_port,env)

        def fetch(address,path='/metrics',expected=200):
            connection=http.client.HTTPConnection(address,timeout=3);connection.request('GET',path,headers={'Authorization':'Bearer '+TOKEN})
            response=connection.getresponse();body=response.read().decode();status=response.status;connection.close()
            if expected is None:return status,body
            need(status==expected,'Host probe failed');return body

        for version in versions:
            if database_tls:mysql_tls.rejections(version,binaries[version]['host']['path'],mysql_material,work,out,env,command,sql,db_port)
            for direction in directions:
                if database_tls:command(version+'-'+direction+'-reset-mysql-observer',sql+['TRUNCATE TABLE admission.host_tls_sessions'])
                label=version+'-'+direction;folder=out/label;folder.mkdir();listener=port()
                if least_privilege:
                    from rm_host_process_proxy import ProcessWireProxy
                    relay=ProcessWireProxy(folder,listener,tc_port)
                else:relay=RecoveryWireProxy(folder,listener,tc_port)
                relay.start()
                endpoint='127.0.0.1:'+str(listener)
                if tls_renewal:
                    tls_frontend=frontend.Frontend(material,endpoint,'rm-host-renewal',additional_clients=[(material/'renewed-client.der').read_bytes()])
                    endpoint='127.0.0.1:'+str(tls_frontend.port)
                extra=dict(SEATA_HOST_RECOVERY_OUT=str(folder),SEATA_HOST_RECOVERY_DIRECTION=direction,SEATA_MYSQL_PORT=str(db_port),
                    SEATA_MYSQL_DATABASE='admission',SEATA_MYSQL_PASSWORD=PASSWORD,SEATA_RM_ENDPOINT=endpoint)
                if tls_renewal:extra['SEATA_HOST_RECOVERY_TLS']=str(material)
                if database_tls:extra.update(SEATA_HOST_RECOVERY_MYSQL_TLS=str(mysql_material),SEATA_JAVA_MYSQL_TLS=str(mysql_material))
                if least_privilege:extra['SEATA_HOST_RECOVERY_MYSQL_USER']='host_tls_writer'
                producer=support.spawn([binaries[version]['producer']['path'],TEST,'--ignored','--exact','--nocapture'],ROOT,env|extra,folder,'producer')
                if least_privilege:save(folder/'producer-command.json',dict(pid=producer.pid,argv=[binaries[version]['producer']['path'],TEST,'--ignored','--exact','--nocapture'],sha256=binaries[version]['producer']['sha256']))
                wait((folder/'phase-held.json').exists,producer,label+' held',seconds=45)
                if least_privilege:mysql_tls.sessions(command,sql,label+'-writer-mysql-sessions','host_tls_writer')
                phase=json.loads((folder/'phase-held.json').read_bytes());need(phase['lock']=='rm_host_records:1','Exact branch lock differs')
                xid_hex=phase['xid'].encode().hex();branch=int(phase['branch_id']);where="xid=X'"+xid_hex+"' AND branch_id="+str(branch)
                undo_query="SELECT HEX(rollback_info) FROM undo_log WHERE xid=CONVERT(X'"+xid_hex+"' USING utf8mb4) AND branch_id="+str(branch)+" AND log_status=0"
                original=(folder/'original.undo.json').read_bytes()
                need(command(label+'-original-undo',sql+[undo_query]).decode().strip().lower()==original.hex(),'Atomic Undo bytes differ')
                control_query='SELECT phase,terminal,commit_terminal,first_phase_committed,HEX(undo_sha256) FROM seata_rs_at_branch_v1 WHERE '+where
                held=command(label+'-held-control',sql+[control_query]).decode().strip().split('\t')
                need(held[1:4]==['0','0','1'] and held[4].lower()==hashlib.sha256(original).hexdigest(),'Atomic control witness differs')
                need(command(label+'-phase-one-business',sql+['SELECT v FROM rm_host_records WHERE id=1']).strip()==b'11','Committed rbatis value differs')
                command(label+'-phase-one-tc',sql+["SELECT xid,branch_id,resource_id,status FROM branch_table WHERE "+where+"; SELECT xid,branch_id,table_name,pk FROM lock_table WHERE xid=X'"+xid_hex+"'"])
                client=json.loads((ROOT/'crates/seata_client/tests/data/client_config.json').read_bytes());client.update(roles='rm',startup_timeout_ms=10000)
                client['identity'].update(application_id='rm-host-rust',transaction_service_group='cross_lock');client['network']['endpoint']=endpoint
                settings=dict(schema_version=1,database=dict(host='127.0.0.1',port=db_port,user='root',password_env='SEATA_HOST_PASSWORD',database='admission',jdbc_profile=1,
                    maximum_connections=4,acquire_timeout_ms=3000,operation_timeout_ms=20000,no_auto_value_on_zero=False,tls=dict(mode='insecure_loopback')),
                    journal=dict(path=str(folder/'branches.log'),max_branches=128,max_file_bytes=8388608,max_record_bytes=65536,max_leases=16),metrics=dict(address='127.0.0.1:0',token_env='SEATA_HOST_TOKEN'))
                if tls_renewal:
                    client['transport']='mutual_tls'
                    settings['tc_tls']=dict(server_name='seata.example.test',roots_der=[str(material/'root.der')],certificate_chain_der=[str(material/'client.der')],private_key_der=str(material/'client.key.der'))
                if database_tls:settings['database'].update(user='host_tls_one',tls=mysql_tls.tls_settings(mysql_material))
                if access_health:settings['at_permissions']=dict(business_tables=['rm_host_records','access_health_records'],check_timeout_ms=2000)
                save(folder/'client.json',client);save(folder/'host.json',settings)

                def start_host(name):
                    if database_tls:settings['database']['user']='host_tls_two' if name=='host-two' else 'host_tls_one'
                    if tls_renewal and name=='host-two':
                        settings['tc_tls'].update(certificate_chain_der=[str(material/'renewed-client.der')],private_key_der=str(material/'renewed-client.key.der'))
                    save(folder/(name+'-host.json'),settings)
                    stdout=(folder/(name+'.stdout')).open('wb');stderr=(folder/(name+'.stderr')).open('wb');handles.extend([stdout,stderr])
                    argv=[binaries[version]['host']['path'],'--client-config',str(folder/'client.json'),'--host-config',str(folder/(name+'-host.json')),'--stdin-shutdown']
                    process=subprocess.Popen(argv,cwd=work,env=env|dict(SEATA_HOST_PASSWORD=PASSWORD,SEATA_HOST_TOKEN=TOKEN),stdin=subprocess.PIPE,
                        stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW)
                    save(folder/(name+'-command.json'),dict(argv=argv,pid=process.pid,sha256=binaries[version]['host']['sha256']))
                    wait(lambda:(folder/(name+'.stdout')).stat().st_size>0,process,label+' '+name+' ready',seconds=20)
                    event=json.loads((folder/(name+'.stdout')).read_bytes().splitlines()[0]);need(event['pid']==process.pid and event['event']=='started','Host startup differs')
                    need(fetch(event['address'],'/readyz')=='ready\n','Host not ready');return process,event

                host,first=start_host('host-one')
                if access_health:access.matrix(command,sql,label,host,first,fetch,folder)
                if database_tls:mysql_tls.sessions(command,sql,label+'-host-one-mysql-sessions','host_tls_one')
                put(folder/'end.request','end once')
                pending='seata_rm_journal_branches{phase="'+direction+'",state="pending"} 1\n'
                wait(lambda:pending in fetch(first['address']),host,label+' durable Pending',seconds=15)
                put(folder/'pending.metrics',fetch(first['address']));need(host.poll() is None,'Host died before owned kill')
                host.kill();exit_code=host.wait(timeout=10);save(folder/'host-one-killed.json',dict(pid=host.pid,exit_code=exit_code,pending_observed=True,proxy_sequence=len(relay.events)))
                host=None;put(folder/'host-one-stopped','owned process is terminal')
                if database_tls:mysql_tls.sessions(command,sql,label+'-host-one-mysql-closed','host_tls_one',False)
                wait((folder/'tampered.json').exists,producer,label+' tampered',seconds=20)
                host,second=start_host('host-two')
                if database_tls:mysql_tls.sessions(command,sql,label+'-host-two-mysql-sessions','host_tls_two')
                failure='seata_mysql_control_total{operation="'+direction+'",outcome="before_commit_error"}'
                def rejected():
                    text=fetch(second['address']);return any(line.startswith(failure+' ') and int(line.rsplit(' ',1)[1])>0 for line in text.splitlines())
                wait(rejected,host,label+' checksum rejection',seconds=45);put(folder/'rejected.metrics',fetch(second['address']))
                corrupt=command(label+'-corrupt-undo',sql+[undo_query]).decode().strip().lower();need(bytes.fromhex(corrupt)==original+b' ','Tampered Undo changed unexpectedly')
                rejected_control=command(label+'-rejected-control',sql+[control_query]).decode().strip().split('\t')
                need(rejected_control[1:4]==['0','0','1'] and rejected_control[4].lower()==phase['checksum'],'Tampered branch advanced terminal state')
                need(command(label+'-rejected-business',sql+['SELECT v FROM rm_host_records WHERE id=1']).strip()==b'11','Tampered branch changed business data')
                if least_privilege:privilege.revoke(command,sql,label)
                put(folder/'restore.request','restore exact original bytes');wait((folder/'restored.json').exists,producer,label+' restored',seconds=20)
                if least_privilege:privilege.wait_denied(command,sql,label,host,second,fetch,folder,original,undo_query,control_query,phase['checksum'],direction,access_health)
                wait((folder/'finished.json').exists,producer,label+' original TC finished',seconds=70)
                final_expected=['1','0','1','1'] if direction=='commit' else ['2','1','0','1']
                def terminal():return command(label+'-terminal-'+str(len(commands)),sql+[control_query]).decode().strip().split('\t')[:4]==final_expected
                wait(terminal,producer,label+' durable terminal',seconds=30)
                final_control=command(label+'-final-control',sql+[control_query]).decode().strip().split('\t')
                final_value=command(label+'-final-business',sql+['SELECT v FROM rm_host_records WHERE id=1']).decode().strip()
                need(final_value==('11' if direction=='commit' else '10'),'Independent final business value differs')
                command(label+'-final-fences',sql+["SELECT xid,branch_id,log_status FROM undo_log WHERE xid=X'"+xid_hex+"' AND branch_id="+str(branch)])
                completed='seata_rm_journal_branches{phase="'+direction+'",state="completed"} 1\n'
                wait(lambda:completed in fetch(second['address']),host,label+' durable Completed',seconds=20);put(folder/'completed.metrics',fetch(second['address']))
                need(host.poll() is None and host.pid==second['pid'],'Second host was replaced during restoration')
                if database_tls:mysql_tls.sessions(command,sql,label+'-host-two-final-mysql-sessions','host_tls_two')
                host.stdin.write(b'shutdown\n');host.stdin.flush();host.stdin.close();need(host.wait(timeout=20)==0,'Second host failed shutdown');host=None
                stopped=[json.loads(line) for line in (folder/'host-two.stdout').read_bytes().splitlines()][-1]
                if database_tls:mysql_tls.sessions(command,sql,label+'-host-two-mysql-closed','host_tls_two',False)
                need(stopped==dict(schema_version=1,event='stopped',clean=True),'Clean second-host stop missing')
                with socket.socket() as check:
                    check.settimeout(3);address,number=second['address'].rsplit(':',1)
                    need(check.connect_ex((address,int(number)))!=0,'Second-host listener survived shutdown')
                save(folder/'host-two-cleaned.json',dict(pid=second['pid'],exit_code=0,listener_closed=True))
                put(folder/'host-two-stopped','clean stop observed');need(producer.wait(timeout=20)==0,'Producer/journal reopening failed');producer=None
                counts=command(label+'-counts',sql+['SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table),(SELECT COUNT(*) FROM undo_log WHERE log_status=0)']).strip()
                need(counts==b'0\t0\t0\t0','Original TC or Normal Undo still active')
                observations.append(dict(version=version,direction=direction,phase=phase,host_one=first,host_two=second,rejected_control=rejected_control,final_control=final_control,final_value=int(final_value)))
                if tls_renewal:save(folder/'transport-tls.json',tls_frontend.stop());tls_frontend=None
                relay.close();relay=None;save(out/'observations.json',observations);print('HOST_RECOVERY_CASE_PASS '+label,flush=True)
        command('java-oracle',[reg.JAVA,'-Duser.timezone=UTC','-Djava.io.tmpdir=D:/Temp','-Xlog:class+load=info:file='+(out/'oracle-class-load.log').as_posix(),
            '-cp',os.pathsep.join([str(classes),cp]),'SqlMatrixUndoOracle',out])
        need(len(json.loads((out/'java-oracle.json').read_bytes())['cases'])==len(observations),'Original parser count differs')
        need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Frozen source drift')
        save(out/'result.json',dict(status='passed',versions=versions,directions=directions,globals=len(observations),tc_sha256=sha(jar),mocks=False,
            database_tls=database_tls,least_privilege=least_privilege,access_health=access_health,
            scope=('normal-feature host verifies MySQL TLS identity and recovers original Pending through Undo restore' if database_tls else
                'normal-feature mTLS host renews client identity under same TC trust and recovers original Pending through Undo restore' if tls_renewal else
                'normal-feature host recovers durable Pending and rejects modified Undo; exact bytes restore permits same original TC branch completion')))
    finally:
        if host and host.poll() is None:host.kill();host.wait(timeout=10)
        support.stop(producer)
        for handle in handles:handle.close()
        if tls_frontend:save(out/'interrupted-transport-tls.json',tls_frontend.stop())
        if relay:relay.close()
        support.stop(tc);command('stop-mysql',['docker','stop','--time=15',container],timeout=40)
        save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('HOST_RECOVERY_PASS '+str(out),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--versions',default='1.99,1.85');parser.add_argument('--directions',default='commit,rollback');parser.add_argument('--tls-renewal',action='store_true')
    parser.add_argument('--database-tls',action='store_true');parser.add_argument('--least-privilege',action='store_true')
    parser.add_argument('--access-health',action='store_true')
    args=parser.parse_args();run(args.versions.split(','),args.directions.split(','),args.tls_renewal,args.database_tls,args.least_privilege,args.access_health)
