"""Decode original Java XA frames and independently verify prepared/final MySQL state."""
import hashlib
import json
from pathlib import Path
import re
from java250_rm_wire_verify import frame, rows, unhex
from go_at_rm_inflight_wire_verify import snapshot


def load(path):
    return json.loads(path.read_bytes())


def verify(directory):
    out=Path(directory);actor=out/'actor';commands={r['label']:r for r in load(out/'commands.json')}
    phases={d:load(actor/(d+'-phase-one.json')) for d in ['commit','rollback']}
    assert len({p['xid'] for p in phases.values()})==2
    pid=phases['commit']['pid'];branches={};states=[];by_xid={p['xid']:d for d,p in phases.items()}
    expected={1:100,2:200}
    for direction in ['commit','rollback']:
        phase=phases[direction];xid=phase['xid'];id_=1 if direction=='commit' else 2
        assert phase['pid']==pid and phase['direction']==direction and phase['id']==id_ and phase['initial']==id_*100
        for stage in ['prepared','final']:
            label=direction+'-'+stage;snapshot(out,label,commands)
            globals_=rows(out/(label+'-globals.stdout'));assert len(globals_)==(1 if direction=='commit' else 2)
            revisions={}
            for transaction,status,revision,xid_hex,payload_hex,checksum in globals_:
                body=json.loads(bytes.fromhex(payload_hex));identity=unhex(xid_hex)
                assert identity in by_xid and identity not in revisions and body['xid']==identity
                assert hashlib.sha256(bytes.fromhex(payload_hex)).hexdigest()==checksum.lower()
                assert body['transaction_id']==int(transaction) and body['status']==int(status)
                assert body['application_id']=='java-sdk' and body['transaction_service_group']=='interop'
                assert body['transaction_name']=='java-xa-'+by_xid[identity] and body['timeout']==60000
                if identity==xid:
                    assert int(status)==(1 if stage=='prepared' else (9 if direction=='commit' else 11))
                    assert int(revision)==2 if stage=='prepared' else int(revision)>=5
                else:assert int(status)==9 and int(revision)>=5
                revisions[identity]=int(revision)
            receipts=rows(out/(label+'-receipts.stdout'));assert len(receipts)==sum(revisions.values())
            assert len({r[0] for r in receipts})==len(receipts)
            for identity,revision in revisions.items():
                group=[r for r in receipts if unhex(r[1])==identity]
                assert sorted(int(r[3]) for r in group)==list(range(1,revision+1))
                assert all(1<=len(bytes.fromhex(r[0]))<=128 and len(bytes.fromhex(r[2]))==32 for r in group)
            branch_rows=rows(out/(label+'-branches.stdout'))
            assert not rows(out/(label+'-locks.stdout')) and not rows(out/(label+'-claims.stdout'))
            business=rows(out/(label+'-business.stdout'));assert all(len(r)==2 for r in business)
            values={int(r[0]):int(r[1]) for r in business}
            if stage=='prepared':
                row,=branch_rows;body=json.loads(bytes.fromhex(row[2]));branch=int(row[0]);branches[direction]=branch
                assert hashlib.sha256(bytes.fromhex(row[2])).hexdigest()==row[3].lower()
                assert body['branch_id']==branch and body['xid']==unhex(row[1])==xid and body['branch_type']==3 and body['status']==1
                assert body['resource_id']==phase['resource'] and body['client_id']=='java-rm-instance'
                assert body['lock_key'] is None and body['application_data'] is None
            else:assert not branch_rows
            wanted=dict(expected)
            if direction=='commit' and stage!='prepared':wanted[1]=93
            assert values==wanted
            states.append(dict(stage=label,revisions=revisions,business_values=values,branches=len(branch_rows),undo_records=0))
        branch=branches[direction];xa=xid.encode()+('-'+str(branch)).encode()
        for observed in ['prepared','completed']:assert commands[direction+'-xa-'+observed]['argv'][-1]=='XA RECOVER CONVERT XID'
        recovered,=rows(out/(direction+'-xa-prepared.stdout'))
        assert list(map(int,recovered[:3]))==[9752,len(xid.encode()),len(('-'+str(branch)).encode())] and recovered[3].lower()=='0x'+xa.hex()
        assert phase['branch_id']==branch and phase['after']==phase['initial'] and phase['format_id']==9752
        assert phase['gtrid_length']==len(xid.encode()) and phase['bqual_length']==len(('-'+str(branch)).encode()) and phase['data_hex']==xa.hex()
        assert not rows(out/(direction+'-xa-completed.stdout'))
        finished=load(actor/(direction+'-finished.json'))
        assert finished==dict(phase,final=93 if direction=='commit' else 200,undo_remaining=0,global_status='Committed' if direction=='commit' else 'Rollbacked')
        if direction=='commit':expected[1]=93
    assert len(set(branches.values()))==2
    by_xid={p['xid']:p for p in phases.values()}
    requests = {'client': {}, 'server': {}}; replies = {'client': {}, 'server': {}}
    history = {}; pairs = []; merged = 0; registrations = []; per_xid={identity:[] for identity in by_xid}
    for path in sorted((actor / 'wire').glob('*.bin'), key=lambda p: (int(p.name.split('-')[0]), int(p.stem.split('-')[2]))):
        connection, origin, _ = path.stem.split('-'); connection = int(connection)
        value = frame(path); key = (connection, value['id'])
        if value['envelope'] in (3, 4): continue
        if value['envelope'] == 1:
            destination = replies['server' if origin == 'client' else 'client']
        else:
            assert value['envelope'] in (0, 2)
            destination = requests[origin]
            ids = [value['id']] + value.get('ids', [])
            used = history.setdefault((origin, connection), set())
            assert len(set(ids)) == len(ids) and not used.intersection(ids); used.update(ids)
        assert key not in destination; destination[key] = value
    for origin in ['client', 'server']:
        assert requests[origin].keys() == replies[origin].keys()
        for key, request in requests[origin].items():
            reply = replies[origin][key]
            if request['kind'] in (101, 103):
                assert request['envelope'] == 0 and reply['kind'] == request['kind'] + 1
                assert request['version'] == '2.5.0' and request['application'] == 'java-sdk' and request['group'] == 'interop'
                if request['kind'] == 103: assert request['resource'] == phases['commit']['resource']
                registrations.append(request['kind']); continue
            if request['kind'] == 59:
                assert request['envelope'] == 2 and reply['kind'] == 60
                children, results = request['children'], reply['children']; assert len(children) == len(results); merged += 1
            else:
                assert request['envelope'] == 0
                children, results = [request], [reply]
            for child, result in zip(children, results):
                assert result['kind'] == child['kind'] + 1
                kind = child['kind']
                if kind == 1:
                    assert origin=='client'
                    phase = by_xid[result['xid']]
                    assert child['name'] == 'java-xa-' + phase['direction'] and child['timeout'] == 60000
                else:
                    phase = by_xid[child['xid']]
                if kind in (3, 5, 11, 13):
                    assert child['branch_type'] == 3
                if kind == 11:
                    assert origin=='client'
                    assert child['resource'] == phase['resource'] and child['locks'] == ''
                    assert child['application_data'] == '' and result['branch_id'] == phase['branch_id']
                elif kind == 13:
                    assert child['branch_id'] == phase['branch_id'] and child['status'] == 2 and child['application_data'] == ''
                elif kind in (3, 5):
                    assert origin == 'server' and child['branch_id'] == result['branch_id'] == phase['branch_id']
                    assert child['resource'] == phase['resource'] and child['application_data'] == ''
                    assert result['xid'] == child['xid'] and result['status'] == (5 if kind == 3 else 8)
                    assert phase['direction'] == ('commit' if kind == 3 else 'rollback')
                elif kind in (7, 9, 15):
                    assert origin=='client' and kind in ([7,15] if phase['direction']=='commit' else [9,15])
                    assert result['status'] == (9 if phase['direction'] == 'commit' else 11)
                per_xid[phase['xid']].append(kind)
                pairs.append(dict(origin=origin, connection=key[0], parent=key[1], request=child, response=result))
    assert sorted(registrations) == [101, 103]
    assert len(pairs) == 10 and sorted(pair['request']['kind'] for pair in pairs) == [1, 1, 3, 5, 7, 9, 11, 11, 15, 15]
    assert merged == 8
    for identity,kinds in per_xid.items():assert sorted(kinds)==([1,3,7,11,15] if by_xid[identity]['direction']=='commit' else [1,5,9,11,15])
    assert 'field_translation=false' in (actor / 'wire/bridge.txt').read_text()
    events=[]
    for line in (out/'mysql-query-audit.stdout').read_text().splitlines():
        thread,kind,raw=line.split('\t')
        if kind!='Prepare':events.append((int(thread),bytes.fromhex(raw).strip()))
    sql_proof=[]
    for direction,phase in phases.items():
        xa=('0x'+phase['xid'].encode().hex()+',0x'+('-'+str(branches[direction])).encode().hex()+',0x2618').encode();actions=[]
        update=('UPDATE orders SET amount=amount-7 WHERE id='+str(phase['id'])).encode()
        updates=[i for i,(_,statement) in enumerate(events) if statement==update];assert len(updates)==1
        for i,(thread,statement) in enumerate(events):
            if statement.upper().startswith(b'XA ') and xa in statement:
                found=re.fullmatch(rb"XA (START|END|PREPARE|COMMIT|ROLLBACK) "+re.escape(xa),statement)
                assert found;actions.append((i,thread,found[1].decode()))
        assert [r[2] for r in actions]==['START','END','PREPARE','COMMIT' if direction=='commit' else 'ROLLBACK']
        assert actions[0][0]<updates[0]<actions[1][0]<actions[2][0]<actions[3][0]
        assert actions[0][1]==events[updates[0]][0]==actions[1][1]==actions[2][1]
        thread=actions[0][1]
        assert not any(t==thread and statement.upper() in [b'BEGIN',b'START TRANSACTION',b'COMMIT',b'ROLLBACK'] for t,statement in events)
        sql_proof.append(dict(direction=direction,xa_id=xa.decode(),actions=actions,update_event=updates[0]))
    assert not any(statement.upper().startswith((b'INSERT INTO UNDO_LOG',b'DELETE FROM UNDO_LOG')) for _,statement in events)
    report=dict(status='JAVA250_XA_NATIVE_WIRE_AND_MYSQL_VERIFIED',pid=pid,branches=branches,states=states,pairs=pairs,merged_frames=merged,sql=sql_proof,whole_plan_complete=False,
        verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (out/'wire-sql-verification.json').write_bytes((json.dumps(report,indent=2)+'\n').encode());return report
