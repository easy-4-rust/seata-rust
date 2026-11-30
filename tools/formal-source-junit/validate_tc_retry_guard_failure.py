"""Verify the preserved original-TC failure without relabelling it as acceptance."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile
from java_writer_jdbc_profile_tc import ROOT, module, reg
from validate_linux_xa_original_tc import load, need, sha


def verify(packet):
    catalog=load(packet/'catalog.json')
    need(set(catalog)=={p.relative_to(packet).as_posix() for p in packet.rglob('*') if p.is_file() and p.name!='catalog.json'},'Failure catalog coverage differs')
    for name,digest in catalog.items():need(sha(packet/name)==digest,'Failure catalog bytes differ')
    with zipfile.ZipFile(packet/'source.zip') as archive:
        inputs=load(packet/'source-inputs.json')
        need(set(inputs)==set(archive.namelist()),'Failure source archive coverage differs')
        for name,digest in inputs.items():need(hashlib.sha256(archive.read(name)).hexdigest()==digest,'Failure archived source differs')
    report=load(packet/'diagnostic-result.json');case=packet/report['failed_case'];checkpoint=load(case/'checkpoint.json')
    need(report['acceptance_passed'] is False and report['whole_plan_complete'] is False,'Original failure was claimed as acceptance')
    need(not (packet/'tc-retry-guard-binding.json').exists() and '-Dloader.path=/mysql-driver.jar' in load(packet/'tc-started.json')['Config']['Cmd'],'Failure used a modified TC profile')
    need((packet/'java-pin.stdout').read_text().strip()==reg.PIN and load(packet/'java-dependencies.json')[0]['sha256']==reg.JAR_SHA,'Failure original TC pin differs')
    for name,sub in [('SessionHolder','session'),('SessionHelper','session'),('DefaultCoordinator','coordinator')]:
        original=subprocess.check_output(['git','-C',str(reg.ORACLE),'show',reg.PIN+':server/src/main/java/org/apache/seata/server/'+sub+'/'+name+'.java'])
        need((packet/('original-'+name+'.java')).read_bytes()==original,'Failure explanatory source differs')
    wire=module('tc_retry_failure_wire',ROOT/'tools/java-go-at-shared-lock/wire.py')
    frames=[wire.decode(row) for row in load(case/'proxy-events.json') if row.get('event')=='wire']
    end,=[row for row in frames if row['code'] in [7,9]]
    need(end['code']==9 and end['xid']==checkpoint['xid'],'Original failure End was replayed or changed')
    response,=[row for row in frames if row['code']==10 and row['connection']==end['connection'] and row['id']==end['id']]
    need(response['result']==1 and response['error']==0 and response['status']==11,'Original failure lacked successful Rollbacked reply')
    trace=load(case/'observations/proof/original-java-xa-end-result.json')
    need(trace['observation']['kind']=='observed' and trace['observation']['status']=='Rollbacked','Original actual typed result differs')
    callback,=[row for row in frames if row['code']==5];reply,=[row for row in frames if row['code']==6]
    need(callback['xid']==reply['xid']==checkpoint['xid'] and callback['branch_id']==reply['branch_id']==int(checkpoint['branch_id'])
         and reply['result']==1 and reply['status']==8,'Original branch did not confirm rollback')
    diagnosis=packet/'retained-database-diagnosis'
    state=(diagnosis/'logical-state.stdout').read_bytes().strip().replace(b'\r',b'').splitlines()
    identity=checkpoint['xid'].encode().hex().upper()+'\t'+checkpoint['branch_id']
    need(len(state)==4 and state[0]==(checkpoint['xid']+'\t4').encode() and state[1]==b'0'
         and state[2]==(identity+'\t2\t1').encode(),'Retained database no longer proves orphan Rollbacking with completed branch')
    before_uuid=(packet/(case.name+'-uuid-before-restart.stdout')).read_bytes().strip()
    need(state[3].split(b'\t')[0]==before_uuid,'Retained diagnostic used another database instance')
    tc_log,=packet.glob('cleanup-logs-xa-linux-tc-*.stdout');logs=tc_log.read_bytes()
    need(b'Exception running function with key = Rollbacking' in logs
         and b'DefaultCoordinator.handleRollbackingByScheduled' in logs and b'Server shutdown in progress' in logs,'Original interrupted scheduler stack missing')
    need(b'Rollback global transaction successfully, xid = '+checkpoint['xid'].encode()+b'.' in logs,'Original TC terminal log missing')
    need(b'original TC did not remove original global/branch after retry' in (packet/'run-failure.log').read_bytes(),'Original persistent cleanup deadline failure missing')
    return dict(status='ORIGINAL_TC_SCHEDULER_FAILURE_VERIFIED',failed_case=case.name,unmodified_TC_gate_passed=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);args=parser.parse_args()
    print(json.dumps(verify(args.packet)))
