"""Original 2.5 TC, normal TCC actions, actual SQL lock wait and process death."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
import uuid
from tc250_owned_service import ROOT,Tc250OwnedService,save,sha,port
from tc250_runtime import PASSWORD
from tc250_host_recovery import wait,fetch,TOKEN
from tc250_tcc_replay import reopen
from rm_host_process_proxy import ProcessWireProxy


def application_id(token,version,policy,direction):
    return 'tc250-'+token[-8:]+'-'+version.replace('.','')+'-'+policy[0]+'-'+direction[0]


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-4/evidence/tc-version-matrix'/('tcc-recovery-'+token);work=Path('D:/codex-builds')/('tc250-tcc-recovery-'+token)
    service=Tc250OwnedService(out,work,token);producer=host=gate=relay=None;handles=[];cases=[]
    print('TC250_TCC_RECOVERY '+str(out),flush=True)
    names=['tc250_tcc_recovery.py','tc250_tcc_replay.py','tc250_owned_service.py','tc250_host_recovery.py','tc250_runtime.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py','rm_host_process_proxy.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py','verify_tcc_host.py']
    service.snapshot(['tools/formal-source-junit/'+name for name in names]+['tools/formal-rm-java/validate.py','tools/java-go-at-shared-lock/proxy.py','docs/phase-4/tc-250-tcc-recovery-contract.md','docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml'])
    def spawn(argv,folder,name,extra=None,stdin=None):
        stdout=(folder/(name+'.stdout')).open('wb');stderr=(folder/(name+'.stderr')).open('wb');handles.extend([stdout,stderr])
        process=subprocess.Popen(list(map(str,argv)),cwd=work,env=service.env|(extra or {}),stdin=stdin,stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW)
        save(folder/(name+'-command.json'),dict(argv=list(map(str,argv)),pid=process.pid,sha256=sha(Path(argv[0])) if Path(argv[0]).is_file() else None,environment=extra or {}));return process
    try:
        binaries={}
        for version in ['1.99','1.85']:
            service.command('rustc-'+version,['rustc','+'+version+'.0','-Vv'])
            binaries[version]=service.build(version,'seata-mysql-rm-host','live_tcc_host','tcc')
            service.build(version,'seata-mysql-rm-host','live_tcc_journal_replay','tcc')
            service.command('replay-units-'+version,[service.artifacts[version+'-live_tcc_journal_replay']['path'],'--nocapture'])
        service.start()
        for version in ['1.99','1.85']:
            for policy in ['delayed','immediate']:
                for direction in ['commit','rollback']:
                    label=version+'-'+policy+'-'+direction;case=work/label;case.mkdir();evidence=out/label;evidence.mkdir();listener=port()
                    relay=ProcessWireProxy(evidence,listener,service.tc_port);relay.start();endpoint=f'127.0.0.1:{listener}'
                    extra=dict(SEATA_TCC_HOST_OUT=str(case),SEATA_TCC_HOST_DIRECTION=direction,SEATA_TCC_HOST_APPLICATION_ID=application_id(token,version,policy,direction),SEATA_MYSQL_PORT=str(service.db_port),SEATA_MYSQL_DATABASE='admission',SEATA_MYSQL_PASSWORD=PASSWORD,SEATA_RM_ENDPOINT=endpoint,SEATA_TM_ENDPOINT=endpoint,SEATA_TCC_HOST_TOKEN=TOKEN,SEATA_TCC_HOST_CONTEXT_REPORT=policy)
                    sql=lambda name,text:service.sql(label+'-'+name,text)
                    sql('enable-log',"SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON")
                    producer=spawn([binaries[version]['path'],'original_tc_two_action_producer','--ignored','--exact','--nocapture'],evidence,'producer',extra)
                    tried=wait(lambda:json.loads((case/'tried.json').read_bytes()),producer,label+' original Try',60)
                    assert tried['producer_rm_closed'] and tried['try_committed'] and len(tried['branches'])==2
                    client=json.loads((ROOT/'crates/seata_client/tests/data/client_config.json').read_bytes());client.update(roles='rm',startup_timeout_ms=10000);client['identity']=dict(version='1.1.0',application_id=extra['SEATA_TCC_HOST_APPLICATION_ID'],transaction_service_group='rm-group');client['network']['endpoint']=endpoint;save(case/'client.json',client)
                    save(case/'host.json',dict(schema_version=1,transaction_mode='tcc',database=dict(host='127.0.0.1',port=service.db_port,user='root',password_env='SEATA_MYSQL_PASSWORD',database='admission',maximum_connections=4,acquire_timeout_ms=2000,operation_timeout_ms=15000,no_auto_value_on_zero=False,tls=dict(mode='insecure_loopback')),journal=dict(path=str(case/'host.log'),max_branches=16,max_file_bytes=1048576,max_record_bytes=65536,max_leases=16),metrics=dict(address='127.0.0.1:0',token_env='SEATA_TCC_HOST_TOKEN')))
                    def start_host(role):
                        process=spawn([binaries[version]['path'],'serve_normal_tcc_host','--ignored','--exact','--nocapture'],evidence,role,extra|dict(SEATA_TCC_HOST_ROLE=role))
                        event=wait(lambda:json.loads((case/(role+'-started.json')).read_bytes()),process,role+' started',30)
                        assert event['pid']==process.pid and fetch(event['probe'],'/readyz')==b'ready\n';return process,event
                    host,first=start_host('host')
                    gate=spawn(['docker','exec','-i','-e','MYSQL_PWD='+PASSWORD,service.database,'mysql','-uroot','-N','-B','--unbuffered','admission'],evidence,'business-gate',stdin=subprocess.PIPE)
                    gate.stdin.write(b"BEGIN; SELECT id FROM tcc_managed WHERE id IN (1,2) FOR UPDATE; SELECT 'BUSINESS_GATE_READY';\n");gate.stdin.flush()
                    wait(lambda:b'BUSINESS_GATE_READY' in (evidence/'business-gate.stdout').read_bytes(),gate,'actual business row gate',15)
                    (case/'end').write_text('Original End exactly once\n')
                    pending=rb'seata_rm_journal_branches\{phase="'+direction.encode()+rb'",state="pending"\} [12](?:\n|$)'
                    wait(lambda:re.search(pending,fetch(first['probe'])),host,label+' durable Pending',15);(evidence/'pending.metrics').write_bytes(fetch(first['probe']))
                    query="SELECT DISTINCT t.PROCESSLIST_ID FROM performance_schema.data_lock_waits w JOIN performance_schema.threads t ON t.THREAD_ID=w.REQUESTING_THREAD_ID JOIN performance_schema.data_locks l ON l.ENGINE_LOCK_ID=w.REQUESTING_ENGINE_LOCK_ID AND l.ENGINE=w.ENGINE WHERE l.OBJECT_SCHEMA='admission' AND l.OBJECT_NAME='tcc_managed' AND t.PROCESSLIST_ID IS NOT NULL"
                    waiting=wait(lambda:([int(line) for line in raw.splitlines()] if (raw:=sql('business-wait',query)).strip() else None),host,label+' actual DML wait',10)
                    assert 1<=len(waiting)<=2 and len(set(waiting))==len(waiting) and all(n>0 for n in waiting)
                    save(evidence/'abandoned-sessions.json',dict(connection_ids=waiting,business_wait_observed=True))
                    assert host.poll() is None;pid=host.pid;host.kill();exit_code=host.wait(timeout=10);host=None
                    save(evidence/'host-killed.json',dict(pid=pid,exit_code=exit_code,was_alive=True,pending_observed=True,proxy_sequence=len(relay.events)))
                    (evidence/'pending-journal.bin').write_bytes((case/'host.log').read_bytes())
                    assert sql('killed-business','SELECT id,v FROM tcc_managed ORDER BY id').strip()==b'1\t7\n2\t7'
                    assert sql('killed-fence','SELECT status FROM seata_rs_tcc_fence_v1 ORDER BY resource_id').strip()==b'1\n1'
                    reopen(service,case,evidence,version,'Pending',direction)
                    host,second=start_host('host-recovered');assert second['pid']!=first['pid']
                    gate.stdin.write(b'ROLLBACK;\nquit\n');gate.stdin.flush();gate.stdin.close();assert gate.wait(timeout=15)==0;gate=None
                    completed=wait(lambda:json.loads((case/'completed.json').read_bytes()),producer,label+' original completion',95)
                    assert producer.wait(timeout=20)==0;producer=None;assert b'test result: ok. 1 passed;' in (evidence/'producer.stdout').read_bytes()
                    assert sql('abandoned-session-count','SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID IN ('+','.join(map(str,waiting))+')').strip()==b'0'
                    for suffix,text in [('fence','SELECT HEX(xid),branch_id,HEX(resource_id),status,HEX(application_data),schema_version FROM seata_rs_tcc_fence_v1 ORDER BY resource_id'),('business','SELECT id,v FROM tcc_managed ORDER BY id'),('tc','SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table)'),('context','SELECT HEX(xid),branch_id,revision,HEX(resource_id),HEX(registration_data),HEX(application_data),HEX(server_uuid),schema_version,HEX(checksum) FROM seata_rs_tcc_context_v1 ORDER BY branch_id,revision')]:sql('final-'+suffix,text)
                    (evidence/'completed.metrics').write_bytes(fetch(second['probe']));assert host.poll() is None and host.pid==second['pid']
                    (case/'host-recovered-stop').write_text('Clean shutdown of original second host\n');assert host.wait(timeout=25)==0;host=None
                    assert b'test result: ok. 1 passed;' in (evidence/'host-recovered.stdout').read_bytes()
                    stopped=json.loads((case/'host-recovered-stopped.json').read_bytes());assert stopped==dict(pid=second['pid'],shutdown_completed=True)
                    reopen(service,case,evidence,version,'Completed',direction)
                    sql('logging-stop','SET GLOBAL general_log=OFF');sql('actual-queries','SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log ORDER BY event_time,thread_id')
                    shutil.copytree(case,evidence/'runtime');relay.close();relay=None
                    cases.append(dict(version=version,policy=policy,direction=direction,folder=label,tried=tried,completed=completed,host_one=first,host_two=second));save(out/'cases.json',cases)
                    print('TC250_TCC_RECOVERY_CASE_PASS '+label,flush=True)
        service.finish();save(out/'result.json',dict(status='TC250_TCC_HOST_RECOVERY_EXECUTED',versions=['1.99','1.85'],policies=['delayed','immediate'],directions=['commit','rollback'],globals=8,branches=16,platform='Windows',original_tc='2.5.0',xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False))
    except BaseException as error:
        save(out/'failure.json',dict(type=type(error).__name__,message=str(error),completed_cases=cases,whole_plan_complete=False));raise
    finally:
        for process in [host,producer,gate]:
            if process is not None:
                if process.poll() is None:process.kill()
                process.wait(timeout=20)
        if relay is not None:relay.close()
        for handle in handles:handle.close()
        service.cleanup();print('TC250_TCC_RECOVERY_EVIDENCE '+str(out),flush=True)


if __name__=='__main__':main()
