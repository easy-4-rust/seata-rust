"""Original TC 2.5.0 retries a real rbatis branch across normal host process death."""
import http.client
import json
from pathlib import Path
import shutil
import socket
import subprocess
import time
import uuid
from tc250_owned_service import ROOT,Tc250OwnedService,save,sha,port
from tc250_runtime import PASSWORD
from rm_host_process_proxy import ProcessWireProxy

TOKEN='tc250-owned-recovery-token-1234567890'
TEST='original_tc_retries_same_branch_after_host_crash_and_undo_restore'


def wait(predicate,process,label,seconds=60):
    deadline=time.monotonic()+seconds
    while True:
        try:
            value=predicate()
            if value:return value
        except (FileNotFoundError,PermissionError,json.JSONDecodeError):pass
        assert process.poll() is None,'Actor stopped before '+label
        assert time.monotonic()<deadline,'Recovery observation deadline: '+label
        time.sleep(.025)


def fetch(address,path='/metrics'):
    connection=http.client.HTTPConnection(address,timeout=3)
    try:
        connection.request('GET',path,headers={'Authorization':'Bearer '+TOKEN});response=connection.getresponse();body=response.read()
        assert response.status==200,'Normal recovery host probe failed';return body
    finally:connection.close()


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-4/evidence/tc-version-matrix'/('host-recovery-'+token);work=Path('D:/codex-builds')/('tc250-host-recovery-'+token)
    service=Tc250OwnedService(out,work,token);producer=host=relay=None;handles=[];cases=[]
    print('TC250_HOST_RECOVERY '+str(out),flush=True)
    service.snapshot(['tools/formal-source-junit/'+name for name in ['tc250_host_recovery.py','tc250_owned_service.py','tc250_runtime.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py','rm_host_process_proxy.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py']]+['tools/java-go-at-shared-lock/proxy.py','docs/phase-4/tc-250-host-recovery-contract.md','docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml'])
    def spawn(argv,folder,name,extra=None,stdin=None):
        stdout=(folder/(name+'.stdout')).open('wb');stderr=(folder/(name+'.stderr')).open('wb');handles.extend([stdout,stderr])
        process=subprocess.Popen(list(map(str,argv)),cwd=work,env=service.env|(extra or {}),stdin=stdin,stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW)
        save(folder/(name+'-command.json'),dict(argv=list(map(str,argv)),pid=process.pid,sha256=sha(Path(argv[0])),environment=extra or {}));return process
    try:
        binaries={}
        for version in ['1.99','1.85']:
            service.command('rustc-'+version,['rustc','+'+version+'.0','-Vv'])
            binaries[version]=dict(host=service.build(version,'seata-mysql-rm-host','seata-mysql-rm-host',binary=True),producer=service.build(version,'seata-client','live_rm_host_recovery','experimental_changed_commit'))
        service.start()
        for version in ['1.99','1.85']:
            for direction in ['commit','rollback']:
                label=version+'-'+direction;case=work/label;case.mkdir();folder=out/label;folder.mkdir();listener=port()
                relay=ProcessWireProxy(folder,listener,service.tc_port);relay.start();endpoint=f'127.0.0.1:{listener}'
                extra=dict(SEATA_HOST_RECOVERY_OUT=str(case),SEATA_HOST_RECOVERY_DIRECTION=direction,SEATA_MYSQL_PORT=str(service.db_port),SEATA_MYSQL_DATABASE='admission',SEATA_MYSQL_PASSWORD=PASSWORD,SEATA_RM_ENDPOINT=endpoint)
                producer=spawn([binaries[version]['producer']['path'],TEST,'--ignored','--exact','--nocapture'],folder,'producer',extra)
                phase=wait(lambda:json.loads((case/'phase-held.json').read_bytes()),producer,label+' phase one')
                assert phase['lock']=='rm_host_records:1' and phase['initial_rm_closed'] and phase['barrier_locked']
                where="xid=X'"+phase['xid'].encode().hex()+"' AND branch_id="+str(phase['branch_id'])
                undo_query="SELECT HEX(rollback_info) FROM undo_log WHERE xid=CONVERT(X'"+phase['xid'].encode().hex()+"' USING utf8mb4) AND branch_id="+str(phase['branch_id'])+" AND log_status=0"
                control='SELECT phase,terminal,commit_terminal,first_phase_committed,HEX(undo_sha256) FROM seata_rs_at_branch_v1 WHERE '+where
                sql=lambda name,text:service.sql(label+'-'+name,text)
                original=(case/'original.undo.json').read_bytes();assert sql('original-undo',undo_query).decode().strip().lower()==original.hex()
                held=sql('held-control',control).decode().strip().split('\t');assert held[1:4]==['0','0','1'] and held[4].lower()==sha(case/'original.undo.json')==phase['checksum']
                assert sql('phase-business','SELECT v FROM rm_host_records WHERE id=1').strip()==b'11'
                sql('held-tc',"SELECT xid,branch_id,resource_id,status FROM branch_table WHERE "+where+"; SELECT xid,branch_id,table_name,pk FROM lock_table WHERE xid=X'"+phase['xid'].encode().hex()+"'")
                client=json.loads((ROOT/'crates/seata_client/tests/data/client_config.json').read_bytes());client.update(roles='rm',startup_timeout_ms=10000);client['identity'].update(application_id='rm-host-rust',transaction_service_group='cross_lock');client['network']['endpoint']=endpoint
                settings=dict(schema_version=1,database=dict(host='127.0.0.1',port=service.db_port,user='root',password_env='SEATA_HOST_PASSWORD',database='admission',jdbc_profile=1,maximum_connections=4,acquire_timeout_ms=3000,operation_timeout_ms=20000,no_auto_value_on_zero=False,tls=dict(mode='insecure_loopback')),journal=dict(path=str(case/'branches.log'),max_branches=128,max_file_bytes=8388608,max_record_bytes=65536,max_leases=16),metrics=dict(address='127.0.0.1:0',token_env='SEATA_HOST_TOKEN'))
                save(case/'client.json',client)
                def start_host(name):
                    save(case/(name+'-host.json'),settings)
                    args=[binaries[version]['host']['path'],'--client-config',case/'client.json','--host-config',case/(name+'-host.json'),'--stdin-shutdown']
                    process=spawn(args,folder,name,dict(SEATA_HOST_PASSWORD=PASSWORD,SEATA_HOST_TOKEN=TOKEN),stdin=subprocess.PIPE)
                    event=wait(lambda:json.loads((folder/(name+'.stdout')).read_bytes().splitlines()[0]) if (folder/(name+'.stdout')).stat().st_size else None,process,name+' started',30)
                    assert event['pid']==process.pid and event['event']=='started' and fetch(event['address'],'/readyz')==b'ready\n'
                    return process,event
                host,first=start_host('host-one');(case/'end.request').write_text('Original End exactly once\n')
                pending=('seata_rm_journal_branches{phase="'+direction+'",state="pending"} 1\n').encode()
                wait(lambda:pending in fetch(first['address']),host,label+' durable Pending',20);(folder/'pending.metrics').write_bytes(fetch(first['address']))
                assert host.poll() is None;first_pid=host.pid;host.kill();exit_code=host.wait(timeout=10)
                save(folder/'host-one-killed.json',dict(pid=first_pid,exit_code=exit_code,was_alive=True,pending_observed=True,proxy_sequence=len(relay.events)));host=None
                (case/'host-one-stopped').write_text('Owned first process is terminal\n')
                wait(lambda:json.loads((case/'tampered.json').read_bytes()),producer,label+' tampered Undo',30)
                host,second=start_host('host-two')
                failure='seata_mysql_control_total{operation="'+direction+'",outcome="before_commit_error"}'
                def rejected():return any(line.startswith(failure+' ') and int(line.rsplit(' ',1)[1])>0 for line in fetch(second['address']).decode().splitlines())
                wait(rejected,host,label+' checksum refusal',70);(folder/'rejected.metrics').write_bytes(fetch(second['address']))
                assert bytes.fromhex(sql('corrupt-undo',undo_query).decode().strip())==original+b' '
                rejected_control=sql('rejected-control',control).decode().strip().split('\t');assert rejected_control[1:4]==['0','0','1'] and rejected_control[4].lower()==phase['checksum']
                assert sql('rejected-business','SELECT v FROM rm_host_records WHERE id=1').strip()==b'11'
                (case/'restore.request').write_text('Restore exact original bytes\n');restored=wait(lambda:json.loads((case/'restored.json').read_bytes()),producer,label+' exact restoration',30)
                assert restored['sha256']==phase['checksum']
                wait(lambda:json.loads((case/'finished.json').read_bytes()),producer,label+' original TC completion',90)
                expected=['1','0','1','1'] if direction=='commit' else ['2','1','0','1']
                final=wait(lambda:(fields if (fields:=sql('terminal-control',control).decode().strip().split('\t'))[:4]==expected else None),producer,label+' durable terminal',30)
                value=sql('final-business','SELECT v FROM rm_host_records WHERE id=1').decode().strip();assert value==('11' if direction=='commit' else '10')
                sql('final-control',control);sql('final-fences',"SELECT xid,branch_id,log_status FROM undo_log WHERE "+where)
                completed=('seata_rm_journal_branches{phase="'+direction+'",state="completed"} 1\n').encode()
                wait(lambda:completed in fetch(second['address']),host,label+' Completed',30);(folder/'completed.metrics').write_bytes(fetch(second['address']))
                assert host.poll() is None and host.pid==second['pid']
                host.stdin.write(b'shutdown\n');host.stdin.flush();host.stdin.close();assert host.wait(timeout=25)==0;host=None
                stopped=json.loads((folder/'host-two.stdout').read_bytes().splitlines()[-1]);assert stopped==dict(schema_version=1,event='stopped',clean=True)
                address,number=second['address'].rsplit(':',1)
                with socket.socket() as probe:probe.settimeout(3);assert probe.connect_ex((address,int(number)))!=0
                save(folder/'host-two-cleaned.json',dict(pid=second['pid'],exit_code=0,listener_closed=True))
                (case/'host-two-stopped').write_text('Clean second host exit observed\n');assert producer.wait(timeout=25)==0;producer=None
                assert b'test result: ok. 1 passed;' in (folder/'producer.stdout').read_bytes()
                assert sql('final-counts','SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table),(SELECT COUNT(*) FROM undo_log WHERE log_status=0)').strip()==b'0\t0\t0\t0'
                shutil.copytree(case,folder/'runtime');relay.close();relay=None
                cases.append(dict(version=version,direction=direction,folder=label,phase=phase,host_one=first,host_two=second,rejected_control=rejected_control,final_control=final,final_value=int(value)));save(out/'cases.json',cases)
                print('TC250_HOST_RECOVERY_CASE_PASS '+label,flush=True)
        service.finish();save(out/'result.json',dict(status='TC250_AT_HOST_RECOVERY_EXECUTED',versions=['1.99','1.85'],directions=['commit','rollback'],globals=4,branches=4,platform='Windows',original_tc='2.5.0',tcc_xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False))
    except BaseException as error:
        save(out/'failure.json',dict(type=type(error).__name__,message=str(error),completed_cases=cases,whole_plan_complete=False));raise
    finally:
        for process in [host,producer]:
            if process is not None:
                if process.poll() is None:process.kill()
                process.wait(timeout=20)
        if relay is not None:relay.close()
        for handle in handles:handle.close()
        service.cleanup();print('TC250_RECOVERY_EVIDENCE '+str(out),flush=True)


if __name__=='__main__':main()
