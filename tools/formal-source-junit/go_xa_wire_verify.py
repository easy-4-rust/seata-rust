"""Decode original Go XA frames and independently verify prepared/final MySQL state."""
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
    phases={d:load(actor/(d+'-prepared.json')) for d in ['commit','rollback']}
    assert len({p['xid'] for p in phases.values()})==2
    pid=load(actor/'process.json')['pid'];branches={};states=[];by_xid={p['xid']:d for d,p in phases.items()}
    expected={1:100,2:200}
    for direction in ['commit','rollback']:
        phase=phases[direction];xid=phase['xid'];id_=1 if direction=='commit' else 2
        assert phase['pid']==pid and phase['direction']==direction and phase['id']==id_ and phase['initial']==id_*100
        for stage in ['prepared','completed','final']:
            label=direction+'-'+stage;snapshot(out,label,commands)
            globals_=rows(out/(label+'-globals.stdout'));assert len(globals_)==(1 if direction=='commit' else 2)
            revisions={}
            for transaction,status,revision,xid_hex,payload_hex,checksum in globals_:
                body=json.loads(bytes.fromhex(payload_hex));identity=unhex(xid_hex)
                assert identity in by_xid and identity not in revisions and body['xid']==identity
                assert hashlib.sha256(bytes.fromhex(payload_hex)).hexdigest()==checksum.lower()
                assert body['transaction_id']==int(transaction) and body['status']==int(status)
                assert body['application_id']=='go-sdk' and body['transaction_service_group']=='go_interop'
                assert body['transaction_name']=='go-xa-'+by_xid[identity] and body['timeout']==60000
                if identity==xid:
                    assert int(status)==(1 if stage=='prepared' else (9 if direction=='commit' else 11))
                    assert int(revision)==3 if stage=='prepared' else int(revision)>=6
                else:assert int(status)==9 and int(revision)>=6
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
                assert body['branch_id']==branch and body['xid']==unhex(row[1])==xid and body['branch_type']==3 and body['status']==2
                assert body['resource_id']==phase['resource'] and body['client_id']=='go-shared-instance'
                assert body['lock_key'] is None and body['application_data'] is None
            else:assert not branch_rows
            wanted=dict(expected)
            if direction=='commit' and stage!='prepared':wanted[1]=93
            assert values==wanted
            states.append(dict(stage=label,revisions=revisions,business_values=values,branches=len(branch_rows),undo_records=0))
        branch=branches[direction];xa=(xid+'-'+str(branch)).encode()
        for observed in ['prepared','completed']:
            assert commands[direction+'-xa-'+observed]['argv'][-1]=='XA RECOVER CONVERT XID'
        recovered,=rows(out/(direction+'-xa-prepared.stdout'))
        assert list(map(int,recovered[:3]))==[1,len(xa),0] and recovered[3].lower()=='0x'+xa.hex()
        assert not rows(out/(direction+'-xa-completed.stdout'))
        returned=load(actor/(direction+'-returned.json'));finished=load(actor/(direction+'-finished.json'))
        assert returned['xid']==finished['xid']==xid and returned['pid']==finished['pid']==pid
        assert returned['error']==('<nil>' if direction=='commit' else 'owned original Go XA rollback decision')
        assert finished==dict(xid=xid,status=9 if direction=='commit' else 11,final=93 if direction=='commit' else 200,undo_remaining=0,pid=pid,direction=direction)
        if direction=='commit':expected[1]=93
    assert len(set(branches.values()))==2
    wire=out/'bridge/wire';requests={'client':{},'server':{}};replies={'client':{},'server':{}}
    assert not list((wire/'fault').iterdir())
    for path in wire.glob('*.bin'):
        conn,origin,_=path.stem.split('-');value=frame(path)
        assert conn=='1'
        if value['envelope'] in [3,4]:continue
        opposite='server' if origin=='client' else 'client';target=replies[opposite] if value['envelope']==1 else requests[origin]
        assert value['id'] not in target;target[value['id']]=(path.name,value)
    pairs=[];registrations=[];counts={d:[] for d in phases}
    for origin in ['client','server']:
        assert requests[origin].keys()==replies[origin].keys()
        for id_,(name,request) in requests[origin].items():
            response_name,response=replies[origin][id_];kind=request['kind'];assert response['kind']==kind+1
            for filename in [name,response_name]:assert (wire/'delivered'/filename).read_bytes()==(wire/filename).read_bytes()
            if kind in [101,103]:
                assert origin=='client' and request['application']=='go-sdk' and request['group']=='go_interop'
                assert request['version']==('1.1.0' if kind==101 else '1.5.2')
                assert request['envelope']==(2 if kind==101 else 0)
                if kind==103:assert request['resource']==phases['commit']['resource']==phases['rollback']['resource']
                registrations.append(kind);continue
            assert request['envelope']==0
            xid=response['xid'] if kind==1 else request['xid'];assert xid in by_xid;direction=by_xid[xid];phase=phases[direction];branch=branches[direction]
            if kind==1:assert origin=='client' and request['name']=='go-xa-'+direction and request['timeout']==60000
            elif kind==11:
                assert origin=='client' and request['branch_type']==3 and request['resource']==phase['resource'] and request['locks']=='' and request['application_data']=='' and response['branch_id']==branch
            elif kind==13:assert origin=='client' and request['branch_type']==3 and request['branch_id']==branch and request['status']==2 and request['resource']=='' and request['application_data']==''
            elif kind in [3,5]:
                assert origin=='server' and kind==(3 if direction=='commit' else 5) and request['branch_type']==3 and request['resource']==phase['resource'] and request['application_data']==''
                assert request['branch_id']==response['branch_id']==branch and response['xid']==xid and response['status']==(5 if direction=='commit' else 8)
            elif kind in [7,9,15]:
                assert origin=='client' and kind in ([7,15] if direction=='commit' else [9,15]) and response['status']==(9 if direction=='commit' else 11)
            else:raise AssertionError('unexpected XA native kind '+str(kind))
            counts[direction].append(kind);pairs.append(dict(origin=origin,request_id=id_,request=request,response=response))
    assert sorted(registrations)==[101,103]
    assert sorted(counts['commit'])==[1,3,7,11,13,15] and sorted(counts['rollback'])==[1,5,9,11,13,15]
    assert 'connections=1\n' in (wire/'bridge.txt').read_text()
    events=[]
    for line in (out/'mysql-query-audit.stdout').read_text().splitlines():
        thread,kind,raw=line.split('\t')
        if kind!='Prepare':events.append((int(thread),bytes.fromhex(raw).strip()))
    sql_proof=[]
    for direction,phase in phases.items():
        xa=(phase['xid']+'-'+str(branches[direction])).encode();actions=[]
        update=('UPDATE orders SET amount=amount-7 WHERE id='+str(phase['id'])).encode()
        updates=[i for i,(_,statement) in enumerate(events) if statement==update];assert len(updates)==1
        for i,(thread,statement) in enumerate(events):
            if statement.upper().startswith(b'XA ') and xa in statement:
                found=re.fullmatch(rb"XA (START|END|PREPARE|COMMIT|ROLLBACK) '"+re.escape(xa)+rb"'",statement)
                assert found;actions.append((i,thread,found[1].decode()))
        assert [r[2] for r in actions]==['START','END','PREPARE','COMMIT' if direction=='commit' else 'ROLLBACK']
        assert actions[0][0]<updates[0]<actions[1][0]<actions[2][0]<actions[3][0]
        assert actions[0][1]==events[updates[0]][0]==actions[1][1]==actions[2][1]
        thread=actions[0][1]
        assert not any(t==thread and statement.upper() in [b'BEGIN',b'START TRANSACTION',b'COMMIT',b'ROLLBACK'] for t,statement in events)
        sql_proof.append(dict(direction=direction,xa_id=xa.decode(),actions=actions,update_event=updates[0]))
    assert not any(statement.upper().startswith((b'INSERT INTO UNDO_LOG',b'DELETE FROM UNDO_LOG')) for _,statement in events)
    report=dict(status='GO_XA_NATIVE_WIRE_AND_MYSQL_VERIFIED',pid=pid,branches=branches,states=states,pairs=pairs,sql=sql_proof,whole_plan_complete=False,
        verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (out/'wire-sql-verification.json').write_bytes((json.dumps(report,indent=2)+'\n').encode());return report
