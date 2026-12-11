"""Independently verify native Go AT frames, original Undo and physical SQL transactions."""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import parse_qsl
from java250_rm_wire_verify import frame, rows, unhex


def sql_transactions(output, phases):
    events=[]
    for line in (output/'mysql-query-audit.stdout').read_text(encoding='utf-8').splitlines():
        thread,kind,sql_hex=line.split('\t')
        events.append((int(thread),kind,bytes.fromhex(sql_hex)))
    active={};found={};compensations=[]
    for index,(thread,kind,sql) in enumerate(events):
        if kind=='Prepare':continue
        statement=sql.strip();upper=statement.upper()
        if upper in [b'BEGIN',b'START TRANSACTION']:
            assert thread not in active;active[thread]=[(index,statement)]
        elif upper==b'ROLLBACK':
            active.pop(thread,None)
        elif upper==b'COMMIT':
            transaction=active.pop(thread,None)
            if transaction:
                for direction,phase in phases.items():
                    expected=('UPDATE orders SET amount=amount-7 WHERE id='+str(phase['id'])).encode()
                    updates=[row for row in transaction if row[1]==expected]
                    undos=[row for row in transaction if row[1].upper().startswith(b'INSERT INTO UNDO_LOG(') and phase['xid'].encode() in row[1]]
                    if updates or undos:
                        assert len(updates)==len(undos)==1 and direction not in found
                        assert transaction[0][0]<updates[0][0]<undos[0][0]<index
                        found[direction]=dict(thread_id=thread,begin_event=transaction[0][0],update_event=updates[0][0],undo_event=undos[0][0],commit_event=index)
                reverse=[row for row in transaction if re.fullmatch(rb'UPDATE `business`\.`orders` SET amount = 200\s+WHERE id = 2',row[1])]
                if reverse:compensations.append(dict(thread_id=thread,update_event=reverse[0][0],commit_event=index))
        elif thread in active:
            active[thread].append((index,statement))
    assert set(found)=={'commit','rollback'}
    assert found['commit']['thread_id']==found['rollback']['thread_id'], 'original AT pool must actually reuse its physical connection'
    assert found['commit']['commit_event']<found['rollback']['begin_event']
    assert len(compensations)==1 and compensations[0]['update_event']>found['rollback']['commit_event']
    return dict(local_transactions=found,reverse_update=compensations[0])


def verify(directory):
    output=Path(directory);actor=output/'actor'
    phases={direction:json.loads((actor/(direction+'-phase-one.json')).read_bytes()) for direction in ['commit','rollback']}
    by_xid={phase['xid']:phase for phase in phases.values()}
    assert len(by_xid)==2 and len({p['branch_id'] for p in phases.values()})==2
    business_expected={1:100,2:200};states=[]
    for direction in ['commit','rollback']:
        phase=phases[direction];xid=phase['xid'];branch=phase['branch_id'];identifier=phase['id']
        assert identifier==(1 if direction=='commit' else 2) and phase['direction']==direction
        assert phase['initial']==business_expected[identifier] and phase['after']==phase['initial']-7
        for stage in ['phase-one','final']:
            label=direction+'-'+stage;globals_=rows(output/(label+'-globals.stdout'))
            assert len(globals_)==(1 if direction=='commit' else 2)
            revisions={}
            for transaction,status,revision,xid_hex,payload_hex,checksum_hex in globals_:
                identity=unhex(xid_hex);payload=bytes.fromhex(payload_hex);body=json.loads(payload)
                assert identity in by_xid and identity not in revisions
                assert hashlib.sha256(payload).hexdigest()==checksum_hex.lower()
                assert body['xid']==identity and body['transaction_id']==int(transaction) and body['status']==int(status)
                assert body['application_id']=='go-sdk' and body['transaction_service_group']=='go_interop'
                assert body['transaction_name']=='go-at-'+by_xid[identity]['direction'] and body['timeout']==60000
                if identity==xid:
                    assert int(status)==(1 if stage=='phase-one' else (9 if direction=='commit' else 11))
                    assert int(revision)==(3 if stage=='phase-one' else 7)
                else:assert int(status)==9 and int(revision)==7
                revisions[identity]=int(revision)
            receipts=rows(output/(label+'-receipts.stdout'))
            assert len(receipts)==sum(revisions.values())
            for identity,revision in revisions.items():
                group=[r for r in receipts if unhex(r[1])==identity]
                assert sorted(int(r[3]) for r in group)==list(range(1,revision+1))
                assert len({r[0] for r in group})==revision and all(len(bytes.fromhex(r[2]))==32 for r in group)
            branches=rows(output/(label+'-branches.stdout'));locks=rows(output/(label+'-locks.stdout'));claims=rows(output/(label+'-claims.stdout'))
            business=rows(output/(label+'-business.stdout'));values={int(r[0]):int(r[1]) for r in business if len(r)==2};undo=[r for r in business if len(r)==5]
            if stage=='phase-one':
                assert len(branches)==len(locks)==len(claims)==len(undo)==1
                branch_row=branches[0];payload=bytes.fromhex(branch_row[2]);body=json.loads(payload)
                assert hashlib.sha256(payload).hexdigest()==branch_row[3].lower()
                assert int(branch_row[0])==body['branch_id']==branch and unhex(branch_row[1])==body['xid']==xid
                assert body['branch_type']==0 and body['status']==2 and body['client_id']=='go-shared-instance'
                assert body['resource_id']==phase['resource'] and body['lock_key']=='ORDERS:'+str(identifier)+';' and body['application_data'] is None
                assert unhex(locks[0][1])==phase['resource'] and unhex(locks[0][2])=='ORDERS' and unhex(locks[0][3])==str(identifier) and unhex(locks[0][4])==xid
                assert claims[0][0]==locks[0][0] and int(claims[0][1])==branch and unhex(claims[0][2])==xid
                original=bytes.fromhex(undo[0][3]);assert original==bytes.fromhex(phase['undo_hex'])
                assert hashlib.sha256(original).hexdigest()==phase['undo_sha256']
                assert int(undo[0][0])==branch and unhex(undo[0][1])==xid and undo[0][4]=='0'
                assert unhex(undo[0][2])==phase['undo_context']
                context_pairs=parse_qsl(phase['undo_context'],strict_parsing=True)
                assert len(context_pairs)==2 and dict(context_pairs)==dict(serializerKey='json',compressorTypeKey='None')
                document=json.loads(original);assert document['xid']==xid and document['branchId']==branch
                logs=document['sqlUndoLogs'];assert isinstance(logs,list) and len(logs)==1
                log=logs[0];assert log['tableName']=='orders' and log['sqlType']=='UPDATE'
                expected_key=dict(dbName='business',schema='',tableName='orders');assert log['tableMetaKey']==expected_key
                for image_name,amount in [('beforeImage',phase['initial']),('afterImage',phase['after'])]:
                    image=log[image_name];assert image['tableName']=='orders' and image['sqlType']=='UPDATE' and image['tableMetaKey']==expected_key
                    assert len(image['rows'])==1;fields=image['rows'][0]['fields'];assert len(fields)==2
                    columns={field['name']:field for field in fields};assert set(columns)=={'id','amount'}
                    assert columns['id']==dict(keyType='PRIMARY_KEY',name='id',type=-5,value=identifier)
                    assert columns['amount']==dict(keyType='NULL',name='amount',type=4,value=amount)
                business_expected[identifier]-=7
            else:
                assert not branches and not locks and not claims and not undo
                if direction=='rollback':business_expected[identifier]+=7
                finished=json.loads((actor/(direction+'-finished.json')).read_bytes())
                assert finished['xid']==xid and finished['status']==(9 if direction=='commit' else 11)
                assert finished['final']==business_expected[identifier] and finished['undo_remaining']==0
            assert values==business_expected
            states.append(dict(direction=direction,stage=stage,global_revisions=revisions,business_values=values,undo_records=len(undo),branch_records=len(branches)))
    requests={'client':{},'server':{}};replies={'client':{},'server':{}};heartbeats={'client':set(),'server':set()};heartbeat_replies={'client':set(),'server':set()}
    for path in sorted((output/'bridge/wire').glob('*.bin')):
        connection,origin,_=path.stem.split('-');value=frame(path);key=(int(connection),value['id']);opposite='server' if origin=='client' else 'client'
        if value['envelope']==3:
            assert key not in heartbeats[origin];heartbeats[origin].add(key);continue
        if value['envelope']==4:
            assert key not in heartbeat_replies[opposite];heartbeat_replies[opposite].add(key);continue
        target=replies[opposite] if value['envelope']==1 else requests[origin]
        assert value['envelope'] in (0,1,2) and key not in target;target[key]=value
    pairs=[];registrations=[]
    for origin in ['client','server']:
        assert requests[origin].keys()==replies[origin].keys()
        assert heartbeat_replies[origin]<=heartbeats[origin]
        for key,request in requests[origin].items():
            reply=replies[origin][key];kind=request['kind'];assert reply['kind']==kind+1
            if kind in (101,103):
                assert origin=='client' and request['application']=='go-sdk' and request['group']=='go_interop'
                assert request['version']==('1.1.0' if kind==101 else '1.5.2') and request['envelope']==(2 if kind==101 else 0)
                if kind==103:assert request['resource']==phases['commit']['resource']
                registrations.append((kind,key));continue
            assert request['envelope']==0
            if kind==1:
                phase=by_xid[reply['xid']];assert request['name']=='go-at-'+phase['direction'] and request['timeout']==60000
            else:phase=by_xid[request['xid']]
            if kind in (3,5,11,13):assert request['branch_type']==0
            if kind==11:
                assert request['resource']==phase['resource'] and request['locks']=='ORDERS:'+str(phase['id'])+';'
                assert request['application_data']=='' and reply['branch_id']==phase['branch_id']
            elif kind==13:
                assert request['branch_id']==phase['branch_id'] and request['status']==2 and request['resource']==request['application_data']==''
            elif kind in (3,5):
                assert origin=='server' and request['branch_id']==reply['branch_id']==phase['branch_id']
                assert request['resource']==phase['resource'] and request['application_data']==''
                assert reply['xid']==request['xid'] and reply['status']==(5 if kind==3 else 8)
                assert phase['direction']==('commit' if kind==3 else 'rollback')
            elif kind in (7,9,15):assert reply['status']==(9 if phase['direction']=='commit' else 11)
            pairs.append(dict(origin=origin,connection=key[0],request_id=key[1],request=request,response=reply))
    assert sorted(k for k,_ in registrations)==[101,103] and len({key[0] for _,key in registrations})==1
    assert len(pairs)==12 and sorted(p['request']['kind'] for p in pairs)==[1,1,3,5,7,9,11,11,13,13,15,15]
    assert 'field_translation=false' in (output/'bridge/wire/bridge.txt').read_text()
    transactions=sql_transactions(output,phases)
    report=dict(status='ORIGINAL_GO_RM_AT_WIRE_SQL_VERIFIED',states=states,original_tm_rm_calls=10,actual_callbacks=2,
        observed_success_reports=2,local_sql_transactions=transactions,receipts=14,go_full_sdk_complete=False,whole_plan_complete=False,
        verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),pairs=pairs)
    (output/'wire-sql-verification.json').write_bytes((json.dumps(report,indent=2)+'\n').encode());return report
