"""Real normal-feature RM host processes with original Java TC and MySQL; no synthetic callbacks."""
import argparse
import datetime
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

TOKEN = 'rm-host-local-test-token-1234567890'


def run(versions,tc_tls=False,database_health=False):
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]
    out = ROOT/('docs/phase-2/evidence/mysql-rm-host-tls' if tc_tls else 'docs/phase-2/evidence/mysql-rm-host')/stamp
    if database_health:
        need(not tc_tls,'Health and TC TLS have separate acceptance matrices')
        out=ROOT/'docs/phase-2/evidence/mysql-rm-host-health'/stamp
    work = Path('D:/codex-builds')/('mysql-rm-host-'+stamp)
    out.mkdir(parents=True); work.mkdir(parents=True)
    print('RM_HOST '+str(out), flush=True)
    env = os.environ | dict(TEMP='D:/Temp', TMP='D:/Temp', PYTHONDONTWRITEBYTECODE='1',
        DOCKER_CONFIG='D:/Temp/seata-docker-config', CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),
        CARGO_PROFILE_TEST_DEBUG='0', CARGO_PROFILE_DEV_DEBUG='0', CARGO_INCREMENTAL='0', CARGO_BUILD_JOBS='2')
    for key in ['JAVA_TOOL_OPTIONS','JDK_JAVA_OPTIONS','_JAVA_OPTIONS','RUSTC','RUSTDOC','SEATA_CONFIG_NAME','SEATA_ENV']:
        env.pop(key,None)
    commands=[]

    def command(label, argv, data=None, expected=0, timeout=240):
        result=subprocess.run(list(map(str,argv)),cwd=work,env=env,input=data,capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        put(out/(label+'.stdout'),result.stdout);put(out/(label+'.stderr'),result.stderr)
        commands.append(dict(label=label,argv=list(map(str,argv)),exit_code=result.returncode));save(out/'commands.json',commands)
        need(result.returncode==expected,label+': '+(result.stdout+result.stderr)[-2500:].decode(errors='replace'))
        return result.stdout

    need(command('java-pin',['git','-C',reg.ORACLE,'rev-parse','HEAD']).decode().strip()==reg.PIN,'Java pin differs')
    jar=reg.ORACLE/'server/target/seata-server.jar';need(sha(jar)==reg.JAR_SHA,'Original Java TC differs')
    jars=[]
    for row in json.loads((BASE/'dependencies.json').read_bytes()):
        path=Path(row['path']);need(sha(path)==row['sha256'],'Java dependency differs')
        if not path.name.startswith(('mockito-','byte-buddy-','objenesis-','lombok-')):jars.append(path)
    save(out/'dependencies.json',[dict(path=str(p),sha256=sha(p)) for p in [jar,*jars]])
    files=[ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__).resolve(),ROOT/'tools/formal-source-junit/validate_rm_host.py',ROOT/'docs/phase-1/mysql-rm-host-contract.md',
        ROOT/'docs/phase-1/client-health-contract.md',ROOT/'tools/formal-source-junit/java_writer_jdbc_profile_tc.py',
        ROOT/'tools/java-go-at-shared-lock/proxy.py',ROOT/'tools/java-go-at-shared-lock/wire.py',
        ROOT/'tools/formal-tc-lock-coverage/live.py',ROOT/'tools/formal-rm-java/validate.py',
        ROOT/'docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml',
        Path(reg.__file__),Path(support.__file__)]
    if tc_tls:files += [ROOT/'tools/formal-source-junit/rm_host_tls_frontend.py',ROOT/'docs/phase-1/mysql-rm-host-tls-contract.md']
    if database_health:files += [ROOT/'tools/formal-source-junit/rm_host_database_health.py',ROOT/'docs/phase-1/mysql-rm-host-database-health-contract.md']
    for directory in ['crates','third_party','examples/mysql_rm_host']:
        files += [p for p in (ROOT/directory).rglob('*') if p.is_file()]
    frozen={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(files))}
    save(out/'source-inputs.json',frozen)
    binaries={}
    for version in versions:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
        command('build-'+version,['cargo','+'+version+'.0','build','--offline','--locked','--manifest-path',ROOT/'Cargo.toml','-p','seata-mysql-rm-host'])
        original=Path(env['CARGO_TARGET_DIR'])/'debug/seata-mysql-rm-host.exe'
        binary=work/('host-'+version+'.exe');put(binary,original.read_bytes())
        binaries[version]=dict(path=str(binary),sha256=sha(binary))
    save(out/'rust-binaries.json',binaries)
    material=work/'tls';other_material=work/'other-tls';tls_frontend=None
    if tc_tls:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/'.seata-target-nodebug')
        for label,folder in [('trusted',material),('untrusted',other_material)]:
            env['SEATA_TRANSPORT_TLS_MATERIAL']=str(folder)
            command('generate-'+label,['cargo','+1.99.0','test','--manifest-path',ROOT/'Cargo.toml','-p','seata-transport','--features','tls',
                '--test','tls_transport','--offline','--locked','export_java_tls_material','--','--ignored','--exact'])
            for name in ['root.der','server.der','client.der']:put(out/'certificates'/label/name,(folder/name).read_bytes())
        env.pop('SEATA_TRANSPORT_TLS_MATERIAL',None)
        frontend=module('rm_host_tls_frontend',ROOT/'tools/formal-source-junit/rm_host_tls_frontend.py')
        put(material/'invalid.key.der',b'not-a-private-key')
        put(material/'oversized.der',b'x'*65537)
        put(material/'empty.der',b'')
        put(material/'bounded-large.der',b'x'*65536)
        save(out/'tls-material.json',dict(path=str(material),other_path=str(other_material),private_keys_only_in_D=True,
            certificates=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted((out/'certificates').rglob('*.der'))]))
    db_port,tc_port=port(),port();need(db_port!=tc_port,'Port overlap')
    resource='jdbc:mysql://127.0.0.1:'+str(db_port)+'/admission'
    data=work/'data';data.mkdir()
    container=command('create',['docker','create','--pull=never','--name','rm-host-'+stamp.replace('_','-'),'--label','seata.fixture.owner='+stamp,
        '--mount','type=bind,source='+data.as_posix()+',target=/var/lib/mysql','-p','127.0.0.1:'+str(db_port)+':3306',
        '-e','MYSQL_ROOT_PASSWORD='+PASSWORD,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=admission',IMAGE]).decode().strip()
    sql=['docker','exec','-e','MYSQL_PWD='+PASSWORD,container,'mysql','--default-character-set=utf8mb4','-h127.0.0.1','-uroot','-r','-N','-B','admission','-e']
    template_path=ROOT/'docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml'
    tc=host=relay=None;handles=[];observations=[]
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
        if database_health:
            import rm_host_database_health as health
            health.configure(command,sql)
        config=re.sub(r'service-port: \d+','service-port: '+str(tc_port),template_path.read_text())
        config=re.sub(r'path: .*?/logs','path: '+work.as_posix()+'/logs',config)
        config=re.sub(r'jdbc:mysql://127\.0\.0\.1:\d+/admission',resource,config)
        put(work/'application.yml',config);put(out/'application.yml',config)
        args=[reg.JAVA,'-XX:ActiveProcessorCount=2','-Xmx512m','-Duser.timezone=UTC','-Djava.io.tmpdir=D:/Temp','-Duser.home='+str(work),
            '-Dspring.config.location=file:'+(work/'application.yml').as_posix(),'-Dloader.path='+next(p for p in jars if p.name=='mysql-connector-java-8.0.27.jar').as_posix(),
            '-cp',jar,'org.springframework.boot.loader.launch.PropertiesLauncher','-h','127.0.0.1']
        save(out/'tc-command.json',dict(argv=list(map(str,args)),sha256=sha(jar)))
        tc=support.spawn(args,work,env,out,'tc');support.wait_owned(tc,tc_port,env)
        proxy=module('rm_host_native_proxy',ROOT/'tools/java-go-at-shared-lock/proxy.py')

        def probe(address,path,token=TOKEN):
            connection=http.client.HTTPConnection(address,timeout=3)
            connection.request('GET',path,headers={'Authorization':'Bearer '+token})
            response=connection.getresponse();status=response.status;body=response.read().decode();connection.close()
            return dict(status=status,body=body)

        for version in versions:
            folder=out/version;folder.mkdir()
            journal=folder/'branches.log'
            client=json.loads((ROOT/'crates/seata_client/tests/data/client_config.json').read_bytes())
            client.update(roles='rm',startup_timeout_ms=10000)
            client['identity'].update(application_id='rm-host-rust',transaction_service_group='cross_lock')
            settings=dict(schema_version=1,database=dict(host='127.0.0.1',port=db_port,user='root',password_env='SEATA_HOST_PASSWORD',database='admission',jdbc_profile=1,
                maximum_connections=4,acquire_timeout_ms=3000,operation_timeout_ms=20000,no_auto_value_on_zero=False,tls=dict(mode='insecure_loopback')),
                journal=dict(path=str(journal),max_branches=128,max_file_bytes=1048576,max_record_bytes=65536,max_leases=16),
                metrics=dict(address='127.0.0.1:0',token_env='SEATA_HOST_TOKEN'))
            scenarios=['shutdown','eof','invalid','default_stdin','restart','binding','occupied','startup_timeout','reopen']
            if tc_tls:scenarios += ['wrong_san','wrong_root','wrong_client','missing_key','invalid_key','mismatched_key','oversized_root','empty_root','total_budget']
            if database_health:scenarios += ['database_health']
            for scenario in scenarios:
                case=folder/scenario;case.mkdir();doc=json.loads(json.dumps(client));host_doc=json.loads(json.dumps(settings));occupied=None
                listener=port();relay=proxy.WireProxy(case,listener,tc_port);relay.start()
                doc['network']['endpoint']='127.0.0.1:'+str(listener)
                if tc_tls:
                    tls_frontend=frontend.Frontend(material,'127.0.0.1:'+str(listener),'rm-host')
                    doc['transport']='mutual_tls';doc['network']['endpoint']='127.0.0.1:'+str(tls_frontend.port)
                    host_doc['tc_tls']=dict(server_name='seata.example.test',roots_der=[str(material/'root.der')],
                        certificate_chain_der=[str(material/'client.der')],private_key_der=str(material/'client.key.der'))
                    tls=host_doc['tc_tls']
                    if scenario=='wrong_san':tls['server_name']='wrong.example.test'
                    if scenario=='wrong_root':tls['roots_der']=[str(other_material/'root.der')]
                    if scenario=='wrong_client':tls.update(certificate_chain_der=[str(other_material/'client.der')],private_key_der=str(other_material/'client.key.der'))
                    if scenario=='missing_key':tls['private_key_der']=str(material/'missing.key.der')
                    if scenario=='invalid_key':tls['private_key_der']=str(material/'invalid.key.der')
                    if scenario=='mismatched_key':tls['private_key_der']=str(other_material/'client.key.der')
                    if scenario=='oversized_root':tls['roots_der']=[str(material/'oversized.der')]
                    if scenario=='empty_root':tls['roots_der']=[str(material/'empty.der')]
                    if scenario=='total_budget':
                        tls['roots_der']=[str(material/'bounded-large.der')]*17
                    if scenario in ['wrong_san','wrong_root','wrong_client']:doc['startup_timeout_ms']=1500
                if scenario=='binding':command(version+'-wrong-binding',sql+['UPDATE seata_rs_at_resource_binding SET jdbc_profile=2 WHERE slot=1'])
                if scenario=='database_health':host_doc['database']['user']='health_host'
                if scenario=='occupied':
                    occupied=socket.socket();occupied.bind(('127.0.0.1',0));occupied.listen();host_doc['metrics']['address']='127.0.0.1:'+str(occupied.getsockname()[1])
                if scenario=='startup_timeout':doc['network']['endpoint']='127.0.0.1:'+str(port());doc['startup_timeout_ms']=100
                save(case/'client.json',doc);save(case/'host.json',host_doc)
                args=[binaries[version]['path'],'--client-config',str(case/'client.json'),'--host-config',str(case/'host.json')]
                if scenario!='default_stdin':args+=['--stdin-shutdown']
                stdout=(case/'host.stdout').open('wb');stderr=(case/'host.stderr').open('wb');handles.extend([stdout,stderr])
                before=relay.connections
                host=subprocess.Popen(args,cwd=work,env=env|dict(SEATA_HOST_PASSWORD=PASSWORD,SEATA_HOST_TOKEN=TOKEN),
                    stdin=subprocess.PIPE if scenario!='default_stdin' else subprocess.DEVNULL,stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW)
                save(case/'command.json',dict(argv=args,pid=host.pid,sha256=binaries[version]['sha256']))
                failures={'binding':(1,'database_binding'),'occupied':(1,'metrics_start'),'startup_timeout':(1,'client_start'),
                    'wrong_san':(1,'client_start'),'wrong_root':(1,'client_start'),'wrong_client':(1,'client_start'),
                    'missing_key':(78,'configuration_file'),'invalid_key':(78,'tc_tls_material'),'mismatched_key':(78,'tc_tls_material'),
                    'oversized_root':(78,'configuration_file'),'empty_root':(78,'configuration_file'),'total_budget':(78,'tc_tls_budget')}
                if scenario in failures:
                    expected_code,stage=failures[scenario]
                    need(host.wait(timeout=20)==expected_code,'Expected startup failure')
                    need((case/'host.stdout').read_bytes()==b'','Failure published startup')
                    error=json.loads((case/'host.stderr').read_bytes());need(error['stage']==stage,'Wrong failure stage: '+str(error))
                    need(not any(error[k] for k in ['client_cleanup_failed','database_cleanup_failed','metrics_cleanup_failed']),'Cleanup failed')
                    if scenario=='binding':
                        need(relay.connections==before,'Bad binding reached TC');command(version+'-restore-binding',sql+['UPDATE seata_rs_at_resource_binding SET jdbc_profile=1 WHERE slot=1'])
                    if occupied:occupied.close()
                    if tc_tls:save(case/'transport-tls.json',tls_frontend.stop());tls_frontend=None
                    observations.append(dict(version=version,scenario=scenario,error=error));host=None;relay.close();relay=None;continue
                wait(lambda:(case/'host.stdout').stat().st_size>0,host,version+' '+scenario+' startup',seconds=20)
                event=json.loads((case/'host.stdout').read_bytes().splitlines()[0]);need(event['event']=='started' and event['pid']==host.pid,'Startup event differs')
                address=event['address'];live=probe(address,'/livez');ready=probe(address,'/readyz');metrics=probe(address,'/metrics');unauthorized=probe(address,'/readyz','wrong')
                need(live==dict(status=200,body='live\n') and ready==dict(status=200,body='ready\n'),'Healthy endpoint differs')
                need('seata_client_ready 1\n' in metrics['body'] and 'seata_client_accepting 1\n' in metrics['body'],'Readiness metrics differ')
                need(unauthorized['status']==401 and TOKEN not in unauthorized['body'],'Authentication differs')
                if scenario=='database_health':health.run(version,case,host,address,probe,command,sql,container)
                if scenario=='default_stdin':
                    time.sleep(.2);need(host.poll() is None,'Default stdin closed process');host.kill();host.wait(timeout=10);expected='owned kill'
                else:
                    if scenario!='eof':host.stdin.write(b'replay\n' if scenario=='invalid' else b'shutdown\n');host.stdin.flush()
                    host.stdin.close();expected=64 if scenario=='invalid' else 0
                    need(host.wait(timeout=20)==expected,'Shutdown exit differs')
                    events=[json.loads(line) for line in (case/'host.stdout').read_bytes().splitlines()]
                    if expected==0:need(events[-1]==dict(schema_version=1,event='stopped',clean=True),'Clean stop event missing')
                    else:need(len(events)==1 and json.loads((case/'host.stderr').read_bytes())['stage']=='usage','Invalid control not rejected')
                with socket.socket() as check:need(check.connect_ex(tuple(address.rsplit(':',1)[0:1]+[int(address.rsplit(':',1)[1])]))!=0,'Listener survived process')
                observations.append(dict(version=version,scenario=scenario,start=event,live=live,ready=ready,unauthorized=unauthorized,exit_code=expected))
                host=None
                if tc_tls:save(case/'transport-tls.json',tls_frontend.stop());tls_frontend=None
                relay.close();relay=None
            print('RM_HOST_VERSION_PASS '+version,flush=True)
        counts=command('final-counts',sql+['SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table),(SELECT COUNT(*) FROM undo_log)']).strip()
        need(counts==b'0\t0\t0\t0','Host unexpectedly created business transactions')
        need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Runtime source drift')
        save(out/'observations.json',observations)
        save(out/'result.json',dict(status='passed',versions=versions,process_cases=len(observations),tc_sha256=sha(jar),mocks=False,
            scope=('normal-feature host database readiness across binding, permission and server restart; same process and original TC registration' if database_health else
                'normal-feature RM host mutual TLS via authenticated loopback terminator to original TC; no plaintext fallback' if tc_tls else
                'normal-feature RM host startup, binding admission, HTTP and shutdown with original TC; Pending recovery remains separate')))
    finally:
        if host and host.poll() is None:host.kill();host.wait(timeout=10)
        for handle in handles:handle.close()
        if tls_frontend:save(out/'interrupted-transport-tls.json',tls_frontend.stop())
        if relay:relay.close()
        support.stop(tc);command('stop-mysql',['docker','stop','--time=15',container],timeout=40)
        save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('RM_HOST_PASS '+str(out),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--versions',default='1.99,1.85');parser.add_argument('--tc-tls',action='store_true')
    parser.add_argument('--database-health',action='store_true')
    args=parser.parse_args();run(args.versions.split(','),args.tc_tls,args.database_health)
