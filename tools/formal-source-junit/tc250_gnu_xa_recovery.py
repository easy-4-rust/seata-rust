"""Original TC 2.5 GNU XA: real Prepared, three normal hosts and actual death."""
import json
from pathlib import Path
import shutil
import subprocess
import time
import uuid
from tc250_owned_service import ROOT,save,port
from tc250_gnu_xa_service import GnuXaService
from tc250_gnu_recovery_service import GnuActor
from tc250_gnu_service import UBUNTU
from tc250_runtime import PASSWORD
from tc250_host_recovery import wait,TOKEN
from tc250_gnu_tcc_observer import wait_json
from tc250_xa_identity import verify_prepared
from verify_tcc_host import journal
from rm_host_recovery_proxy import RecoveryWireProxy


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8];out=ROOT/'docs/phase-4/evidence/tc-version-matrix'/('gnu-xa-recovery-'+token);work=Path('D:/codex-builds')/('tc250-gnu-xa-recovery-'+token)
    service=GnuXaService(out,work,token);relay=gate=None;handles=[];cases=[]
    print('TC250_GNU_XA_RECOVERY '+str(out),flush=True)
    names=['tc250_gnu_xa_recovery.py','tc250_gnu_xa_service.py','tc250_gnu_recovery_service.py','tc250_gnu_service.py','tc250_gnu_artifact.py','tc250_owned_service.py','tc250_runtime.py','tc250_host_recovery.py','tc250_gnu_tcc_observer.py','tc250_xa_identity.py','verify_tcc_host.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py']
    service.snapshot(['tools/formal-source-junit/'+name for name in names]+['tools/java-go-at-shared-lock/proxy.py','docs/phase-4/tc-250-gnu-xa-recovery-contract.md','docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml'])
    try:
        for name,path in [('cc.cmd',Path('D:/Temp/seata-linux-cc.cmd')),('cc.py',Path('D:/Temp/seata-linux-cc.py')),('ar.cmd',ROOT.parent/'.seata-node-linux/zig-ar.cmd')]:shutil.copyfile(path,out/name)
        for version in ['1.99','1.85']:service.build_xa(version)
        service.start()
        for version in ['1.99','1.85']:
            for direction in ['commit','rollback']:
                label=version+'-'+direction;folder=out/label;folder.mkdir();case=work/label
                for name in ['xa','journal','config']:(case/name).mkdir(parents=True)
                listener=port();relay=RecoveryWireProxy(folder,listener,service.tc_port);relay.start();endpoint=f'{service.host_ip}:{listener}';sql=lambda name,text:service.sql(label+'-'+name,text)
                sql('enable-log',"SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON")
                common=['--network','container:'+service.database,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532','--pids-limit','128','--memory','512m','--mount',f'type=bind,source={work/"artifacts"},target=/artifacts,readonly']
                env=dict(SEATA_XA_OUT='/seata-owned-runtime/xa',SEATA_XA_HOST_CASE='recover',SEATA_XA_NATIVE_IDLE='1',SEATA_MYSQL_PORT='3306',SEATA_MYSQL_DATABASE='admission',SEATA_MYSQL_PASSWORD=PASSWORD,SEATA_RM_ENDPOINT=endpoint,SEATA_TM_ENDPOINT=endpoint)
                producer_binary=service.artifacts[version+'-live_xa_host_producer'];test='original_java_tc_'+('commits' if direction=='commit' else 'rolls_back')+'_managed_xa_original_branch';producer_name='tc250-gnu-xa-producer-'+label.replace('.','-')+'-'+token.replace('_','-');argv=['/artifacts/'+Path(producer_binary['path']).name,test,'--ignored','--exact','--nocapture'];options=[*common,'--mount',f'type=bind,source={case/"xa"},target=/seata-owned-runtime/xa']
                for key,value in sorted(env.items()):options+=['-e',key+'='+value]
                save(folder/'producer-started.json',service.create(producer_name,UBUNTU,options,argv));save(folder/'producer-command.json',dict(argv=argv,sha256=producer_binary['sha256'],environment=env));producer=GnuActor(service,producer_name)
                checkpoint=wait_json(case/'xa/proof/platform-prepared.json',producer,60);assert checkpoint['producer_rm_shutdown'] is True and checkpoint['rust_process_id']==1;xid=checkpoint['xid'];branch=int(checkpoint['branch_id']);where="xid=X'"+xid.encode().hex()+"' AND branch_id="+str(branch)
                control='SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_branch_v1 WHERE '+where
                auxiliary=' UNION ALL '.join("SELECT '"+tag+"',HEX(xid),branch_id,phase,completed,HEX(resource_id),HEX(server_uuid),schema_version,application_data IS NULL FROM "+table for tag,table in [('014','seata_rs_xa_branch_v1'),('015','seata_rs_xa_commit_witness_v1'),('016','seata_rs_xa_prepare_evidence_v1'),('017','seata_rs_xa_guard_enrollment_v1'),('018','seata_rs_xa_session_guard_v1')])+' ORDER BY 1,3'
                verify_prepared(sql('prepared','XA RECOVER CONVERT XID'),xid,branch);assert not sql('held-business','SELECT id,v FROM xa_managed ORDER BY id').strip();sql('held-control',control);sql('held-auxiliary',auxiliary);sql('held-branch','SELECT xid,branch_id,branch_type,status,resource_id FROM branch_table');assert sql('held-locks','SELECT COUNT(*) FROM lock_table').strip()==b'0'
                client=json.loads((ROOT/'crates/seata_client/tests/data/client_config.json').read_bytes());client.update(roles='rm',startup_timeout_ms=10000);client['identity'].update(application_id='phase0-auth',transaction_service_group='default_tx_group');client['network']['endpoint']=endpoint;client['network']['idle']=dict(writer_idle_ms=3000,reader_idle_ms=60000);client['callbacks']['timeout_ms']=5000;save(case/'config/client.json',client)
                settings=dict(schema_version=1,transaction_mode='xa',database=dict(host='127.0.0.1',port=3306,user='root',password_env='SEATA_HOST_PASSWORD',database='admission',maximum_connections=4,acquire_timeout_ms=2000,operation_timeout_ms=15000,no_auto_value_on_zero=False,tls=dict(mode='insecure_loopback')),journal=dict(path='/journal/branches.log',max_branches=32,max_file_bytes=1048576,max_record_bytes=65536,max_leases=32),metrics=dict(address='127.0.0.1:0',token_env='SEATA_HOST_TOKEN'));save(case/'config/host.json',settings)
                def start_host(role):
                    binary=service.artifacts[version+'-seata-mysql-rm-host'];name='tc250-gnu-xa-'+role+'-'+label.replace('.','-')+'-'+token.replace('_','-');args=['/artifacts/'+Path(binary['path']).name,'--client-config','/config/client.json','--host-config','/config/host.json'];options=[*common,'--mount',f'type=bind,source={case/"config"},target=/config,readonly','--mount',f'type=bind,source={case/"journal"},target=/journal','-e','SEATA_HOST_PASSWORD='+PASSWORD,'-e','SEATA_HOST_TOKEN='+TOKEN]
                    save(folder/(role+'-started.json'),service.create(name,UBUNTU,options,args));save(folder/(role+'-command.json'),dict(argv=args,sha256=binary['sha256']));actor=GnuActor(service,name)
                    def event():
                        raw=service.command(label+'-'+role+'-startup',['docker','logs',name]).stdout.splitlines();return json.loads(raw[0]) if raw else None
                    started=wait(event,actor,role+' started',30);assert started['pid']==1 and started['event']=='started' and service.fetch(label+'-'+role+'-ready',started['address'],'/readyz')==b'ready\n';save(folder/(role+'-event.json'),started);return actor,started
                def clean_stop(actor,role):
                    service.command(label+'-'+role+'-sigterm',['docker','kill','--signal','SIGTERM',actor.name]);assert service.command(label+'-'+role+'-wait',['docker','wait',actor.name],timeout=30).stdout.strip()==b'0';save(folder/(role+'-ended.json'),actor.state());logs=service.command(label+'-'+role+'-logs',['docker','logs',actor.name]);(folder/(role+'.stdout')).write_bytes(logs.stdout);(folder/(role+'.stderr')).write_bytes(logs.stderr);assert json.loads(logs.stdout.splitlines()[-1])==dict(schema_version=1,event='stopped',clean=True)
                def metric(event,state):return ('seata_rm_journal_branches{phase="'+direction+'",state="'+state+'"} 1\n').encode() in service.fetch(label+'-'+state+'-probe',event['address'])
                host,first=start_host('host-one');argv=['docker','exec','-i','-e','MYSQL_PWD='+PASSWORD,service.database,'mysql','-uroot','-N','-B','--unbuffered','admission'];stdout=(folder/'control-gate.stdout').open('wb');stderr=(folder/'control-gate.stderr').open('wb');handles.extend([stdout,stderr]);gate=subprocess.Popen(argv,cwd=work,env=service.env,stdin=subprocess.PIPE,stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW);save(folder/'control-gate-command.json',dict(argv=argv,pid=gate.pid))
                gate.stdin.write(("BEGIN; SELECT 'ORIGINAL_XA_GATE_HELD' FROM seata_rs_xa_branch_v1 WHERE "+where+" FOR UPDATE;\n").encode());gate.stdin.flush();wait(lambda:b'ORIGINAL_XA_GATE_HELD' in (folder/'control-gate.stdout').read_bytes(),gate,'original XA row gate',15)
                (case/'xa/proof/platform-prepared.resume').write_bytes(b'resume-original-branch\n');wait(lambda:metric(first,'pending'),host,'durable Pending',20)
                query="SELECT DISTINCT t.PROCESSLIST_ID FROM performance_schema.data_lock_waits w JOIN performance_schema.threads t ON t.THREAD_ID=w.REQUESTING_THREAD_ID JOIN performance_schema.data_locks l ON l.ENGINE_LOCK_ID=w.REQUESTING_ENGINE_LOCK_ID AND l.ENGINE=w.ENGINE WHERE l.OBJECT_SCHEMA='admission' AND l.OBJECT_NAME='seata_rs_xa_branch_v1' AND t.PROCESSLIST_ID IS NOT NULL"
                waiting=wait(lambda:([int(line) for line in raw.splitlines()] if (raw:=sql('control-wait',query)).strip() else None),host,'actual original control wait',10);assert len(waiting)==1 and waiting[0]>0;(folder/'pending.metrics').write_bytes(service.fetch(label+'-pending-metrics',first['address']))
                before=host.state();assert before['State']['Running'] and before['State']['Pid']>0;save(folder/'host-one-before-kill.json',before);service.command(label+'-sigkill',['docker','kill','--signal','SIGKILL',host.name]);assert service.command(label+'-first-wait',['docker','wait',host.name]).stdout.strip()==b'137';killed=host.state();assert not killed['State']['Running'] and not killed['State']['OOMKilled'];save(folder/'host-killed.json',dict(state=killed,proxy_sequence=len(relay.events)))
                pending=(case/'journal/branches.log').read_bytes();assert len(journal(pending))==1 and journal(pending)[0]['state']==1;(folder/'pending-journal.bin').write_bytes(pending);save(folder/'abandoned-sessions.json',dict(connection_ids=waiting,control_wait_observed=True));verify_prepared(sql('killed-prepared','XA RECOVER CONVERT XID'),xid,branch);assert not sql('killed-business','SELECT id,v FROM xa_managed ORDER BY id').strip();sql('killed-control',control)
                host,second=start_host('host-two');wait(lambda:metric(second,'pending'),host,'formal Pending reopen',10);(folder/'reopened-pending.metrics').write_bytes(service.fetch(label+'-reopened-pending-metrics',second['address']));second_state=host.state();save(folder/'host-two-running.json',second_state)
                gate.stdin.write(b'ROLLBACK;\nquit\n');gate.stdin.flush();gate.stdin.close();gate_exit=gate.wait(timeout=15);assert gate_exit==0;save(folder/'control-gate-ended.json',dict(pid=gate.pid,exit_code=gate_exit));gate=None
                retired='SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID IN ('+','.join(map(str,waiting))+')';wait(lambda:sql('abandoned-session-count',retired).strip()==b'0',host,'old SQL sessions retired',15);wait(lambda:producer.poll() is not None,host,'original producer completion',75);assert service.command(label+'-producer-wait',['docker','wait',producer.name]).stdout.strip()==b'0';save(folder/'producer-ended.json',producer.state());logs=service.command(label+'-producer-logs',['docker','logs',producer.name]);(folder/'producer.stdout').write_bytes(logs.stdout);(folder/'producer.stderr').write_bytes(logs.stderr);assert b'test result: ok. 1 passed;' in logs.stdout
                wait(lambda:metric(second,'completed'),host,'Completed',20);(folder/'completed.metrics').write_bytes(service.fetch(label+'-completed-metrics',second['address']));same=host.state();assert same['Id']==second_state['Id'] and same['State']['Pid']==second_state['State']['Pid'] and same['State']['StartedAt']==second_state['State']['StartedAt'] and same['RestartCount']==0;save(folder/'host-two-completed.json',same)
                assert not sql('final-prepared','XA RECOVER CONVERT XID').strip();assert sql('final-business','SELECT id,v FROM xa_managed ORDER BY id').strip()==(b'1\t42' if direction=='commit' else b'')
                for name,text in [('control',control),('witness','SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_commit_witness_v1'),('evidence','SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_prepare_evidence_v1'),('guard','SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_session_guard_v1'),('enrollment','SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_guard_enrollment_v1'),('tc','SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table)')]:sql('final-'+name,text)
                sql('final-auxiliary',auxiliary);clean_stop(host,'host-two');final=(case/'journal/branches.log').read_bytes();assert final.startswith(pending) and [r['state'] for r in journal(final)]==[1,3]
                host,third=start_host('host-three');assert metric(third,'completed');(folder/'reopened-completed.metrics').write_bytes(service.fetch(label+'-reopened-completed-metrics',third['address']));clean_stop(host,'host-three');assert (case/'journal/branches.log').read_bytes()==final
                sql('logging-stop','SET GLOBAL general_log=OFF');sql('actual-queries','SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log ORDER BY event_time,thread_id');shutil.copytree(case/'xa',folder/'runtime');shutil.copytree(case/'config',folder/'runtime/config');shutil.copyfile(case/'journal/branches.log',folder/'runtime/branches.log');relay.close();relay=None
                cases.append(dict(version=version,direction=direction,folder=label,checkpoint=checkpoint,host_one=first,host_two=second,host_three=third));save(out/'cases.json',cases);print('TC250_GNU_XA_RECOVERY_CASE_PASS '+label,flush=True)
        service.finish();save(out/'result.json',dict(status='TC250_GNU_XA_HOST_RECOVERY_EXECUTED',versions=['1.99','1.85'],directions=['commit','rollback'],globals=4,branches=4,platform='x86_64-unknown-linux-gnu',original_tc='2.5.0',full_matrix_complete=False,whole_plan_complete=False))
    except BaseException as error:
        save(out/'failure.json',dict(type=type(error).__name__,message=str(error),completed_cases=cases,whole_plan_complete=False));raise
    finally:
        if gate is not None:
            if gate.poll() is None:
                try:gate.stdin.write(b'ROLLBACK;\nquit\n');gate.stdin.flush();gate.stdin.close();gate.wait(timeout=10)
                except (BrokenPipeError,OSError,subprocess.TimeoutExpired):gate.kill();gate.wait(timeout=10)
        if relay is not None:relay.close()
        for handle in handles:handle.close()
        service.cleanup();print('TC250_GNU_XA_RECOVERY_EVIDENCE '+str(out),flush=True)


if __name__=='__main__':main()
