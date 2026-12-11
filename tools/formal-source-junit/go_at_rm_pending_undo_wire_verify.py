"""Verify fresh RM consumes persisted active Undo and compensates once after process loss."""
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
    active={};found={};compensations=[];fences=[];deletes=[];undo_reads=[]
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
                    undos=[row for row in transaction if row[1].upper().startswith(b'INSERT INTO UNDO_LOG(') and phase['xid'].encode() in row[1] and re.search(rb',\s*0,\s*now\(6\),\s*now\(6\)\)$',row[1],re.I)]
                    if updates or undos:
                        assert len(updates)==len(undos)==1 and direction not in found
                        assert transaction[0][0]<updates[0][0]<undos[0][0]<index
                        found[direction]=dict(thread_id=thread,begin_event=transaction[0][0],update_event=updates[0][0],undo_event=undos[0][0],commit_event=index)
                for event,statement in transaction:
                    if statement.upper().startswith(b'INSERT INTO UNDO_LOG(') and re.search(rb',\s*1,\s*now\(6\),\s*now\(6\)\)$',statement,re.I):
                        assert phases['rollback']['xid'].encode() in statement
                        assert b"'{}'" in statement
                        fences.append(dict(thread_id=thread,insert_event=event,commit_event=index))
                    if statement.upper().startswith(b'DELETE FROM UNDO_LOG ') and phases['rollback']['xid'].encode() in statement:
                        deletes.append(dict(thread_id=thread,delete_event=event,commit_event=index))
                expected_read=("SELECT `branch_id`,`xid`,`context`,`rollback_info`,`log_status` FROM undo_log WHERE branch_id = "+str(phases['rollback']['branch_id'])+" AND xid = '"+phases['rollback']['xid']+"' FOR UPDATE").encode()
                for event,statement in transaction:
                    if statement==expected_read:undo_reads.append(dict(thread_id=thread,read_event=event,commit_event=index))
                reverse=[row for row in transaction if re.fullmatch(rb'UPDATE `business`\.`orders` SET amount = 200\s+WHERE id = 2',row[1])]
                if reverse:compensations.append(dict(thread_id=thread,update_event=reverse[0][0],commit_event=index))
        elif thread in active:
            active[thread].append((index,statement))
    assert set(found)=={'commit','rollback'}
    # 按实际执行事件计数，不能只统计包含补偿的事务数。
    executed=[sql.strip() for _,kind,sql in events if kind!='Prepare']
    assert sum(bool(re.fullmatch(rb'UPDATE `business`\.`orders` SET amount = 200\s+WHERE id = 2',sql)) for sql in executed)==1
    for phase in phases.values():
        expected=('UPDATE orders SET amount=amount-7 WHERE id='+str(phase['id'])).encode()
        assert executed.count(expected)==1
    inserts=[sql for sql in executed if sql.upper().startswith(b'INSERT INTO UNDO_LOG(')]
    assert len(inserts)==2
    assert sum(bool(re.search(rb',\s*0,\s*now\(6\),\s*now\(6\)\)$',sql,re.I)) for sql in inserts)==2
    assert sum(bool(re.search(rb',\s*1,\s*now\(6\),\s*now\(6\)\)$',sql,re.I)) for sql in inserts)==0
    assert found['commit']['thread_id']!=found['rollback']['thread_id'], 'different original prepare processes must use different MySQL sessions'
    assert found['commit']['commit_event']<found['rollback']['begin_event']
    assert len(compensations)==1 and compensations[0]['update_event']>found['rollback']['commit_event']
    assert not fences and len(deletes)==len(undo_reads)==1
    assert undo_reads[0]['thread_id']==compensations[0]['thread_id']==deletes[0]['thread_id']
    assert undo_reads[0]['thread_id']!=found['rollback']['thread_id']
    assert undo_reads[0]['read_event']<compensations[0]['update_event']<deletes[0]['delete_event']<deletes[0]['commit_event']==undo_reads[0]['commit_event']==compensations[0]['commit_event']
    return dict(local_transactions=found,locked_undo_read=undo_reads[0],reverse_update=compensations[0],rollback_undo_delete=deletes[0],global_finished_inserts=0)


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
        for stage in ['phase-one','request-held','crashed','recovered','final']:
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
                    if stage=='phase-one':assert int(status)==1 and int(revision)==3
                    elif stage in ['request-held','crashed']:
                        # RM 退出可先于 TC SIGKILL 被感知并持久化可重试状态。
                        assert int(status) in ([2,3] if direction=='commit' else [4,5]) and int(revision)>=4
                    else:assert int(status)==(9 if direction=='commit' else 11) and int(revision)>=7
                else:assert int(status)==9 and int(revision)>=7
                revisions[identity]=int(revision)
            receipts=rows(output/(label+'-receipts.stdout'))
            assert len(receipts)==sum(revisions.values())
            for identity,revision in revisions.items():
                group=[r for r in receipts if unhex(r[1])==identity]
                assert sorted(int(r[3]) for r in group)==list(range(1,revision+1))
                assert len({r[0] for r in group})==revision and all(len(bytes.fromhex(r[2]))==32 for r in group)
            branches=rows(output/(label+'-branches.stdout'));locks=rows(output/(label+'-locks.stdout'));claims=rows(output/(label+'-claims.stdout'))
            business=rows(output/(label+'-business.stdout'));values={int(r[0]):int(r[1]) for r in business if len(r)==2};undo=[r for r in business if len(r)==5]
            if stage in ['phase-one','request-held','crashed']:
                assert len(branches)==len(locks)==len(claims)==len(undo)==1
                branch_row=branches[0];payload=bytes.fromhex(branch_row[2]);body=json.loads(payload)
                assert hashlib.sha256(payload).hexdigest()==branch_row[3].lower()
                assert int(branch_row[0])==body['branch_id']==branch and unhex(branch_row[1])==body['xid']==xid
                assert body['branch_type']==0 and body['client_id']=='go-shared-instance'
                assert body['status'] in ([2] if stage=='phase-one' else [2,6] if direction=='commit' else [2,9])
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
                if stage=='phase-one':business_expected[identifier]-=7
            else:
                assert not branches and not locks and not claims and not undo
                if direction=='rollback' and stage=='recovered':business_expected[identifier]+=7
                finished=json.loads((actor/(direction+'-finished.json')).read_bytes())
                assert finished['xid']==xid and finished['status']==(9 if direction=='commit' else 11)
                assert finished['final']==business_expected[identifier] and finished['undo_remaining']==0
            assert values==business_expected
            states.append(dict(direction=direction,stage=stage,global_revisions=revisions,business_values=values,undo_records=len(undo),branch_records=len(branches)))
    wire=output/'bridge/wire'; delivered=wire/'delivered'
    frames={}; pairs=[]; registrations=[]; requests={'client':{},'server':{}}; replies={'client':{},'server':{}}
    for path in wire.glob('*.bin'):
        connection,origin,_=path.stem.split('-'); connection=int(connection); value=frame(path)
        frames[path.name]=(connection,origin,value)
        if value['envelope'] in [3,4]:continue
        key=(connection,value['id']); opposite='server' if origin=='client' else 'client'
        target=replies[opposite] if value['envelope']==1 else requests[origin]
        assert key not in target and value['envelope'] in [0,1,2]
        target[key]=(path.name,value)
    held={}; old_connections=[]; new_connections=[]
    for direction in ['commit','rollback']:
        phase=phases[direction]; gate=json.loads((wire/'fault'/(direction+'-hit.json')).read_bytes())
        aborted=json.loads((wire/'fault'/(direction+'-aborted.json')).read_bytes())
        assert gate['action']=='held-before-write' and aborted['action']=='dropped-without-write'
        assert aborted['frame']==gate['frame'] and not (delivered/gate['frame']).exists()
        connection,origin,value=frames[gate['frame']]
        assert origin=='server' and value['envelope']==0 and value['kind']==(3 if direction=='commit' else 5)
        assert value['xid']==phase['xid'] and value['branch_id']==phase['branch_id'] and value['resource']==phase['resource']
        assert value['id']==gate['request_id'] and connection==gate['connection'] and gate['kind']==value['kind']
        key=(connection,value['id']);assert key not in replies['server']
        held[key]=direction;old_connections.append(connection)
    missing=[]
    for origin in ['client','server']:
        assert replies[origin].keys()<=requests[origin].keys()
        for key,(name,request) in requests[origin].items():
            kind=request['kind']
            if key not in replies[origin]:
                if origin=='server':assert key in held
                else:
                    assert kind in [7,9] and request['xid'] in by_xid
                    assert (delivered/name).read_bytes()==(wire/name).read_bytes()
                    missing.append((key,kind))
                continue
            reply_name,reply=replies[origin][key];assert reply['kind']==kind+1
            assert (delivered/name).read_bytes()==(wire/name).read_bytes()
            assert (delivered/reply_name).read_bytes()==(wire/reply_name).read_bytes()
            if kind in [101,103]:
                assert origin=='client' and request['application']=='go-sdk' and request['group']=='go_interop'
                assert request['version']==('1.1.0' if kind==101 else '1.5.2') and request['envelope']==(2 if kind==101 else 0)
                if kind==103:assert request['resource']==phases['commit']['resource']
                registrations.append((kind,key));continue
            assert request['envelope']==0
            phase=by_xid[reply['xid']] if kind==1 else by_xid[request['xid']]
            if kind==1:assert request['name']=='go-at-'+phase['direction'] and request['timeout']==60000
            if kind in [3,5,11,13]:assert request['branch_type']==0
            if kind==11:
                assert request['resource']==phase['resource'] and request['locks']=='ORDERS:'+str(phase['id'])+';'
                assert request['application_data']=='' and reply['branch_id']==phase['branch_id']
            elif kind==13:
                assert request['branch_id']==phase['branch_id'] and request['status']==2 and request['resource']==request['application_data']==''
            elif kind in [3,5]:
                assert origin=='server' and request['branch_id']==reply['branch_id']==phase['branch_id']
                assert request['resource']==phase['resource'] and request['application_data']==''
                assert reply['xid']==request['xid'] and reply['status']==(5 if kind==3 else 8)
                assert phase['direction']==('commit' if kind==3 else 'rollback')
                old=old_connections[0 if kind==3 else 1];assert key[0]>old
                new_connections.append(key[0])
            elif kind==15:assert reply['status']==(9 if phase['direction']=='commit' else 11)
            else:assert kind in [1,11,13]
            pairs.append(dict(origin=origin,connection=key[0],request_id=key[1],request=request,response=reply))
    assert len(missing)==2 and sorted(kind for _,kind in missing)==[7,9]
    assert len(pairs)==10 and sorted(p['request']['kind'] for p in pairs)==[1,1,3,5,11,11,13,13,15,15]
    registered={key[0] for _,key in registrations}
    assert len(registered)==4 and len(registrations)==8
    assert set(old_connections+new_connections)==registered
    for connection in registered:
        assert sorted(kind for kind,key in registrations if key[0]==connection)==[101,103]
        tm=[key[1] for kind,key in registrations if key[0]==connection and kind==101][0]
        rm=[key[1] for kind,key in registrations if key[0]==connection and kind==103][0]
        assert tm<rm
    bridge=dict(line.split('=',1) for line in (wire/'bridge.txt').read_text().splitlines())
    assert bridge['field_translation']=='false' and 3<=int(bridge['connections'])<=80
    for direction in ['commit','rollback']:
        schedule=rows(output/(direction+'-schedule.stdout'))
        assert len(schedule)==(1 if direction=='commit' else 2)
        for xid,kind,state,attempts,next_ms,revision in schedule:
            assert unhex(xid) in by_xid and kind=='1' and state=='2' and 1<=int(attempts)<=20 and int(revision)>=7
    processes=json.loads((output/'sdk-processes.json').read_bytes())
    assert len(processes)==4 and len({p['pid'] for p in processes})==4
    assert {(p['direction'],p['mode']) for p in processes}=={(d,m) for d in ['commit','rollback'] for m in ['prepare','recover']}
    assigned=set();mapping=[]
    for process in processes:
        label=process['label'];direction=process['direction'];mode=process['mode']
        assert label=='go-'+mode+'-'+direction
        registration=json.loads((output/(label+'-102.json')).read_bytes())
        resources=json.loads((output/(label+'-104.json')).read_bytes())
        assert registration['sdk_pid']==resources['sdk_pid']==process['pid']
        connection=int(registration['response_files'][0].split('-')[0])
        assert int(resources['response_files'][0].split('-')[0])==connection and connection in registered
        assert connection not in assigned;assigned.add(connection)
        for record,kind in [(registration,102),(resources,104)]:
            assert len(record['response_files'])==1
            actual_connection,origin,value=frames[record['response_files'][0]]
            assert actual_connection==connection and origin=='server' and value['kind']==kind and value['envelope']==1
        kinds=[request['kind'] for (conn,_),(_,request) in requests['client'].items() if conn==connection]
        expected=[101,103,15] if mode=='recover' else [101,103,1,11,13,7 if direction=='commit' else 9]
        assert sorted(kinds)==sorted(expected), 'new RM may only register resources and query original global status'
        phase=phases[direction]
        for (conn,identifier),(_,request) in requests['client'].items():
            if conn!=connection or request['kind'] in [101,103]:continue
            if request['kind']==1:assert replies['client'][(conn,identifier)][1]['xid']==phase['xid']
            else:assert request['xid']==phase['xid']
        callbacks=[request for (conn,_),(_,request) in requests['server'].items() if conn==connection]
        assert len(callbacks)==1
        callback,=callbacks
        assert callback['kind']==(3 if direction=='commit' else 5) and callback['xid']==phase['xid'] and callback['branch_id']==phase['branch_id']
        mapping.append(dict(label=label,pid=process['pid'],connection=connection,xid=phase['xid'],branch_id=phase['branch_id']))
        if mode=='recover':
            finished=json.loads((actor/(direction+'-finished.json')).read_bytes())
            assert finished['pid']==process['pid'] and finished['mode']=='recover'
    assert assigned==registered
    transactions=sql_transactions(output,phases)
    report=dict(status='GO_AT_RM_PENDING_UNDO_WIRE_SQL_VERIFIED',states=states,pairs=pairs,
        terminated_original_end_callers=2,held_requests=2,captured_callback_requests=4,actual_callbacks=2,fresh_registered_channels=4,process_connection_mapping=mapping,
        bridge_connections=int(bridge['connections']),local_sql_transactions=transactions,
        verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),whole_plan_complete=False)
    (output/'wire-sql-verification.json').write_bytes((json.dumps(report,indent=2)+'\n').encode())
    return report
