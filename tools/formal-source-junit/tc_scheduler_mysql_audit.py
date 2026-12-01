"""Verify executed scheduler source, independent SQL state and regression logs."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[2]


def sha(raw): return hashlib.sha256(raw).hexdigest()
def read(packet,name): return (packet/name).read_text(encoding='utf-8')
def rows(packet,name): return [line.split('\t') for line in read(packet,name).splitlines()]
def decode(value): return bytes.fromhex(value).decode('utf-8')


def verify(packet):
    result=json.loads(read(packet,'result.json'))
    assert len(result['runs'])==12 and all(row['passed'] for row in result['runs'])
    assert result['whole_plan_complete'] is False and result['standalone_tc_complete'] is False
    assert json.loads(read(packet,'cleanup.json'))['removed'] is True
    sources=json.loads(read(packet,'source-inputs.json'))
    with zipfile.ZipFile(packet/'source-inputs.zip') as archive:
        assert set(archive.namelist())=={row['path'] for row in sources}
        for row in sources: assert sha(archive.read(row['path']))==row['sha256']==sha((ROOT/row['path']).read_bytes())
    commands=json.loads(read(packet,'commands.json')); outcomes=[]
    expected_versions={4001:6,4002:8,4003:7,4004:3,4005:3,4006:7,4007:6,4008:6,4009:6,4040:6,4050:6}
    expected_status={4001:13,4002:9,4003:5,4004:20,4005:5,4006:3,4007:9,4008:11,4040:13,4050:9}
    expected_tasks={4001:(1,2,1,1201),4002:(1,2,2,2300),4003:(1,1,2,3300),4004:(0,1,0,1101),4005:(1,1,1,4100),4006:(1,1,2,5300),4007:(1,2,1,5100),4008:(1,2,2,6300),4009:(1,2,1,7200)}
    for version in ['1.99','1.85']:
        assert ('rustc '+version+'.') in read(packet,'rustc-'+version+'.stdout')
        for case in ['mysql_transaction_store','mysql_commit_unknown','mysql_global_locks','mysql_lock_commit_unknown','mysql_recovery_engine','mysql_retry_scheduler']:
            label=version+'-'+case
            assert next(row for row in commands if row['label']==label)['exit_code']==0
            assert next(row for row in commands if row['label']==label+'-reset')['exit_code']==0
            assert 'test result: ok. 1 passed;' in read(packet,label+'.stdout')
        assert 'TC_SCHEDULER_DURABLE_BACKOFF_TIMEOUT_REOPEN_BUDGET_CONCURRENCY_CANCEL_DRAIN_VERIFIED' in read(packet,version+'-mysql_retry_scheduler.stdout')
        physical=rows(packet,version+'-physical.stdout')
        globals_=[row for row in physical if len(row)==6]; versions=[row for row in physical if len(row)==3]; receipts=[row for row in physical if len(row)==4]
        assert len(globals_)==len(versions)==11 and len(receipts)==64 and physical[-1]==['4']
        actual_versions={int(row[1]):int(row[2]) for row in versions}; assert actual_versions==expected_versions
        actual_status={}
        for row in globals_:
            raw=bytes.fromhex(row[4]); value=json.loads(raw)
            assert sha(raw)==row[5].lower() and value['transaction_id']==int(row[0]) and value['status']==int(row[1]) and value['xid']==decode(row[3])
            assert int(row[2])==expected_versions[int(row[0])]
            actual_status[int(row[0])]=int(row[1])
        assert actual_status[4009] in [9,13]
        assert {key:value for key,value in actual_status.items() if key!=4009}==expected_status
        receipt_map={decode(row[0]):row for row in receipts}; assert len(receipt_map)==64
        timeout_id='timeout:'+sha(b'127.0.0.1:8091:4009')+':2'
        assert int('client-commit-4009' in receipt_map)+int(timeout_id in receipt_map)==1
        assert ('client-commit-4009' in receipt_map)==(actual_status[4009]==9)
        assert all(len(bytes.fromhex(row[2]))==32 for row in receipts)
        schedules=rows(packet,version+'-schedule.stdout'); assert len(schedules)==11
        states={}
        for row in schedules:
            id_=int(decode(row[0]).rsplit(':',1)[1]);kind,state,attempts,next_ms,revision=map(int,row[1:])
            assert revision==expected_versions[id_]
            if id_ in expected_tasks: assert (kind,state,attempts,next_ms)==expected_tasks[id_]
            else: assert kind==1 and state==2 and attempts==(1 if id_==4040 else 2) and next_ms>1_000_000_000_000
            states[id_]=state
        assert sum(value==2 for value in states.values())==7 and sum(value==1 for value in states.values())==4
        branches=rows(packet,version+'-branches.stdout'); retained={}
        for row in branches:
            raw=bytes.fromhex(row[2]);value=json.loads(raw)
            assert sha(raw)==row[3].lower() and value['branch_id']==int(row[0]) and value['xid']==decode(row[1]) and value['branch_type']==0
            retained[int(row[0])]=value['status']
        assert retained=={40031:9,40041:1,40051:14,40061:6}
        locks=rows(packet,version+'-locks.stdout');claims=rows(packet,version+'-claims.stdout');assert len(locks)==len(claims)==4
        lock_map={row[0].lower():row for row in locks}
        for branch in retained:
            fields=[b'schedule-resource',b'account',str(branch).encode()]
            key=sha(b''.join(len(value).to_bytes(8,'big')+value for value in fields))
            row=lock_map[key];xid='127.0.0.1:8091:'+str(branch//10)
            assert [bytes.fromhex(value) for value in row[1:4]]==fields and decode(row[4])==xid
            assert any(row[0].lower()==key and int(row[1])==branch and decode(row[2])==xid for row in claims)
        outcomes.append(dict(version=version,globals=11,receipts=64,tasks=11,finished=7,suspended=4,retained_branches=4))
    return dict(status='TC_SCHEDULER_MYSQL_AUDITED',runtime_cases=12,verified_source_files=len(sources),physical=outcomes,owned_container_removed=True,whole_plan_complete=False,standalone_tc_complete=False)


def main():
    packet=ROOT/sys.argv[1];report=verify(packet);regression={}
    for version in ['199','185']:
        for kind in ['clippy','workspace']:
            path=Path('D:/codex-builds')/('tc-scheduler-'+kind+'-'+version+'.log');raw=path.read_bytes();text=raw.decode('utf-8',errors='replace')
            assert 'error:' not in text and 'FAILED' not in text
            if kind=='workspace':
                counts=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',text)
                assert counts and 'Doc-tests seata_server' in text
                regression[version]=dict(passed=sum(int(row[0]) for row in counts),ignored=sum(int(row[2]) for row in counts))
                assert 'durable_retry_policy_caps_attempt_backoff ... ok' in text
            else: assert 'Finished `dev` profile' in text
            (packet/('verification-'+path.name)).write_bytes(raw)
    assert not subprocess.check_output(['git','diff','--name-only','ee1c1126c7c6590ebab5f63abae1db86dc4847ef','--','crates','third_party','Cargo.toml','Cargo.lock'],cwd=ROOT).strip()
    report['existing_client_rm_dependencies_unchanged']=True;report['regression']=regression
    (packet/'audit.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    catalog=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p.read_bytes())) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']
    (packet/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report))


if __name__=='__main__':main()
