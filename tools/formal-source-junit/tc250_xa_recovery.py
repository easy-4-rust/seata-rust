"""Original TC 2.5, detached native XA, actual normal host death and replay."""
import json
from pathlib import Path
import shutil
import subprocess
import time
import uuid
from tc250_owned_service import ROOT,Tc250OwnedService,save,sha,port
from tc250_runtime import PASSWORD
from tc250_host_recovery import wait,fetch,TOKEN
from tc250_xa_identity import verify_prepared
from verify_tcc_host import journal
from rm_host_process_proxy import ProcessWireProxy


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-4/evidence/tc-version-matrix'/('xa-recovery-'+token);work=Path('D:/codex-builds')/('tc250-xa-recovery-'+token)
    service=Tc250OwnedService(out,work,token);producer=host=gate=relay=None;handles=[];cases=[]
    print('TC250_XA_RECOVERY '+str(out),flush=True)
    names=['tc250_xa_recovery.py','tc250_xa_identity.py','tc250_owned_service.py','tc250_host_recovery.py','tc250_runtime.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py','rm_host_process_proxy.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py','verify_tcc_host.py']
    service.snapshot(['tools/formal-source-junit/'+name for name in names]+['tools/formal-rm-java/validate.py','tools/java-go-at-shared-lock/proxy.py','docs/phase-4/tc-250-xa-recovery-contract.md','docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml'])
    def spawn(argv,folder,name,extra=None,stdin=None):
        stdout=(folder/(name+'.stdout')).open('wb');stderr=(folder/(name+'.stderr')).open('wb');handles.extend([stdout,stderr])
        process=subprocess.Popen(list(map(str,argv)),cwd=work,env=service.env|(extra or {}),stdin=stdin,stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW)
        save(folder/(name+'-command.json'),dict(argv=list(map(str,argv)),pid=process.pid,sha256=sha(Path(argv[0])) if Path(argv[0]).is_file() else None,environment=extra or {}));return process
    try:
        binaries={}
        for version in ['1.99','1.85']:
            service.command('rustc-'+version,['rustc','+'+version+'.0','-Vv'])
            binaries[version]=dict(host=service.build(version,'seata-mysql-rm-host','seata-mysql-rm-host','xa',True),producer=service.build(version,'seata-db-mysql','live_xa_host_producer','xa'))
        service.start()
        for version in ['1.99','1.85']:
            for direction in ['commit','rollback']:
                label=version+'-'+direction;case=work/label;case.mkdir();folder=out/label;folder.mkdir();listener=port()
                relay=ProcessWireProxy(folder,listener,service.tc_port);relay.start();endpoint=f'127.0.0.1:{listener}'
                extra=dict(SEATA_XA_OUT=str(case),SEATA_XA_HOST_CASE='recover',SEATA_XA_NATIVE_IDLE='1',SEATA_MYSQL_PORT=str(service.db_port),SEATA_MYSQL_DATABASE='admission',SEATA_MYSQL_PASSWORD=PASSWORD,SEATA_RM_ENDPOINT=endpoint,SEATA_TM_ENDPOINT=endpoint)
                sql=lambda name,text:service.sql(label+'-'+name,text)
                sql('enable-log',"SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON")
                test='original_java_tc_'+('commits' if direction=='commit' else 'rolls_back')+'_managed_xa_original_branch'
                producer=spawn([binaries[version]['producer']['path'],test,'--ignored','--exact','--nocapture'],folder,'producer',extra)
                checkpoint=wait(lambda:json.loads((case/'proof/platform-prepared.json').read_bytes()),producer,label+' actual Prepared',60)
                assert checkpoint['producer_rm_shutdown'] is True and checkpoint['rust_process_id']==producer.pid
                xid=checkpoint['xid'];branch=int(checkpoint['branch_id']);where="xid=X'"+xid.encode().hex()+"' AND branch_id="+str(branch)
                control='SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_branch_v1 WHERE '+where
                auxiliary=' UNION ALL '.join("SELECT '"+tag+"',HEX(xid),branch_id,phase,completed,HEX(resource_id),HEX(server_uuid),schema_version,application_data IS NULL FROM "+table for tag,table in [('014','seata_rs_xa_branch_v1'),('015','seata_rs_xa_commit_witness_v1'),('016','seata_rs_xa_prepare_evidence_v1'),('017','seata_rs_xa_guard_enrollment_v1'),('018','seata_rs_xa_session_guard_v1')])+ ' ORDER BY 1,3'
                verify_prepared(sql('prepared','XA RECOVER CONVERT XID'),xid,branch)
                assert not sql('held-business','SELECT id,v FROM xa_managed ORDER BY id').strip()
                sql('held-control',control);sql('held-auxiliary',auxiliary);sql('held-branch','SELECT xid,branch_id,branch_type,status,resource_id FROM branch_table');assert sql('held-locks','SELECT COUNT(*) FROM lock_table').strip()==b'0'
                client=json.loads((ROOT/'crates/seata_client/tests/data/client_config.json').read_bytes());client.update(roles='rm',startup_timeout_ms=10000);client['identity'].update(application_id='phase0-auth',transaction_service_group='default_tx_group');client['network']['endpoint']=endpoint
                client['network']['idle']=dict(writer_idle_ms=3000,reader_idle_ms=60000);client['callbacks']['timeout_ms']=5000;save(case/'client.json',client)
                settings=dict(schema_version=1,transaction_mode='xa',database=dict(host='127.0.0.1',port=service.db_port,user='root',password_env='SEATA_HOST_PASSWORD',database='admission',maximum_connections=4,acquire_timeout_ms=2000,operation_timeout_ms=15000,no_auto_value_on_zero=False,tls=dict(mode='insecure_loopback')),journal=dict(path=str(case/'branches.log'),max_branches=32,max_file_bytes=1048576,max_record_bytes=65536,max_leases=32),metrics=dict(address='127.0.0.1:0',token_env='SEATA_HOST_TOKEN'))
                save(case/'host.json',settings)
                def start_host(name):
                    process=spawn([binaries[version]['host']['path'],'--client-config',case/'client.json','--host-config',case/'host.json','--stdin-shutdown'],folder,name,dict(SEATA_HOST_PASSWORD=PASSWORD,SEATA_HOST_TOKEN=TOKEN),stdin=subprocess.PIPE)
                    event=wait(lambda:json.loads((folder/(name+'.stdout')).read_bytes().splitlines()[0]) if (folder/(name+'.stdout')).stat().st_size else None,process,name+' started',30)
                    assert event['pid']==process.pid and event['event']=='started' and fetch(event['address'],'/readyz')==b'ready\n';return process,event
                def clean_stop(process,name):
                    process.stdin.write(b'shutdown\n');process.stdin.flush();process.stdin.close();assert process.wait(timeout=25)==0
                    assert json.loads((folder/(name+'.stdout')).read_bytes().splitlines()[-1])==dict(schema_version=1,event='stopped',clean=True)
                def metric(event,state):return ('seata_rm_journal_branches{phase="'+direction+'",state="'+state+'"} 1\n').encode() in fetch(event['address'])
                host,first=start_host('host-one')
                gate=spawn(['docker','exec','-i','-e','MYSQL_PWD='+PASSWORD,service.database,'mysql','-uroot','-N','-B','--unbuffered','admission'],folder,'control-gate',stdin=subprocess.PIPE)
                gate.stdin.write(("BEGIN; SELECT 'ORIGINAL_XA_GATE_HELD' FROM seata_rs_xa_branch_v1 WHERE "+where+" FOR UPDATE;\n").encode());gate.stdin.flush()
                wait(lambda:b'ORIGINAL_XA_GATE_HELD' in (folder/'control-gate.stdout').read_bytes(),gate,'actual original XA row gate',15)
                (case/'proof/platform-prepared.resume').write_bytes(b'resume-original-branch\n')
                wait(lambda:metric(first,'pending'),host,label+' durable Pending',20)
                query="SELECT DISTINCT t.PROCESSLIST_ID FROM performance_schema.data_lock_waits w JOIN performance_schema.threads t ON t.THREAD_ID=w.REQUESTING_THREAD_ID JOIN performance_schema.data_locks l ON l.ENGINE_LOCK_ID=w.REQUESTING_ENGINE_LOCK_ID AND l.ENGINE=w.ENGINE WHERE l.OBJECT_SCHEMA='admission' AND l.OBJECT_NAME='seata_rs_xa_branch_v1' AND t.PROCESSLIST_ID IS NOT NULL"
                waiting=wait(lambda:([int(line) for line in raw.splitlines()] if (raw:=sql('control-wait',query)).strip() else None),host,label+' actual original control wait',10)
                assert len(waiting)==1 and waiting[0]>0
                (folder/'pending.metrics').write_bytes(fetch(first['address']))
                assert host.poll() is None;pid=host.pid;host.kill();exit_code=host.wait(timeout=10);host=None
                save(folder/'host-killed.json',dict(pid=pid,exit_code=exit_code,was_alive=True,pending_observed=True,proxy_sequence=len(relay.events)))
                # 正常 Windows 宿主独占日志；确认进程已终止后才读取原持久字节。
                pending=(case/'branches.log').read_bytes();assert len(journal(pending))==1 and journal(pending)[0]['state']==1
                (folder/'pending-journal.bin').write_bytes(pending)
                save(folder/'abandoned-sessions.json',dict(connection_ids=waiting,control_wait_observed=True))
                verify_prepared(sql('killed-prepared','XA RECOVER CONVERT XID'),xid,branch);assert not sql('killed-business','SELECT id,v FROM xa_managed ORDER BY id').strip();sql('killed-control',control)
                host,second=start_host('host-two');wait(lambda:metric(second,'pending'),host,label+' formal Pending reopen',10)
                (folder/'reopened-pending.metrics').write_bytes(fetch(second['address']))
                gate.stdin.write(b'ROLLBACK;\nquit\n');gate.stdin.flush();gate.stdin.close();assert gate.wait(timeout=15)==0;gate=None
                retired='SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID IN ('+','.join(map(str,waiting))+')'
                wait(lambda:sql('abandoned-session-count',retired).strip()==b'0',host,label+' old SQL sessions retired',15)
                wait(lambda:producer.poll() is not None,host,label+' original producer completion',75);assert producer.wait()==0
                assert b'test result: ok. 1 passed;' in (folder/'producer.stdout').read_bytes();producer=None
                wait(lambda:metric(second,'completed'),host,label+' Completed',15);(folder/'completed.metrics').write_bytes(fetch(second['address']))
                assert not sql('final-prepared','XA RECOVER CONVERT XID').strip();assert sql('final-business','SELECT id,v FROM xa_managed ORDER BY id').strip()==(b'1\t42' if direction=='commit' else b'')
                for name,text in [('control',control),('witness','SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_commit_witness_v1'),('evidence','SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_prepare_evidence_v1'),('guard','SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_session_guard_v1'),('enrollment','SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_guard_enrollment_v1'),('tc','SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table)')]:sql('final-'+name,text)
                sql('final-auxiliary',auxiliary)
                clean_stop(host,'host-two');host=None
                final=(case/'branches.log').read_bytes();assert final.startswith(pending) and [r['state'] for r in journal(final)]==[1,3]
                host,third=start_host('host-three');assert metric(third,'completed')
                (folder/'reopened-completed.metrics').write_bytes(fetch(third['address']));clean_stop(host,'host-three');host=None
                assert (case/'branches.log').read_bytes()==final
                sql('logging-stop','SET GLOBAL general_log=OFF');sql('actual-queries','SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log ORDER BY event_time,thread_id')
                shutil.copytree(case,folder/'runtime');relay.close();relay=None
                cases.append(dict(version=version,direction=direction,folder=label,checkpoint=checkpoint,host_one=first,host_two=second,host_three=third));save(out/'cases.json',cases)
                print('TC250_XA_RECOVERY_CASE_PASS '+label,flush=True)
        service.finish();save(out/'result.json',dict(status='TC250_XA_HOST_RECOVERY_EXECUTED',versions=['1.99','1.85'],directions=['commit','rollback'],globals=4,branches=4,platform='Windows',original_tc='2.5.0',full_matrix_complete=False,whole_plan_complete=False))
    except BaseException as error:
        save(out/'failure.json',dict(type=type(error).__name__,message=str(error),completed_cases=cases,whole_plan_complete=False));raise
    finally:
        for process in [host,producer,gate]:
            if process is not None:
                if process.poll() is None:process.kill()
                process.wait(timeout=20)
        if relay is not None:relay.close()
        for handle in handles:handle.close()
        service.cleanup();print('TC250_XA_RECOVERY_EVIDENCE '+str(out),flush=True)


if __name__=='__main__':main()
