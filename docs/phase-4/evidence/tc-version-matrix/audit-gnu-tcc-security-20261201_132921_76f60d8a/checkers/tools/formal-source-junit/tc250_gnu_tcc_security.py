"""Original TC 2.5 GNU TCC: split X509 principals, TLS and real takeover."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
import uuid
from tc250_owned_service import ROOT,save,port
from tc250_gnu_tcc_security_service import GnuTccSecurityService
from tc250_gnu_recovery_service import GnuActor
from tc250_gnu_service import UBUNTU
from tc250_runtime import PASSWORD
from tc250_host_recovery import wait,TOKEN
from tc250_gnu_tcc_observer import wait_json
from tc250_tcc_recovery import application_id
from rm_host_recovery_proxy import RecoveryWireProxy


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8];out=ROOT/'docs/phase-4/evidence/tc-version-matrix'/('gnu-tcc-security-'+token);work=Path('D:/codex-builds')/('tc250-gnu-tcc-security-'+token)
    service=GnuTccSecurityService(out,work,token);relay=gate=None;handles=[];cases=[]
    print('TC250_GNU_TCC_SECURITY '+str(out),flush=True)
    names=['tc250_gnu_tcc_security.py','tc250_gnu_tcc_security_service.py','test_tc250_gnu_tcc_security_redaction.py','linux_tcc_security.py','linux_rm_host_mysql_tls.py','tcc_security_grants.py','tc250_gnu_tcc_recovery.py','tc250_gnu_tcc_service.py','tc250_gnu_recovery_service.py','tc250_gnu_service.py','tc250_gnu_artifact.py','tc250_owned_service.py','tc250_runtime.py','tc250_host_recovery.py','tc250_gnu_at_observer.py','tc250_tcc_recovery.py','verify_tcc_host.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py']
    service.snapshot(['tools/formal-source-junit/'+name for name in names+['tc250_gnu_tcc_observer.py','test_tc250_gnu_tcc_observer.py']]+['tools/java-go-at-shared-lock/proxy.py','docs/phase-4/tc-250-gnu-tcc-security-contract.md','docs/phase-4/mysql-rm-host-tcc-security-contract.md','deploy/mysql/tcc_writer_grants.sql.in','deploy/mysql/tcc_rm_grants.sql.in','deploy/mysql/at_metadata_grants.sql.in','docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml'])
    try:
        for name,path in [('cc.cmd',Path('D:/Temp/seata-linux-cc.cmd')),('cc.py',Path('D:/Temp/seata-linux-cc.py')),('ar.cmd',ROOT.parent/'.seata-node-linux/zig-ar.cmd')]:shutil.copyfile(path,out/name)
        for version in ['1.99','1.85']:service.build_tcc(version)
        service.security.prepare();service.start();refusal_versions=set()
        for version in ['1.99','1.85']:
            for policy in ['delayed','immediate']:
                for direction in ['commit','rollback']:
                    for mode in ['normal','recover']:
                        label=version+'-'+policy+'-'+direction+'-'+mode;folder=out/label;folder.mkdir();case=work/label;case.mkdir();(case/'xa').mkdir()
                        listener=port();relay=RecoveryWireProxy(folder,listener,service.tc_port);relay.start();endpoint=f'{service.host_ip}:{listener}'
                        sql=lambda name,text:service.sql(label+'-'+name,text)
                        sql('enable-log',"SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON")
                        env=dict(SEATA_TCC_HOST_OUT='/seata-owned-runtime',SEATA_XA_OUT='/seata-owned-runtime/xa',SEATA_TCC_HOST_DIRECTION=direction,SEATA_TCC_HOST_APPLICATION_ID=application_id(token,version,policy,direction),SEATA_MYSQL_PORT='3306',SEATA_MYSQL_DATABASE='admission',SEATA_MYSQL_PASSWORD=PASSWORD,SEATA_RM_ENDPOINT=endpoint,SEATA_TM_ENDPOINT=endpoint,SEATA_TCC_HOST_TOKEN=TOKEN,SEATA_TCC_HOST_CONTEXT_REPORT=policy)
                        env.update(SEATA_TCC_HOST_APPLICATION_ID=application_id(token,version,policy,direction)+'-'+mode[0],SEATA_TCC_WRITER_USER='tcc_tls_writer',SEATA_TCC_WRITER_PASSWORD=service.security.passwords['tcc_tls_writer'])
                        def actor(role,test,extra=None):
                            extra=env|(extra or {});name='tc250-gnu-tcc-security-'+role+'-'+label.replace('.','-')+'-'+token.replace('_','-')
                            process,state,execution=service.launch_tcc(name,version,case,extra,test);save(folder/(role+'-started.json'),state);save(folder/(role+'-command.json'),execution);return process
                        producer=actor('producer','original_tc_two_action_producer');wait_json(case/'schema-ready.json',producer,60);service.security.configure_case(version,label,folder)
                        if version not in refusal_versions:service.refusals(version);refusal_versions.add(version)
                        (case/'grants-ready').write_bytes(b'configured');tried=wait_json(case/'tried.json',producer,60);assert tried['producer_rm_closed'] and tried['try_committed'] and len(tried['branches'])==2
                        client=json.loads((ROOT/'crates/seata_client/tests/data/client_config.json').read_bytes());client.update(roles='rm',startup_timeout_ms=10000);client['identity']=dict(version='1.1.0',application_id=env['SEATA_TCC_HOST_APPLICATION_ID'],transaction_service_group='rm-group');client['network']['endpoint']=endpoint;save(case/'client.json',client)
                        save(case/'host.json',dict(schema_version=1,transaction_mode='tcc',database=dict(host='127.0.0.1',port=3306,user='tcc_rm_one',password_env='SEATA_MYSQL_PASSWORD',database='admission',maximum_connections=4,acquire_timeout_ms=2000,operation_timeout_ms=15000,no_auto_value_on_zero=False,tls=service.security.host_settings()),journal=dict(path='/seata-owned-runtime/host.log',max_branches=16,max_file_bytes=1048576,max_record_bytes=65536,max_leases=16),metrics=dict(address='127.0.0.1:0',token_env='SEATA_TCC_HOST_TOKEN')))
                        def start_host(role):
                            save(folder/(role+'-host-config.json'),json.loads((case/'host.json').read_bytes()))
                            process=actor(role,'serve_normal_tcc_host',dict(SEATA_TCC_HOST_ROLE=role));event=wait_json(case/(role+'-started.json'),process,30)
                            assert event['pid']==1 and service.fetch(label+'-'+role+'-ready',event['probe'],'/readyz')==b'ready\n';return process,event
                        host,first=start_host('host')
                        if mode=='recover':
                            argv=['docker','exec','-i','-e','MYSQL_PWD='+PASSWORD,service.database,'mysql','-uroot','-N','-B','--unbuffered','admission'];stdout=(folder/'business-gate.stdout').open('wb');stderr=(folder/'business-gate.stderr').open('wb');handles.extend([stdout,stderr])
                            gate=subprocess.Popen(argv,cwd=work,env=service.env,stdin=subprocess.PIPE,stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW);save(folder/'business-gate-command.json',dict(argv=argv,pid=gate.pid))
                            gate.stdin.write(b"BEGIN; SELECT id FROM tcc_managed WHERE id IN (1,2) FOR UPDATE; SELECT 'BUSINESS_GATE_READY';\n");gate.stdin.flush();wait(lambda:b'BUSINESS_GATE_READY' in (folder/'business-gate.stdout').read_bytes(),gate,'actual business gate',15)
                            (case/'end').write_text('Original End exactly once\n',encoding='utf-8');pending=rb'seata_rm_journal_branches\{phase="'+direction.encode()+rb'",state="pending"\} [12](?:\n|$)'
                            wait(lambda:re.search(pending,service.fetch(label+'-pending-probe',first['probe'])),host,'durable Pending',20);(folder/'pending.metrics').write_bytes(service.fetch(label+'-pending-metrics',first['probe']))
                            query="SELECT DISTINCT t.PROCESSLIST_ID FROM performance_schema.data_lock_waits w JOIN performance_schema.threads t ON t.THREAD_ID=w.REQUESTING_THREAD_ID JOIN performance_schema.data_locks l ON l.ENGINE_LOCK_ID=w.REQUESTING_ENGINE_LOCK_ID AND l.ENGINE=w.ENGINE WHERE l.OBJECT_SCHEMA='admission' AND l.OBJECT_NAME='tcc_managed' AND t.PROCESSLIST_ID IS NOT NULL"
                            waiting=wait(lambda:([int(line) for line in raw.splitlines()] if (raw:=sql('business-wait',query)).strip() else None),host,'actual DML wait',10);assert 1<=len(waiting)<=2 and len(set(waiting))==len(waiting) and all(n>0 for n in waiting)
                            before=host.state();assert before['State']['Running'] and before['State']['Pid']>0;save(folder/'host-before-kill.json',before)
                            service.command(label+'-sigkill',['docker','kill','--signal','SIGKILL',host.name]);assert service.command(label+'-first-wait',['docker','wait',host.name]).stdout.strip()==b'137';killed=host.state();assert not killed['State']['Running'] and not killed['State']['OOMKilled'];save(folder/'host-killed.json',dict(state=killed,proxy_sequence=len(relay.events)))
                            save(folder/'abandoned-sessions.json',dict(connection_ids=waiting,business_wait_observed=True));(folder/'pending-journal.bin').write_bytes((case/'host.log').read_bytes())
                            assert sql('killed-business','SELECT id,v FROM tcc_managed ORDER BY id').strip()==b'1\t7\n2\t7';assert sql('killed-fence','SELECT status FROM seata_rs_tcc_fence_v1 ORDER BY resource_id').strip()==b'1\n1'
                            service.reopen_tcc(case,folder,version,'Pending',direction)
                            settings=json.loads((case/'host.json').read_bytes());settings['database']['user']='tcc_rm_two';save(case/'host.json',settings)
                            host,second=start_host('host-recovered');second_state=host.state();save(folder/'host-recovered-running.json',second_state);assert second_state['Id']!=before['Id'] and second_state['State']['Pid']!=before['State']['Pid']
                            gate.stdin.write(b'ROLLBACK;\nquit\n');gate.stdin.flush();gate.stdin.close();gate_exit=gate.wait(timeout=15);assert gate_exit==0;save(folder/'business-gate-ended.json',dict(pid=gate.pid,exit_code=gate_exit));gate=None
                        else:
                            second=first;second_state=host.state();save(folder/'host-running.json',second_state);(case/'end').write_text('Original End exactly once\n',encoding='utf-8')
                        completed=wait_json(case/'completed.json',producer,95);assert service.command(label+'-producer-wait',['docker','wait',producer.name],timeout=25).stdout.strip()==b'0';save(folder/'producer-ended.json',producer.state());logs=service.command(label+'-producer-logs',['docker','logs',producer.name]);(folder/'producer.stdout').write_bytes(service.security.redact_bytes(logs.stdout));(folder/'producer.stderr').write_bytes(service.security.redact_bytes(logs.stderr));assert b'test result: ok. 1 passed;' in logs.stdout
                        if mode=='recover':
                            retired='SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID IN ('+','.join(map(str,waiting))+')';wait(lambda:sql('abandoned-session-count',retired).strip()==b'0',host,'old SQL sessions retired',15)
                        for suffix,text in [('fence','SELECT HEX(xid),branch_id,HEX(resource_id),status,HEX(application_data),schema_version FROM seata_rs_tcc_fence_v1 ORDER BY resource_id'),('business','SELECT id,v FROM tcc_managed ORDER BY id'),('tc','SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table)'),('context','SELECT HEX(xid),branch_id,revision,HEX(resource_id),HEX(registration_data),HEX(application_data),HEX(server_uuid),schema_version,HEX(checksum) FROM seata_rs_tcc_context_v1 ORDER BY branch_id,revision')]:sql('final-'+suffix,text)
                        complete=('seata_rm_journal_branches{phase="'+direction+'",state="completed"} 2\n').encode();wait(lambda:complete in service.fetch(label+'-completed-probe',second['probe']),host,'Completed',30);(folder/'completed.metrics').write_bytes(service.fetch(label+'-completed-metrics',second['probe']))
                        active_role='host-recovered' if mode=='recover' else 'host';same=host.state();assert same['Id']==second_state['Id'] and same['State']['Pid']==second_state['State']['Pid'] and same['State']['StartedAt']==second_state['State']['StartedAt'] and same['RestartCount']==0;save(folder/(active_role+'-completed.json'),same)
                        (case/(active_role+'-stop')).write_text('Clean shutdown of original second host\n',encoding='utf-8');assert service.command(label+'-second-wait',['docker','wait',host.name],timeout=30).stdout.strip()==b'0';save(folder/(active_role+'-ended.json'),host.state());logs=service.command(label+'-host-recovered-logs',['docker','logs',host.name]);(folder/(active_role+'.stdout')).write_bytes(service.security.redact_bytes(logs.stdout));(folder/(active_role+'.stderr')).write_bytes(service.security.redact_bytes(logs.stderr));assert b'test result: ok. 1 passed;' in logs.stdout
                        assert json.loads((case/(active_role+'-stopped.json')).read_bytes())==dict(pid=1,shutdown_completed=True)
                        number=int(second['probe'].rsplit(':',1)[1]);service.command(label+'-listener-closed',['docker','exec',service.tc,'bash','-c',f"if (echo >/dev/tcp/127.0.0.1/{number}) 2>/dev/null; then exit 1; fi; echo closed"])
                        service.reopen_tcc(case,folder,version,'Completed',direction);service.security.sessions(label,folder,mode=='recover');sql('logging-stop','SET GLOBAL general_log=OFF');sql('actual-queries','SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log ORDER BY event_time,thread_id')
                        shutil.copytree(case,folder/'runtime');relay.close();relay=None
                        cases.append(dict(version=version,policy=policy,direction=direction,mode=mode,folder=label,tried=tried,completed=completed,host_one=first,host_two=second));save(out/'cases.json',cases);print('TC250_GNU_TCC_SECURITY_CASE_PASS '+label,flush=True)
        service.finish();save(out/'result.json',dict(status='TC250_GNU_TCC_SECURITY_EXECUTED',versions=['1.99','1.85'],policies=['delayed','immediate'],directions=['commit','rollback'],modes=['normal','recover'],globals=16,branches=32,database_security=True,tc_network_mtls=False,platform='x86_64-unknown-linux-gnu',original_tc='2.5.0',xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False))
    except BaseException as error:
        save(out/'failure.json',dict(type=type(error).__name__,message=service.security.redact(str(error)),completed_cases=cases,whole_plan_complete=False));raise
    finally:
        if gate is not None:
            if gate.poll() is None:
                try:gate.stdin.write(b'ROLLBACK;\nquit\n');gate.stdin.flush();gate.stdin.close();gate.wait(timeout=10)
                except (BrokenPipeError,OSError,subprocess.TimeoutExpired):gate.kill();gate.wait(timeout=10)
        if relay is not None:relay.close()
        for handle in handles:handle.close()
        service.cleanup();print('TC250_GNU_TCC_SECURITY_EVIDENCE '+str(out),flush=True)


if __name__=='__main__':main()
