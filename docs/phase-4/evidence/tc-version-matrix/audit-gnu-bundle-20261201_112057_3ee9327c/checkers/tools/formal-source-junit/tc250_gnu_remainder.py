"""Execute dual Rust GNU AT/rbatis, TCC and XA against the original TC 2.5.0."""
import json
from pathlib import Path
import shutil
import subprocess
import time
import uuid
from tc250_owned_service import ROOT,save,port
from tc250_gnu_service import GnuMatrixService,UBUNTU
from tc250_runtime import PASSWORD
from tc250_gnu_at_observer import observe_at
from verify_tc250_matrix import load,need,sha
from rm_host_recovery_proxy import RecoveryWireProxy


BASE_PACKET=ROOT/'docs/phase-4/evidence/tc-version-matrix/gnu-normal-20261201_111616_1baba05a'
BASE_CATALOG_SHA='55e2d262c4b7e57baf6e609c23619e78294f71f43ca354ea97dd4ae5474cd7c8'

def main():
    need(sha(BASE_PACKET/'catalog.json')==BASE_CATALOG_SHA,'GNU remainder base catalog changed')
    for row in load(BASE_PACKET/'catalog.json'):need(sha(BASE_PACKET/row['path'])==row['sha256'],'GNU remainder base bytes changed')
    completed=load(BASE_PACKET/'cases.json');previous={(r['version'],r['branch_type'],r['direction']) for r in completed}
    need(len(completed)==7 and previous=={('1.99',kind,direction) for kind in ['at','tcc','xa'] for direction in ['commit','rollback']}|{('1.85','at','commit')} and load(BASE_PACKET/'failure.json')['type']=='JSONDecodeError','GNU remainder base successful population differs')
    wanted={(v,k,d) for v in ['1.99','1.85'] for k in ['at','tcc','xa'] for d in ['commit','rollback']}-previous
    need(len(wanted)==5,'GNU remainder population differs')
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8];out=ROOT/'docs/phase-4/evidence/tc-version-matrix'/('gnu-remainder-'+token);work=Path('D:/codex-builds')/('tc250-gnu-remainder-'+token)
    service=GnuMatrixService(out,work,token);relay=process=None;handles=[];cases=[]
    print('TC250_GNU_MATRIX '+str(out),flush=True)
    save(out/'base-input.json',dict(packet=BASE_PACKET.relative_to(ROOT).as_posix(),catalog_sha256=BASE_CATALOG_SHA,completed_cases=completed))
    names=['tc250_gnu_remainder.py','tc250_gnu_at_observer.py','tc250_gnu_matrix.py','tc250_gnu_service.py','tc250_gnu_artifact.py','tc250_owned_service.py','tc250_runtime.py','tc250_at_observer.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py']
    service.snapshot(['tools/formal-source-junit/'+name for name in names]+['tools/java-go-at-shared-lock/proxy.py','docs/phase-4/tc-250-gnu-matrix-contract.md','docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml'])
    try:
        for name,path in [('cc.cmd',Path('D:/Temp/seata-linux-cc.cmd')),('cc.py',Path('D:/Temp/seata-linux-cc.py')),('ar.cmd',ROOT.parent/'.seata-node-linux/zig-ar.cmd')]:shutil.copyfile(path,out/name)
        for version in ['1.85']:service.build_clients(version)
        service.start()
        for version in ['1.85']:
            for kind,test in [('at','live_client_mysql_java'),('tcc','live_tcc_java'),('xa','live_xa_java')]:
                for direction in ['commit','rollback']:
                    if (version,kind,direction) not in wanted:continue
                    label=version+'-'+kind+'-'+direction;folder=out/label;folder.mkdir();observations=work/label;observations.mkdir();listener=port()
                    relay=RecoveryWireProxy(folder,listener,service.tc_port);relay.start();endpoint=f'{service.host_ip}:{listener}'
                    selected='native::original_java_tc_executes_unified_client' if kind=='at' else 'original_java_tc_'+('commits' if direction=='commit' else 'rolls_back')+('_original_tcc_branch' if kind=='tcc' else '_managed_xa_original_branch')
                    artifact=service.artifacts[version+'-'+test];inside='/seata-owned-runtime/xa';argv=['/artifacts/'+Path(artifact['path']).name,selected,'--ignored','--exact','--nocapture']
                    extra=dict(SEATA_MYSQL_PORT='3306',SEATA_MYSQL_PASSWORD=PASSWORD,SEATA_MYSQL_DATABASE='admission',SEATA_RM_ENDPOINT=endpoint,SEATA_TM_ENDPOINT=endpoint,SEATA_XA_OUT=inside,SEATA_SQL_MATRIX_OUT=inside,SEATA_SQL_MATRIX_DIRECTION=direction)
                    options=['--network','container:'+service.database,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532','--pids-limit','128','--memory','512m','--mount',f'type=bind,source={work/"artifacts"},target=/artifacts,readonly','--mount',f'type=bind,source={observations},target={inside}']
                    for key,value in sorted(extra.items()):options+=['-e',key+'='+value]
                    sql=lambda name,text:service.sql(label+'-'+name,text)
                    sql('enable-log',"SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON")
                    name='tc250-gnu-'+label.replace('.','-')+'-'+token.replace('_','-');started=service.create(name,UBUNTU,options,argv);save(folder/'client-started.json',started);save(folder/'client-command.json',dict(argv=argv,sha256=artifact['sha256'],container_id=started['Id'],environment=extra))
                    stdout=(folder/'wait.stdout').open('wb');stderr=(folder/'wait.stderr').open('wb');handles.extend([stdout,stderr]);process=subprocess.Popen(['docker','--config','D:/Temp/seata-docker-config','wait',name],env=service.env,stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW)
                    count=observe_at(observations,process,sql,direction) if kind=='at' else 1
                    assert process.wait(timeout=100)==0;process=None;ended=service.inspect(name);save(folder/'client-ended.json',ended)
                    logs=service.command(label+'-client-logs',['docker','logs',name]);(folder/'client.stdout').write_bytes(logs.stdout);(folder/'client.stderr').write_bytes(logs.stderr)
                    assert ended['State']['ExitCode']==0 and b'test result: ok. 1 passed;' in logs.stdout,'GNU original TC client failed: '+label
                    relay.close();assert not relay.errors;relay=None;shutil.copytree(observations,folder/'observations')
                    sql('tc-final','SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table)');sql('prepared-final','XA RECOVER CONVERT XID')
                    table={'at':'orm_items','tcc':'tcc_managed','xa':'xa_managed'}[kind];sql('business-final','SELECT * FROM '+table+' ORDER BY id')
                    sql('dml',"SELECT command_type,argument FROM mysql.general_log WHERE command_type IN ('Query','Execute') AND (argument LIKE 'INSERT INTO "+table+"%' OR argument LIKE 'UPDATE "+table+"%' OR argument LIKE 'DELETE FROM "+table+"%' OR argument LIKE 'XA %') ORDER BY event_time,thread_id")
                    if kind=='tcc':sql('fence-final','SELECT HEX(xid),branch_id,status,HEX(resource_id),HEX(application_data) FROM seata_rs_tcc_fence_v1')
                    if kind=='xa':sql('xa-final','SELECT HEX(xid),branch_id,phase,completed,HEX(resource_id) FROM seata_rs_xa_branch_v1')
                    cases.append(dict(version=version,branch_type=kind,direction=direction,folder=label,globals=count));save(out/'cases.json',cases);print('TC250_GNU_CASE_PASS '+label,flush=True)
        service.finish();save(out/'result.json',dict(status='TC250_GNU_REMAINDER_EXECUTED',cases=5,globals=7,versions=['1.85'],platform='x86_64-unknown-linux-gnu',original_tc='2.5.0',recovery_matrix_complete=False,full_matrix_complete=False,whole_plan_complete=False))
    except BaseException as error:
        save(out/'failure.json',dict(type=type(error).__name__,message=str(error),completed_cases=cases,whole_plan_complete=False));raise
    finally:
        if process is not None:
            if process.poll() is None:process.kill()
            process.wait(timeout=20)
        if relay is not None:relay.close()
        for handle in handles:handle.close()
        service.cleanup();print('TC250_GNU_EVIDENCE '+str(out),flush=True)


if __name__=='__main__':main()
