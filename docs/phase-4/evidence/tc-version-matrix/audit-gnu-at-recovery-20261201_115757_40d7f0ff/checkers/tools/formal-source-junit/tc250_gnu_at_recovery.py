"""GNU normal host SIGKILL, real checksum refusal, restore and same-branch completion."""
import json
from pathlib import Path
import shutil
import time
import uuid
from tc250_owned_service import ROOT,save,sha,port
from tc250_gnu_recovery_service import GnuRecoveryService,GnuActor
from tc250_gnu_service import UBUNTU
from tc250_runtime import PASSWORD
from tc250_host_recovery import wait,TOKEN,TEST
from tc250_gnu_at_observer import wait_json
from rm_host_recovery_proxy import RecoveryWireProxy


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8];out=ROOT/'docs/phase-4/evidence/tc-version-matrix'/('gnu-at-recovery-'+token);work=Path('D:/codex-builds')/('tc250-gnu-at-recovery-'+token)
    service=GnuRecoveryService(out,work,token);relay=None;cases=[]
    print('TC250_GNU_AT_RECOVERY '+str(out),flush=True)
    names=['tc250_gnu_at_recovery.py','tc250_gnu_recovery_service.py','tc250_gnu_service.py','tc250_gnu_artifact.py','tc250_owned_service.py','tc250_runtime.py','tc250_host_recovery.py','tc250_gnu_at_observer.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py']
    service.snapshot(['tools/formal-source-junit/'+name for name in names]+['tools/java-go-at-shared-lock/proxy.py','docs/phase-4/tc-250-gnu-at-recovery-contract.md','docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml'])
    try:
        for name,path in [('cc.cmd',Path('D:/Temp/seata-linux-cc.cmd')),('cc.py',Path('D:/Temp/seata-linux-cc.py')),('ar.cmd',ROOT.parent/'.seata-node-linux/zig-ar.cmd')]:shutil.copyfile(path,out/name)
        for version in ['1.99','1.85']:service.build_roles(version)
        service.start()
        for version in ['1.99','1.85']:
            for direction in ['commit','rollback']:
                label=version+'-'+direction;folder=out/label;folder.mkdir();case=work/label
                for name in ['observations','journal','config']:(case/name).mkdir(parents=True)
                observed=case/'observations';listener=port();relay=RecoveryWireProxy(folder,listener,service.tc_port);relay.start();endpoint=f'{service.host_ip}:{listener}'
                sql=lambda name,text:service.sql(label+'-'+name,text)
                sql('enable-log',"SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON")
                common=['--network','container:'+service.database,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532','--pids-limit','128','--memory','512m','--mount',f'type=bind,source={work/"artifacts"},target=/artifacts,readonly','--mount',f'type=bind,source={case/"journal"},target=/journal']
                env=dict(SEATA_HOST_RECOVERY_OUT='/runtime',SEATA_HOST_RECOVERY_JOURNAL='/journal/branches.log',SEATA_HOST_RECOVERY_DIRECTION=direction,SEATA_MYSQL_PORT='3306',SEATA_MYSQL_DATABASE='admission',SEATA_MYSQL_PASSWORD=PASSWORD,SEATA_RM_ENDPOINT=endpoint)
                options=[*common,'--mount',f'type=bind,source={observed},target=/runtime']
                for key,value in sorted(env.items()):options+=['-e',key+'='+value]
                producer_name='tc250-gnu-at-producer-'+label.replace('.','-')+'-'+token.replace('_','-');producer_binary=service.artifacts[version+'-live_rm_host_recovery'];argv=['/artifacts/'+Path(producer_binary['path']).name,TEST,'--ignored','--exact','--nocapture']
                save(folder/'producer-started.json',service.create(producer_name,UBUNTU,options,argv));save(folder/'producer-command.json',dict(argv=argv,sha256=producer_binary['sha256'],environment=env));producer=GnuActor(service,producer_name)
                phase=wait_json(observed/'phase-held.json',producer);assert phase['lock']=='rm_host_records:1' and phase['initial_rm_closed'] and phase['barrier_locked']
                original=(observed/'original.undo.json').read_bytes();where="xid=X'"+phase['xid'].encode().hex()+"' AND branch_id="+str(phase['branch_id'])
                undo_query="SELECT HEX(rollback_info) FROM undo_log WHERE xid=CONVERT(X'"+phase['xid'].encode().hex()+"' USING utf8mb4) AND branch_id="+str(phase['branch_id'])+" AND log_status=0"
                control='SELECT phase,terminal,commit_terminal,first_phase_committed,HEX(undo_sha256) FROM seata_rs_at_branch_v1 WHERE '+where
                assert bytes.fromhex(sql('original-undo',undo_query).decode().strip())==original
                held=sql('held-control',control).decode().strip().split('\t');assert held[:4]==['0','0','0','1'] and held[4].lower()==sha(observed/'original.undo.json')==phase['checksum']
                assert sql('phase-business','SELECT v FROM rm_host_records WHERE id=1').strip()==b'11';sql('held-tc','SELECT xid,branch_id,resource_id,status FROM branch_table WHERE '+where+'; SELECT xid,branch_id,table_name,pk FROM lock_table WHERE '+where)
                client=json.loads((ROOT/'crates/seata_client/tests/data/client_config.json').read_bytes());client.update(roles='rm',startup_timeout_ms=10000);client['identity'].update(application_id='rm-host-rust',transaction_service_group='cross_lock');client['network']['endpoint']=endpoint;save(case/'config/client.json',client)
                settings=dict(schema_version=1,database=dict(host='127.0.0.1',port=3306,user='root',password_env='SEATA_HOST_PASSWORD',database='admission',jdbc_profile=1,maximum_connections=4,acquire_timeout_ms=3000,operation_timeout_ms=20000,no_auto_value_on_zero=False,tls=dict(mode='insecure_loopback')),journal=dict(path='/journal/branches.log',max_branches=128,max_file_bytes=8388608,max_record_bytes=65536,max_leases=16),metrics=dict(address='127.0.0.1:0',token_env='SEATA_HOST_TOKEN'));save(case/'config/host.json',settings)
                def start_host(role):
                    name='tc250-gnu-at-'+role+'-'+label.replace('.','-')+'-'+token.replace('_','-');binary=service.artifacts[version+'-seata-mysql-rm-host'];args=['/artifacts/'+Path(binary['path']).name,'--client-config','/config/client.json','--host-config','/config/host.json']
                    options=[*common,'--mount',f'type=bind,source={case/"config"},target=/config,readonly','-e','SEATA_HOST_PASSWORD='+PASSWORD,'-e','SEATA_HOST_TOKEN='+TOKEN]
                    state=service.create(name,UBUNTU,options,args);save(folder/(role+'-started.json'),state);save(folder/(role+'-command.json'),dict(argv=args,sha256=binary['sha256']));actor=GnuActor(service,name)
                    def started():
                        raw=service.command(label+'-'+role+'-startup',['docker','logs',name]).stdout.splitlines();return json.loads(raw[0]) if raw else None
                    event=wait(started,actor,role+' started',30);assert event['pid']==1 and event['event']=='started';save(folder/(role+'-event.json'),event)
                    assert service.fetch(label+'-'+role+'-ready',event['address'],'/readyz')==b'ready\n';return actor,event
                host,first=start_host('host-one');(observed/'end.request').write_text('Original End once\n',encoding='utf-8')
                pending=('seata_rm_journal_branches{phase="'+direction+'",state="pending"} 1\n').encode();wait(lambda:pending in service.fetch(label+'-pending-probe',first['address']),host,'actual Pending',30)
                (folder/'pending.metrics').write_bytes(service.fetch(label+'-pending-metrics',first['address']))
                wait_query="SELECT DISTINCT t.PROCESSLIST_ID FROM performance_schema.data_lock_waits w JOIN performance_schema.threads t ON t.THREAD_ID=w.REQUESTING_THREAD_ID JOIN performance_schema.data_locks l ON l.ENGINE_LOCK_ID=w.REQUESTING_ENGINE_LOCK_ID AND l.ENGINE=w.ENGINE WHERE l.OBJECT_SCHEMA='admission' AND l.OBJECT_NAME='seata_rs_at_branch_v1' AND t.PROCESSLIST_ID IS NOT NULL"
                waiting=wait(lambda:([int(line) for line in raw.splitlines()] if (raw:=sql('control-wait',wait_query)).strip() else None),host,'actual original SQL wait',10);assert len(waiting)==1
                before=host.state();assert before['State']['Running'] and before['State']['Pid']>0;save(folder/'host-one-before-kill.json',before)
                service.command(label+'-sigkill',['docker','kill','--signal','SIGKILL',host.name]);assert service.command(label+'-first-wait',['docker','wait',host.name]).stdout.strip()==b'137';killed=host.state();assert not killed['State']['Running'] and not killed['State']['OOMKilled'];save(folder/'host-one-killed.json',dict(state=killed,proxy_sequence=len(relay.events)));save(folder/'abandoned-sessions.json',dict(connection_ids=waiting,control_wait_observed=True))
                (observed/'host-one-stopped').write_text('Observed actual SIGKILL137\n',encoding='utf-8');wait_json(observed/'tampered.json',producer,30)
                host,second=start_host('host-two');second_state=host.state();save(folder/'host-two-running.json',second_state)
                failure='seata_mysql_control_total{operation="'+direction+'",outcome="before_commit_error"}'
                def rejected():return any(line.startswith(failure+' ') and int(line.rsplit(' ',1)[1])>0 for line in service.fetch(label+'-refusal-probe',second['address']).decode().splitlines())
                wait(rejected,host,'actual checksum refusal',70);(folder/'rejected.metrics').write_bytes(service.fetch(label+'-rejected-metrics',second['address']))
                assert bytes.fromhex(sql('corrupt-undo',undo_query).decode().strip())==original+b' ';rejected_control=sql('rejected-control',control).decode().strip().split('\t');assert rejected_control[1:4]==['0','0','1'] and rejected_control[4].lower()==phase['checksum'];assert sql('rejected-business','SELECT v FROM rm_host_records WHERE id=1').strip()==b'11'
                retired='SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID IN ('+','.join(map(str,waiting))+')';wait(lambda:sql('abandoned-session-count',retired).strip()==b'0',host,'old SQL session retired',15)
                (observed/'restore.request').write_text('Restore original exact bytes\n',encoding='utf-8');restored=wait_json(observed/'restored.json',producer,30);assert restored['sha256']==phase['checksum'];wait_json(observed/'finished.json',producer,90)
                expected=['1','0','1','1'] if direction=='commit' else ['2','1','0','1'];final=wait(lambda:(fields if (fields:=sql('terminal-control',control).decode().strip().split('\t'))[:4]==expected else None),host,'actual terminal',30)
                value=sql('final-business','SELECT v FROM rm_host_records WHERE id=1').decode().strip();assert value==('11' if direction=='commit' else '10');sql('final-control',control);sql('final-fences','SELECT xid,branch_id,log_status FROM undo_log WHERE '+where)
                complete=('seata_rm_journal_branches{phase="'+direction+'",state="completed"} 1\n').encode();wait(lambda:complete in service.fetch(label+'-completed-probe',second['address']),host,'Completed',30);(folder/'completed.metrics').write_bytes(service.fetch(label+'-completed-metrics',second['address']))
                same=host.state();assert same['Id']==second_state['Id'] and same['State']['Pid']==second_state['State']['Pid'] and same['State']['StartedAt']==second_state['State']['StartedAt'] and same['RestartCount']==0;save(folder/'host-two-completed.json',same)
                service.command(label+'-sigterm',['docker','kill','--signal','SIGTERM',host.name]);assert service.command(label+'-second-wait',['docker','wait',host.name]).stdout.strip()==b'0';save(folder/'host-two-stopped.json',host.state());logs=service.command(label+'-host-two-logs',['docker','logs',host.name]);assert json.loads(logs.stdout.splitlines()[-1])==dict(schema_version=1,event='stopped',clean=True)
                number=int(second['address'].rsplit(':',1)[1]);service.command(label+'-listener-closed',['docker','exec',service.tc,'bash','-c',f"if (echo >/dev/tcp/127.0.0.1/{number}) 2>/dev/null; then exit 1; fi; echo closed"])
                (observed/'host-two-stopped').write_text('Observed clean SIGTERM0\n',encoding='utf-8');assert service.command(label+'-producer-wait',['docker','wait',producer.name],timeout=40).stdout.strip()==b'0';save(folder/'producer-ended.json',producer.state());logs=service.command(label+'-producer-logs',['docker','logs',producer.name]);(folder/'producer.stdout').write_bytes(logs.stdout);(folder/'producer.stderr').write_bytes(logs.stderr);assert b'test result: ok. 1 passed;' in logs.stdout
                assert sql('final-counts','SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table),(SELECT COUNT(*) FROM undo_log WHERE log_status=0)').strip()==b'0\t0\t0\t0';sql('logging-stop','SET GLOBAL general_log=OFF');sql('actual-queries','SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log ORDER BY event_time,thread_id')
                shutil.copytree(observed,folder/'runtime');shutil.copytree(case/'config',folder/'runtime/config');shutil.copyfile(case/'journal/branches.log',folder/'runtime/branches.log');relay.close();relay=None
                cases.append(dict(version=version,direction=direction,folder=label,phase=phase,host_one=first,host_two=second,rejected_control=rejected_control,final_control=final,final_value=int(value)));save(out/'cases.json',cases);print('TC250_GNU_AT_RECOVERY_CASE_PASS '+label,flush=True)
        service.finish();save(out/'result.json',dict(status='TC250_GNU_AT_HOST_RECOVERY_EXECUTED',versions=['1.99','1.85'],directions=['commit','rollback'],globals=4,branches=4,platform='x86_64-unknown-linux-gnu',original_tc='2.5.0',tcc_xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False))
    except BaseException as error:
        save(out/'failure.json',dict(type=type(error).__name__,message=str(error),completed_cases=cases,whole_plan_complete=False));raise
    finally:
        if relay is not None:relay.close()
        service.cleanup();print('TC250_GNU_AT_RECOVERY_EVIDENCE '+str(out),flush=True)


if __name__=='__main__':main()
