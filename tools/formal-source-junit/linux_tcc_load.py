"""Owned, continuously running normal TCC host with independent per-round SQL gates."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
import native_rm_host_recovery as prior
from native_rm_host_recovery import reg,BASE
from tcc_binding_runtime import ROOT,IMAGE
from linux_tcc_host import UBUNTU,JRE,PASSWORD,TOKEN
from linux_tcc_security import LinuxTccSecurity
from linux_tcc_tc_mtls import TccTcMtls,ready_json


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')


def main(version,seconds,maximum):
    assert version in ['199','185'] and 1<=seconds<=7200 and 4<=maximum<=20000 and maximum%4==0
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-sustained'/token
    work=Path('D:/codex-builds')/('linux-tcc-load-'+token)
    for p in [out,work/'data',work/'runtime/tmp',work/'artifacts',work/'case/producer',work/'case/host',out/'case']:
        p.mkdir(parents=True)
        r=subprocess.run(['compact','/C','/I','/Q',str(p)],capture_output=True);assert r.returncode==0
    env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config',TEMP=str(work/'runtime/tmp'),TMP=str(work/'runtime/tmp'))
    for key in ['JAVA_TOOL_OPTIONS','JDK_JAVA_OPTIONS','_JAVA_OPTIONS','SEATA_JAVA_MYSQL_TLS']:env.pop(key,None)
    security=None;containers=[];command_count=0
    def command(label,argv,data=None,expected=0,timeout=120,extra_env=None):
        nonlocal command_count
        argv=list(map(str,argv));r=subprocess.run(argv,cwd=ROOT,env=env|(extra_env or {}),input=data,capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        redact=lambda raw:security.redact_bytes(raw) if security else raw
        (out/(label+'.stdout')).write_bytes(redact(r.stdout));(out/(label+'.stderr')).write_bytes(redact(r.stderr))
        row=dict(label=label,argv=[security.redact(x) if security else x for x in argv],exit_code=r.returncode)
        with (out/'commands.jsonl').open('ab') as f:f.write(json.dumps(row).encode()+b'\n')
        command_count+=1
        if expected is not None and r.returncode!=expected:raise RuntimeError(label+': '+redact(r.stderr[-2000:]).decode(errors='replace'))
        return r
    def inspect(name):
        raw=command('inspect-'+str(command_count),['docker','inspect',name]).stdout
        return json.loads(security.redact(raw.decode()) if security else raw)[0]
    def create(name,image,options,argv):
        command('create-'+name,['docker','create','--pull=never','--name',name,'--label','seata.tcc.load.owner='+token,*options,image,*argv]);containers.append((name,image))
        command('start-'+name,['docker','start',name]);return inspect(name)
    def stop(name,expected=0):
        r=command('wait-'+name,['docker','wait',name],timeout=120);assert r.stdout.strip()==str(expected).encode()
        logs=command('logs-'+name,['docker','logs',name]);assert b'test result: ok. 1 passed;' in logs.stdout
        return inspect(name)
    def wait_file(path,name,seconds=90):
        deadline=time.monotonic()+seconds
        while not path.is_file():
            assert time.monotonic()<deadline
            if not inspect(name)['State']['Running']:assert path.is_file(),'Actor stopped before marker: '+path.name
            time.sleep(.1)
    def actor(name,binary,folder,extra,test,ignored=True):
        options=['--network','container:'+database,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532',
            '--mount',f'type=bind,source={work/"artifacts"},target=/artifacts,readonly','--mount',f'type=bind,source={folder},target=/seata-owned-runtime',*security.client_options(),*mtls.client_options(extra)]
        for key,value in extra.items():options+=['-e',key+'='+str(value)]
        return create(name,UBUNTU,options,['/artifacts/'+binary,*(['--ignored'] if ignored else []),'--exact',test,'--nocapture'])
    sources=sorted([p for folder in ['crates','examples/mysql_rm_host','third_party'] for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix in ['.rs','.toml','.sql']]+[ROOT/'Cargo.toml',ROOT/'Cargo.lock'])
    sources += [ROOT/'tools/formal-source-junit'/n for n in ['linux_tcc_load.py','linux_tcc_host.py','linux_tcc_security.py','linux_tcc_tc_mtls.py','linux_tc_mtls.py','linux_rm_host_mysql_tls.py','tcc_security_grants.py']]
    sources += [ROOT/'docs/phase-4/mysql-rm-host-tcc-sustained-load-contract.md']
    for module in list(sys.modules.values()):
        file=getattr(module,'__file__',None)
        if file:
            path=Path(file).resolve()
            if path.is_relative_to(ROOT) and path.suffix=='.py':sources.append(path)
    sources += [ROOT/'deploy/mysql'/n for n in ['tcc_writer_grants.sql.in','tcc_rm_grants.sql.in','at_metadata_grants.sql.in']]
    sources.append(ROOT/'docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml')
    sources=list(dict.fromkeys(sources))
    rows=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in sources];save(out/'source-inputs.json',rows)
    with zipfile.ZipFile(out/'source-inputs.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sources:z.writestr(p.relative_to(ROOT).as_posix(),p.read_bytes())
    prep=Path('D:/codex-builds/tcc-load-preparation-20261201');artifacts={}
    for key,manifest,target in [('actor',prep/('load-'+version+'.jsonl'),'live_tcc_load'),('sidecar',Path('E:/codex-builds/tcc-tc-mtls-fault-preparation-20261201')/('sidecar-'+version+'.jsonl'),'live_tc_tls_sidecar')]:
        raw=manifest.read_bytes();text=raw.decode('utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8');records=[json.loads(x) for x in text.splitlines() if x.startswith('{')]
        matches=[r for r in records if r.get('executable') and r['target']['name']==target];assert len(matches)==1
        original=Path(matches[0]['executable']);assert original.read_bytes()[:6]==b'\x7fELF\x02\x01'
        path=work/'artifacts'/(key+'-'+version);shutil.copyfile(original,path);artifacts[key+'-'+version]=dict(path=str(path),sha256=sha(path),compiler_artifact=matches[0]);(out/(key+'-build.jsonl')).write_text(text,encoding='utf-8')
    save(out/'artifacts.json',artifacts)
    session=None
    try:
        jar=reg.ORACLE/'server/target/seata-server.jar';assert sha(jar)==reg.JAR_SHA
        assert command('java-pin',['git','-C',reg.ORACLE,'rev-parse','HEAD']).stdout.decode().strip()==reg.PIN
        driver_row=next(r for r in json.loads((BASE/'dependencies.json').read_bytes()) if Path(r['path']).name=='mysql-connector-java-8.0.27.jar');driver=Path(driver_row['path']);assert sha(driver)==driver_row['sha256']
        save(out/'original-java.json',dict(pin=reg.PIN,jar_sha256=sha(jar),driver_sha256=sha(driver),test_overlay=False))
        security=LinuxTccSecurity(ROOT,work,out,command,prior,token,UBUNTU,save);security.prepare()
        mtls=TccTcMtls(ROOT,work,out,command,prior,token,UBUNTU,save,create,inspect,stop,actor,wait_file);mtls.prepare()
        database='tcc-load-db-'+token.replace('_','-')
        save(out/'mysql-started.json',create(database,IMAGE,['--mount',f'type=bind,source={work/"data"},target=/var/lib/mysql','-e','MYSQL_ROOT_PASSWORD='+PASSWORD,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=admission',*security.mount()],security.server_options()))
        mysql=['docker','exec','-e','MYSQL_PWD='+PASSWORD,database,'mysql','-h127.0.0.1','-uroot','-r','-N','-B','admission','-e']
        deadline=time.monotonic()+120
        while subprocess.run(mysql+['SELECT VERSION()'],env=env,capture_output=True,timeout=10).returncode:
            assert inspect(database)['State']['Running'] and time.monotonic()<deadline;time.sleep(.3)
        schema=command('original-server-schema',['git','-C',reg.ORACLE,'show',reg.PIN+':script/server/db/mysql.sql']).stdout
        command('apply-server-schema',['docker','exec','-i','-e','MYSQL_PWD='+PASSWORD,database,'mysql','-uroot','admission'],schema)
        security.configure_global(lambda label,text:command(label,mysql+[text]).stdout,database)
        template=(ROOT/'docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml').read_text()
        template=re.sub(r'service-port: \d+','service-port: 8091',template);template=re.sub(r'path: .*?/logs','path: /runtime/logs',template);template=re.sub(r'jdbc:mysql://127\.0\.0\.1:\d+/admission','jdbc:mysql://127.0.0.1:3306/admission',template)
        template=template.replace('      user: root','      user: tcc_tc').replace('      password: '+PASSWORD,'      password: '+security.passwords['tcc_tc']).replace('useSSL=false','useSSL=true&sslMode=VERIFY_IDENTITY&trustCertificateKeyStoreType=PKCS12&trustCertificateKeyStoreUrl=file:/runtime/mysql-tls/trust.p12&trustCertificateKeyStorePassword='+PASSWORD)
        (work/'runtime/application.yml').write_text(template,encoding='utf-8');(out/'application.yml').write_text(security.redact(template),encoding='utf-8')
        tc='tcc-load-tc-'+token[-8:]
        save(out/'tc-started.json',create(tc,JRE,['--network','container:'+database,'--mount',f'type=bind,source={work/"runtime"},target=/runtime','--mount',f'type=bind,source={jar},target=/seata-server.jar,readonly','--mount',f'type=bind,source={driver},target=/mysql-driver.jar,readonly','--entrypoint','java'],['-XX:ActiveProcessorCount=2','-Xmx384m','-Djava.io.tmpdir=/runtime/tmp','-Duser.home=/runtime','-Dspring.config.location=file:/runtime/application.yml','-Dloader.path=/mysql-driver.jar','-cp','/seata-server.jar','org.springframework.boot.loader.launch.PropertiesLauncher','-h','127.0.0.1']))
        deadline=time.monotonic()+90
        while b'service listen port: 8091' not in command('tc-ready-'+str(command_count),['docker','logs',tc]).stdout:
            assert inspect(tc)['State']['Running'] and time.monotonic()<deadline;time.sleep(.5)
        case=work/'case';evidence=out/'case';session=mtls.session(case,evidence,version,database);session.start()
        units=[]
        for index,test in enumerate(['invalid_duration_and_rate_are_rejected','transaction_cap_must_fit_complete_four_worker_rounds','one_hour_plan_and_explicit_short_smoke_are_representable']):
            folder=case/('unit-'+str(index));folder.mkdir();name='tcc-load-unit-'+str(index)+'-'+token[-8:]
            started_unit=actor(name,'actor-'+version,folder,{},'parameters::tests::'+test,False)
            units.append(dict(test='parameters::tests::'+test,name=name,started=started_unit,stopped=stop(name)))
        save(evidence/'gnu-parameter-tests.json',units)
        app='tcc-load-'+token[-8:]
        extra=dict(SEATA_TCC_TC_MTLS='1',SEATA_TCC_TC_TLS_MATERIAL='/seata-tc-tls',SEATA_TCC_LOAD_OUT='/seata-owned-runtime',SEATA_TCC_LOAD_SECONDS=str(seconds),SEATA_TCC_LOAD_MAXIMUM=str(maximum),SEATA_TCC_HOST_APPLICATION_ID=app,SEATA_MYSQL_PORT='3306',SEATA_MYSQL_DATABASE='admission',SEATA_MYSQL_PASSWORD=PASSWORD,SEATA_TCC_WRITER_PASSWORD=security.passwords['tcc_tls_writer'],SEATA_TM_ENDPOINT=session.endpoint,SEATA_RM_ENDPOINT=session.endpoint)
        producer='tcc-load-producer-'+token[-8:];save(evidence/'producer-started.json',actor(producer,'actor-'+version,case/'producer',extra,'original_tc_sustained_tcc_producer'))
        wait_file(case/'producer/schema-ready.json',producer);security.configure_case(version,'load',evidence);(case/'producer/grants-ready').write_bytes(b'configured\n')
        client=json.loads((ROOT/'crates/seata_client/tests/data/client_config.json').read_bytes());client.update(roles='rm',transport='mutual_tls',startup_timeout_ms=10000);client['identity']=dict(version='1.1.0',application_id=app,transaction_service_group='rm-group');client['network']['endpoint']=session.endpoint
        host_config=dict(schema_version=1,transaction_mode='tcc',database=dict(host='127.0.0.1',port=3306,user='tcc_rm_one',password_env='SEATA_MYSQL_PASSWORD',database='admission',maximum_connections=16,acquire_timeout_ms=5000,operation_timeout_ms=10000,no_auto_value_on_zero=False,tls=security.host_settings()),journal=dict(path='/seata-owned-runtime/host.log',max_branches=40000,max_file_bytes=134217728,max_record_bytes=65536,max_leases=64),metrics=dict(address='127.0.0.1:0',token_env='SEATA_TCC_HOST_TOKEN'),tc_tls=mtls.settings())
        for name,value in [('client.json',client),('host.json',host_config)]:save(case/'host'/name,value);save(evidence/name,value)
        host='tcc-load-host-'+token[-8:];save(evidence/'host-started.json',actor(host,'actor-'+version,case/'host',dict(SEATA_TCC_LOAD_OUT='/seata-owned-runtime',SEATA_TCC_TC_MTLS='1',SEATA_MYSQL_PASSWORD=security.passwords['tcc_rm_one'],SEATA_TCC_HOST_TOKEN=TOKEN),'serve_sustained_tcc_host'))
        wait_file(case/'host/host-started.json',host);probe=json.loads((case/'host/host-started.json').read_bytes())['probe'];(case/'producer/start').write_bytes(b'start\n')
        started=time.monotonic();last=-1;sampled=-1;last_live=0
        while not (case/'producer/completed.json').exists():
            request=case/'producer'/('probe-request-'+str(last+1)+'.json')
            if request.exists():
                value=ready_json(request,lambda:inspect(producer)['State']['Running'],5)
                if value['round']>last:
                    assert value['round']==last+1 and len(value['globals'])==4
                    xids=[r['xid'].encode().hex() for r in value['globals']];assert len(set(xids))==4
                    condition=','.join("CONVERT(X'"+x+"' USING utf8mb4)" for x in xids)
                    sql=f"SELECT HEX(xid),status FROM global_table WHERE xid IN ({condition}) ORDER BY xid; SELECT HEX(xid),branch_id,branch_type,HEX(resource_id),HEX(application_data) FROM branch_table WHERE xid IN ({condition}) ORDER BY xid,branch_id; SELECT HEX(xid),branch_id,status FROM seata_rs_tcc_fence_v1 WHERE xid IN ({condition}) ORDER BY xid,branch_id; SELECT id,v FROM tcc_managed WHERE id IN ("+','.join(str(int(b['id'])) for r in value['globals'] for b in r['branches'])+") ORDER BY id"
                    result=command('round-'+str(value['round']),mysql+[sql]);lines=result.stdout.decode().splitlines();assert len(lines)==28 and all(line.split('\t')[1]=='1' for line in lines[:4]) and all(line.split('\t')[2]=='1' for line in lines[12:20]) and all(line.endswith('\t7') for line in lines[20:])
                    with (evidence/'rounds.jsonl').open('ab') as f:f.write(json.dumps(dict(request=value,sql=sql,stdout=result.stdout.decode(),observed_seconds=time.monotonic()-started)).encode()+b'\n')
                    (case/'producer'/('ack-'+str(value['round']))).write_bytes(b'four globals and eight committed Try rows independently observed\n');last=value['round']
            tick=int(time.monotonic()-started)
            if tick//10>sampled:
                number=int(probe.rsplit(':',1)[1]);statuses={}
                for endpoint in ['metrics','readyz']:
                    script=f"exec 3<>/dev/tcp/127.0.0.1/{number}; printf 'GET /{endpoint} HTTP/1.1\\r\\nHost: localhost\\r\\nAuthorization: Bearer {TOKEN}\\r\\nConnection: close\\r\\n\\r\\n' >&3; cat <&3"
                    label='sample-'+str(tick//10)+'-'+endpoint
                    raw=command(label,['docker','exec',host,'bash','-c',script]).stdout;assert raw.startswith(b'HTTP/1.1 200 ')
                    statuses[endpoint]=dict(label=label,status=200,sha256=hashlib.sha256(raw).hexdigest())
                sample=dict(elapsed_seconds=time.monotonic()-started,host_journal_bytes=(case/'host/host.log').stat().st_size,rounds_observed=last+1,probes=statuses)
                growth=command('growth-'+str(tick//10),mysql+["SELECT (SELECT COUNT(*) FROM seata_rs_tcc_fence_v1),(SELECT COUNT(*) FROM seata_rs_tcc_context_v1),(SELECT COUNT(*) FROM tcc_managed); SELECT TABLE_NAME,DATA_LENGTH,INDEX_LENGTH FROM information_schema.TABLES WHERE TABLE_SCHEMA='admission' AND TABLE_NAME IN ('seata_rs_tcc_fence_v1','seata_rs_tcc_context_v1','tcc_managed') ORDER BY TABLE_NAME"])
                sample['database_growth']=dict(label='growth-'+str(tick//10),sha256=hashlib.sha256(growth.stdout).hexdigest())
                if tick//10%3==0:
                    stats=command('stats-'+str(tick//10),['docker','stats','--no-stream','--format','{{json .}}',producer,host,database,tc,session.name]);sample['stats']= [json.loads(line) for line in stats.stdout.splitlines()]
                with (evidence/'samples.jsonl').open('ab') as f:f.write(json.dumps(sample).encode()+b'\n')
                sampled=tick//10
            if time.monotonic()-last_live>5:
                state=inspect(producer);assert state['State']['Running'] or (case/'producer/completed.json').exists();last_live=time.monotonic()
            assert time.monotonic()-started<seconds+240
            time.sleep(.05)
        save(evidence/'producer-stopped.json',stop(producer));shutil.copyfile(case/'producer/transactions.jsonl',case/'host/replay-ledger.jsonl');(case/'host/stop').write_bytes(b'stop\n');save(evidence/'host-stopped.json',stop(host))
        security.sessions('load',evidence,False)
        for name,sql in [('business','SELECT id,v FROM tcc_managed ORDER BY id'),('fence','SELECT HEX(xid),branch_id,HEX(resource_id),status,HEX(application_data) FROM seata_rs_tcc_fence_v1 ORDER BY xid,branch_id'),('context','SELECT HEX(xid),branch_id,revision,HEX(resource_id),HEX(registration_data),HEX(application_data),HEX(checksum) FROM seata_rs_tcc_context_v1 ORDER BY xid,branch_id,revision'),('tc','SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table)')]:command('final-'+name,mysql+[sql])
        command('final-database-identity',mysql+['SELECT @@server_uuid,DATABASE(),@@transaction_isolation,@@innodb_flush_log_at_trx_commit'])
        (session.events_dir/'stop').write_bytes(b'normal workload shutdown\n');save(evidence/'tc-tls-ended.json',stop(session.name));shutil.copyfile(session.events_dir/'native-events.jsonl',evidence/'native-events.jsonl');session=None
        for role in ['producer','host']:
            target=evidence/role;target.mkdir()
            for p in (case/role).iterdir():
                if p.suffix in ['.json','.jsonl','.log']:shutil.copyfile(p,target/p.name)
        for row in rows:assert sha(ROOT/row['path'])==row['sha256'],'Runtime source changed: '+row['path']
        completed=json.loads((case/'producer/completed.json').read_bytes());save(out/'result.json',dict(status='TCC_SUSTAINED_RUNTIME_COMPLETE',version=version,requested_seconds=seconds,completed=completed,wall_seconds=time.monotonic()-started,whole_plan_complete=False,full_host_gate=False,full_security_gate=False))
    finally:
        cleanup=[]
        for name,image in reversed(containers):
            state=inspect(name);assert state['Image']==image and state['Config']['Labels']['seata.tcc.load.owner']==token
            command('cleanup-logs-'+name,['docker','logs',name],expected=None);command('cleanup-stop-'+name,['docker','stop','--time','5',name]);command('cleanup-remove-'+name,['docker','rm',name]);r=command('cleanup-missing-'+name,['docker','inspect',name],expected=None);assert r.returncode!=0;cleanup.append(dict(name=name,image=image,removed=True))
        save(out/'cleanup.json',cleanup);save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']);print(out,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--rust',required=True,choices=['199','185']);parser.add_argument('--seconds',type=int,default=3600);parser.add_argument('--maximum',type=int,default=20000);args=parser.parse_args();main(args.rust,args.seconds,args.maximum)
