"""Decode original Go TCC frames and independently verify prepared/final MySQL state."""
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
    expected={1:100,2:200};application_data={};contexts={p['xid']:p['action_context'] for p in phases.values()}
    for direction in ['commit','rollback']:
        phase=phases[direction];xid=phase['xid'];id_=1 if direction=='commit' else 2
        assert phase['pid']==pid and phase['direction']==direction and phase['id']==id_ and phase['initial']==id_*100
        for stage in ['prepared','completed','final']:
            label=direction+'-'+stage;snapshot(out,label,commands)
            assert 'FROM business.undo_log ORDER BY branch_id' in commands[label+'-snapshot']['argv'][-1]
            globals_=rows(out/(label+'-globals.stdout'));assert len(globals_)==(1 if direction=='commit' else 2)
            revisions={}
            for transaction,status,revision,xid_hex,payload_hex,checksum in globals_:
                body=json.loads(bytes.fromhex(payload_hex));identity=unhex(xid_hex)
                assert identity in by_xid and identity not in revisions and body['xid']==identity
                assert hashlib.sha256(bytes.fromhex(payload_hex)).hexdigest()==checksum.lower()
                assert body['transaction_id']==int(transaction) and body['status']==int(status)
                assert body['application_id']=='go-sdk' and body['transaction_service_group']=='go_interop'
                assert body['transaction_name']=='go-tcc-'+by_xid[identity] and body['timeout']==60000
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
            business=rows(out/(label+'-business.stdout'));assert all(len(r)==2 or r[0] in ['fence','action'] for r in business)
            values={int(r[0]):int(r[1]) for r in business if len(r)==2}
            if stage=='prepared':
                row,=branch_rows;body=json.loads(bytes.fromhex(row[2]));branch=int(row[0]);branches[direction]=branch
                assert hashlib.sha256(bytes.fromhex(row[2])).hexdigest()==row[3].lower()
                assert body['branch_id']==branch and body['xid']==unhex(row[1])==xid and body['branch_type']==1 and body['status']==1
                assert body['resource_id']==phase['resource'] and body['client_id']=='go-shared-instance'
                assert body['lock_key'] is None and json.loads(body['application_data'])==dict(actionContext=contexts[xid])
                application_data[xid]=body['application_data']
            else:assert not branch_rows
            wanted=dict(expected)
            if stage=='prepared' or direction=='commit':wanted[id_]=phase['initial']-7
            assert values==wanted
            states.append(dict(stage=label,revisions=revisions,business_values=values,branches=len(branch_rows),undo_records=0))
            fences=[r for r in business if r[0]=='fence'];actions=[r for r in business if r[0]=='action']
            seen_directions=['commit'] if direction=='commit' else ['commit','rollback']
            assert len(fences)==len(seen_directions)
            for observed_direction in seen_directions:
                observed_phase=phases[observed_direction];identity=observed_phase['xid'];bid=observed_phase['branch_id']
                fence,=[r for r in fences if unhex(r[1])==identity]
                expected_status=1 if identity==xid and stage=='prepared' else (2 if observed_direction=='commit' else 3)
                assert fence==['fence',identity.encode().hex().upper(),str(bid),'go-tcc-order-action'.encode().hex().upper(),str(expected_status)]
                records=[r for r in actions if unhex(r[1])==identity];wanted_phases={'try'} if expected_status==1 else {'try','confirm' if observed_direction=='commit' else 'cancel'}
                assert {r[3] for r in records}==wanted_phases and len(records)==len(wanted_phases)
                for r in records:assert int(r[2])==bid and int(r[4])==observed_phase['id'] and int(r[5])==({'try':-7,'confirm':0,'cancel':7}[r[3]])
            assert len(actions)==sum(1 if unhex(r[1])==xid and stage=='prepared' else 2 for r in fences)
        branch=branches[direction];context=contexts[xid]
        assert branch==phase['branch_id'] and phase['resource']=='go-tcc-order-action'
        assert set(context)=={'id','amount','direction','marker','receipt','action-start-time','actionName','host-name','sys::commit','sys::prepare','sys::rollback'}
        assert context['id']==id_ and context['amount']==7 and context['direction']==direction and context['marker']=='原始TCC参数' and context['receipt']=='原始TCC回执'
        assert context['actionName']==phase['resource'] and context['sys::commit']=='Commit' and context['sys::prepare']=='Prepare' and context['sys::rollback']=='Rollback'
        assert isinstance(context['action-start-time'],int) and context['action-start-time']>0 and context['host-name']
        for local_phase in ['try','confirm' if direction=='commit' else 'cancel']:
            assert load(actor/(direction+'-'+local_phase+'-context.json'))==dict(xid=xid,branch_id=branch,action_name=phase['resource'],action_context=context,pid=pid)
        returned=load(actor/(direction+'-returned.json'));finished=load(actor/(direction+'-finished.json'))
        assert returned['xid']==finished['xid']==xid and returned['pid']==finished['pid']==pid
        assert returned['error']==('<nil>' if direction=='commit' else 'owned original Go TCC rollback decision')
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
            if kind==1:assert origin=='client' and request['name']=='go-tcc-'+direction and request['timeout']==60000
            elif kind==11:
                assert origin=='client' and request['branch_type']==1 and request['resource']==phase['resource'] and request['locks']=='' and json.loads(request['application_data'])==dict(actionContext={k:v for k,v in contexts[xid].items() if k!='receipt'}) and response['branch_id']==branch
            elif kind==13:assert origin=='client' and request['branch_type']==1 and request['branch_id']==branch and request['status']==1 and request['resource']=='' and request['application_data']==application_data[xid]
            elif kind in [3,5]:
                assert origin=='server' and kind==(3 if direction=='commit' else 5) and request['branch_type']==1 and request['resource']==phase['resource'] and request['application_data']==application_data[xid]
                assert request['branch_id']==response['branch_id']==branch and response['xid']==xid and response['status']==(5 if direction=='commit' else 8)
            elif kind in [7,9,15]:
                assert origin=='client' and kind in ([7,15] if direction=='commit' else [9,15]) and response['status']==(9 if direction=='commit' else 11)
            else:raise AssertionError('unexpected TCC native kind '+str(kind))
            counts[direction].append(kind);pairs.append(dict(origin=origin,request_id=id_,request=request,response=response))
    assert sorted(registrations)==[101,103]
    assert sorted(counts['commit'])==[1,3,7,11,13,15] and sorted(counts['rollback'])==[1,5,9,11,13,15]
    assert 'connections=1\n' in (wire/'bridge.txt').read_text()
    events=[]
    for line in (out/'mysql-query-audit.stdout').read_text().splitlines():
        thread,kind,raw=line.split('\t')
        if kind!='Prepare':events.append((int(thread),bytes.fromhex(raw).strip()))
    active={};transactions=[]
    for i,(thread,statement) in enumerate(events):
        upper=statement.upper()
        if upper==b'BEGIN' or upper.startswith(b'START TRANSACTION'):assert thread not in active;active[thread]=[(i,statement)]
        elif upper in [b'COMMIT',b'ROLLBACK']:
            tx=active.pop(thread,None)
            if tx and upper==b'COMMIT':transactions.append((thread,tx,i))
        elif thread in active:active[thread].append((i,statement))
    sql_proof=[];matched_journals=set()
    for direction,phase in phases.items():
        for local_phase in ['try','confirm' if direction=='commit' else 'cancel']:
            xid=phase['xid'];bid=branches[direction];id_=phase['id'];delta={'try':-7,'confirm':0,'cancel':7}[local_phase]
            journal=("INSERT INTO tcc_actions(xid,branch_id,phase,order_id,amount_delta) VALUES('"+xid+"',"+str(bid)+",'"+local_phase+"',"+str(id_)+","+str(delta)+")").encode()
            matches=[(thread,tx,end) for thread,tx,end in transactions if any(statement==journal for _,statement in tx)];assert len(matches)==1
            thread,tx,end=matches[0];journal_events=[i for i,statement in tx if statement==journal];assert len(journal_events)==1
            assert sum(statement==journal for _,statement in events)==1;matched_journals.add(journal)
            normalized=[(i,re.sub(rb'\s+',b' ',statement.strip()).lower()) for i,statement in tx]
            if local_phase=='try':
                fence_events=[i for i,statement in normalized if statement.startswith(b'insert into tcc_fence_log ') and ("values ( '"+xid+"',"+str(bid)+",'go-tcc-order-action',1,").encode() in statement]
            else:
                expected_status=2 if local_phase=='confirm' else 3
                fence_events=[i for i,statement in normalized if statement.startswith(('update tcc_fence_log set status = '+str(expected_status)+',').encode()) and ("where xid = '"+xid+"' and branch_id = "+str(bid)+" and status = 1").encode() in statement]
                reads=[i for i,statement in normalized if statement.startswith(b'select xid, branch_id, action_name, status, gmt_create, gmt_modified from tcc_fence_log ') and ("where xid = '"+xid+"' and branch_id = "+str(bid)+" for update").encode() in statement]
                assert len(reads)==1 and len(fence_events)==1 and tx[0][0]<reads[0]<fence_events[0]
            assert len(fence_events)==1 and tx[0][0]<fence_events[0]<journal_events[0]<end
            updates=[(i,statement) for i,statement in tx if statement.startswith(b'UPDATE orders ')]
            if delta:
                assert len(updates)==1 and updates[0][1]==('UPDATE orders SET amount=amount+'+str(delta)+' WHERE id='+str(id_)).encode() and journal_events[0]<updates[0][0]<end
            else:assert not updates
            sql_proof.append(dict(direction=direction,phase=local_phase,thread_id=thread,begin_event=tx[0][0],fence_event=fence_events[0],journal_event=journal_events[0],commit_event=end))
    assert sum(statement.startswith(b'INSERT INTO tcc_actions') for _,statement in events)==len(matched_journals)==4
    assert sum(statement.startswith(b'UPDATE orders ') for _,statement in events)==3
    normalized=[re.sub(rb'\s+',b' ',statement.strip()).lower() for _,statement in events]
    assert sum(s.startswith(b'insert into tcc_fence_log ') for s in normalized)==2
    assert sum(s.startswith(b'update tcc_fence_log ') for s in normalized)==2
    assert not any(s.startswith(b'delete from tcc_fence_log ') for s in normalized)
    assert not any(statement.upper().startswith((b'XA ',b'INSERT INTO UNDO_LOG',b'DELETE FROM UNDO_LOG')) for _,statement in events)
    report=dict(status='GO_TCC_NATIVE_WIRE_FENCE_AND_MYSQL_VERIFIED',pid=pid,branches=branches,application_data=application_data,states=states,pairs=pairs,sql=sql_proof,whole_plan_complete=False,
        verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (out/'wire-sql-verification.json').write_bytes((json.dumps(report,indent=2)+'\n').encode());return report
