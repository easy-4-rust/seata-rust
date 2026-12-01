"""Mounted JSON handoff: wait for a complete original payload before observing AT."""
import hashlib
import json
import time
from pathlib import Path
from tc250_runtime import ROOT


def wait_file(path,process,seconds=60):
    deadline=time.monotonic()+seconds
    while not path.is_file():
        if process.poll() is not None:raise RuntimeError('Client stopped before '+path.name)
        if time.monotonic()>=deadline:raise TimeoutError('Client marker deadline '+path.name)
        time.sleep(.025)


def wait_json(path,process,seconds=60):
    deadline=time.monotonic()+seconds
    while True:
        try:return json.loads(path.read_bytes())
        except (FileNotFoundError,PermissionError,json.JSONDecodeError):pass
        if process.poll() is not None:raise RuntimeError('Client stopped before complete '+path.name)
        if time.monotonic()>=deadline:raise TimeoutError('Complete JSON marker deadline '+path.name)
        time.sleep(.01)


def observe_at(folder,process,sql,direction):
    matrix=json.loads((ROOT/'crates/seata_orm_rbatis/tests/data/entity_cases.json').read_bytes());records=[]
    business="SELECT CAST(JSON_ARRAY(CAST(id AS CHAR),v,note,CAST(amount AS CHAR),HEX(bytes),payload) AS CHAR) FROM orm_items ORDER BY id"
    for case in matrix['accepted']:
        key=case['id'];phase=wait_json(folder/(key+'.held.json'),process)
        rows=[json.loads(line) for line in sql(key+'-phase-business',business).splitlines()]
        assert rows==case['expected']==phase['phase_one']
        tc=sql(key+'-phase-tc','SELECT xid,branch_id,resource_id,status FROM branch_table; SELECT xid,branch_id,table_name,pk FROM lock_table ORDER BY table_name,pk')
        undo=(folder/(key+'.undo.json')).read_bytes()
        query="SELECT HEX(u.rollback_info),HEX(b.undo_sha256),b.first_phase_committed,b.jdbc_profile FROM undo_log u JOIN seata_rs_at_branch_v1 b ON b.xid=CAST(u.xid AS BINARY) AND b.branch_id=u.branch_id WHERE u.log_status=0"
        raw=sql(key+'-phase-undo',query).decode().strip().split('\t')
        assert bytes.fromhex(raw[0])==undo and raw[1].lower()==hashlib.sha256(undo).hexdigest() and raw[2:]==['1','1']
        (folder/(key+'.release')).write_text('Independent physical state observed\n')
        wait_json(folder/(key+'.finished.json'),process)
        deadline=time.monotonic()+30
        while sql(key+'-terminal-counts','SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table),(SELECT COUNT(*) FROM undo_log WHERE log_status=0)').strip()!=b'0\t0\t0\t0':
            assert time.monotonic()<deadline;time.sleep(.05)
        final=[json.loads(line) for line in sql(key+'-final-business',business).splitlines()]
        assert final==(case['expected'] if direction=='commit' else matrix['seed'])
        recovery=sql(key+'-final-witness',"SELECT phase,terminal,commit_terminal,first_phase_committed,HEX(undo_sha256) FROM seata_rs_at_branch_v1 WHERE xid=X'"+phase['xid'].encode().hex()+"' AND branch_id="+str(phase['branch_id'])).decode().strip().split('\t')
        assert recovery[:4]==(['1','0','1','1'] if direction=='commit' else ['2','1','0','1']) and recovery[4].lower()==raw[1].lower()
        records.append(dict(id=key,phase=phase,final=final,undo_sha256=raw[1].lower(),tc_phase=tc.decode(),recovery=recovery))
        (folder/(key+'.ack')).write_text('Independent terminal observed\n')
    (folder/'physical-at-observations.json').write_text(json.dumps(records,indent=2)+'\n',encoding='utf-8')
    return len(records)
