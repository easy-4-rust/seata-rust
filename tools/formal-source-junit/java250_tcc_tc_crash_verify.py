"""Decode original Java TCC frames and independently verify prepared/final MySQL state."""
import hashlib
import json
from pathlib import Path
import re
from java250_rm_wire_verify import frame, rows, unhex
def snapshot(output,label,commands):
    groups={k:[] for k in ['globals','branches','locks','claims','receipts','business','schedule']}
    for line in (output/(label+'-snapshot.stdout')).read_bytes().splitlines():
        key,value=line.split(b'\t',1);groups[key.decode()].append(value)
    for key,values in groups.items():assert (output/(label+'-'+key+'.stdout')).read_bytes()==b''.join(v+b'\n' for v in values)
    query=commands[label+'-snapshot']['argv'][-1]
    assert query.startswith('SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ; START TRANSACTION WITH CONSISTENT SNAPSHOT; ') and query.endswith('; COMMIT')
    assert query.count('START TRANSACTION')==query.count('; COMMIT')==1 and all("SELECT '"+k+"'," in query for k in groups)



def load(path):
    return json.loads(path.read_bytes())


def verify(directory):
    out=Path(directory);actor=out/'actor';commands={r['label']:r for r in load(out/'commands.json')}
    phases={d:load(actor/(d+'-phase-one.json')) for d in ['commit','rollback']}
    assert len({p['xid'] for p in phases.values()})==2
    pid=phases['commit']['pid'];branches={};states=[];by_xid={p['xid']:d for d,p in phases.items()}
    expected={1:100,2:200};completed_revisions={};pending_revisions={};task_attempts={};application_data={};contexts={p['xid']:p['action_context'] for p in phases.values()}
    for direction in ['commit','rollback']:
        phase=phases[direction];xid=phase['xid'];id_=1 if direction=='commit' else 2
        assert phase['pid']==pid and phase['direction']==direction and phase['id']==id_ and phase['initial']==id_*100
        for stage in ['prepared','response-lost','tc-stopped','retry-pending','final']:
            label=direction+'-'+stage;snapshot(out,label,commands)
            assert 'FROM business.undo_log ORDER BY branch_id' in commands[label+'-snapshot']['argv'][-1]
            globals_=rows(out/(label+'-globals.stdout'));assert len(globals_)==(1 if direction=='commit' else 2)
            revisions={}
            for transaction,status,revision,xid_hex,payload_hex,checksum in globals_:
                body=json.loads(bytes.fromhex(payload_hex));identity=unhex(xid_hex)
                assert identity in by_xid and identity not in revisions and body['xid']==identity
                assert hashlib.sha256(bytes.fromhex(payload_hex)).hexdigest()==checksum.lower()
                assert body['transaction_id']==int(transaction) and body['status']==int(status)
                assert body['application_id']=='java-sdk' and body['transaction_service_group']=='interop'
                assert body['transaction_name']=='java-tcc-'+by_xid[identity] and body['timeout']==60000
                if identity==xid:
                    if stage in ['prepared','response-lost','tc-stopped']:
                        assert int(status)==(1 if stage=='prepared' else 2 if direction=='commit' else 4) and int(revision)==(3 if stage=='prepared' else 4)
                    elif stage=='retry-pending':
                        assert int(status) in ([2,3] if direction=='commit' else [4,5]) and int(revision)>=4
                        pending_revisions[xid]=int(revision)
                    else:
                        assert int(status)==(9 if direction=='commit' else 11) and int(revision)==pending_revisions[xid]+3
                        completed_revisions[xid]=int(revision)
                else:assert int(status)==9 and int(revision)==completed_revisions[identity]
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
            if stage!='final':
                row,=branch_rows;body=json.loads(bytes.fromhex(row[2]));branch=int(row[0]);branches[direction]=branch
                assert hashlib.sha256(bytes.fromhex(row[2])).hexdigest()==row[3].lower()
                assert body['branch_id']==branch==phase['branch_id'] and body['xid']==unhex(row[1])==xid and body['branch_type']==1 and body['status']==((6 if direction=='commit' else 9) if stage=='retry-pending' and pending_revisions[xid]>4 else 1)
                assert body['resource_id']==phase['resource'] and body['client_id']=='java-rm-instance'
                assert body['lock_key'] is None and json.loads(body['application_data'])==dict(actionContext=contexts[xid])
                if xid in application_data:assert application_data[xid]==body['application_data']
                application_data[xid]=body['application_data']
            else:assert not branch_rows
            schedule=rows(out/(label+'-schedule.stdout'));assert len(schedule)==len(revisions)
            for identity,rev in revisions.items():
                task,=[r for r in schedule if unhex(r[0])==identity]
                current=identity==xid
                expected_kind=0 if current and stage=='prepared' else 1
                expected_state=0 if current and stage!='final' else 2
                assert tuple(map(int,task[1:3]))==(expected_kind,expected_state) and int(task[5])==rev
                if current and stage in ['prepared','response-lost','tc-stopped']:assert int(task[3])==0
                elif current and stage=='retry-pending':assert int(task[3])>=1;task_attempts[xid]=int(task[3])
                else:assert int(task[3])==task_attempts[identity]
                assert int(task[4])>0 if int(task[3]) else int(task[4])>=0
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
                assert fence==['fence',identity.encode().hex().upper(),str(bid),'java-tcc-order-action'.encode().hex().upper(),str(expected_status)]
                records=[r for r in actions if unhex(r[1])==identity];wanted_phases={'try'} if expected_status==1 else {'try','confirm' if observed_direction=='commit' else 'cancel'}
                assert {r[3] for r in records}==wanted_phases and len(records)==len(wanted_phases)
                for r in records:assert int(r[2])==bid and int(r[4])==observed_phase['id'] and int(r[5])==({'try':-7,'confirm':0,'cancel':7}[r[3]])
            assert len(actions)==sum(1 if unhex(r[1])==xid and stage=='prepared' else 2 for r in fences)
        for group in ['globals','branches','locks','claims','receipts','business','schedule']:assert (out/(direction+'-response-lost-'+group+'.stdout')).read_bytes()==(out/(direction+'-tc-stopped-'+group+'.stdout')).read_bytes()
        branch=branches[direction];context=contexts[xid]
        assert branch==phase['branch_id'] and phase['resource']=='java-tcc-order-action'
        assert set(context)=={'id','amount','direction','marker','receipt','action-start-time','actionName','host-name','sys::commit','sys::prepare','sys::rollback','useTCCFence'}
        assert context['id']==id_ and context['amount']==7 and context['direction']==direction and context['marker']=='原始JavaTCC参数' and context['receipt']=='原始JavaTCC回执'
        assert context['actionName']==phase['resource'] and context['sys::commit']=='confirm' and context['sys::prepare']=='tryOrder' and context['sys::rollback']=='cancel' and context['useTCCFence'] is True
        assert isinstance(context['action-start-time'],int) and context['action-start-time']>0 and context['host-name']
        for local_phase in ['try','confirm' if direction=='commit' else 'cancel']:
            assert load(actor/(direction+'-'+local_phase+'-context.json'))==dict(xid=xid,branch_id=branch,action_name=phase['resource'],action_context=context,pid=pid)
        finished=load(actor/(direction+'-finished.json'))
        assert finished==dict(phase,final=93 if direction=='commit' else 200,undo_remaining=0,global_status='Committed' if direction=='commit' else 'Rollbacked')
        if direction=='commit':expected[1]=93
    assert len(set(branches.values()))==2
    crashes=[];previous=load(out/'tc-generation-0.json')['container']
    cleanup=load(out/'cleanup.json')
    for index,direction in enumerate(['commit','rollback'],1):
        record=load(out/(direction+'-tc-crash.json'));before,stopped,after=(record[k] for k in ['before','stopped','after'])
        assert record['signal']=='KILL' and record['exit_code']==137 and record['generation']==index and record['java_pid']==pid
        assert before==load(out/(direction+'-pre-kill-state.stdout'))[0] and stopped==load(out/(direction+'-tc-killed-state.stdout'))[0] and after==load(out/(direction+'-post-restart-state.stdout'))[0]
        assert before['Id']==stopped['Id']==after['Id']==previous['Id'] and before['State']['Pid']==previous['State']['Pid']>0
        assert before['State']['Running'] and not stopped['State']['Running'] and stopped['State']['ExitCode']==137 and stopped['State']['Pid']==0
        assert after['State']['Running'] and after['State']['Pid']>0 and after['State']['Pid']!=before['State']['Pid']
        assert all(c['Image']=='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b' and c['Config']['Labels']['seata.java250-tcc-tc-crash.owner']==cleanup['owner'] for c in [before,stopped,after])
        assert commands[direction+'-tc-sigkill']['argv']==['docker','kill','--signal','KILL',before['Name'].lstrip('/')]
        assert commands[direction+'-tc-sigkill']['exit_code']==commands[direction+'-tc-kill-wait']['exit_code']==0 and (out/(direction+'-tc-kill-wait.stdout')).read_bytes().strip()==b'137'
        generation=load(out/('tc-generation-'+str(index)+'.json'));assert generation['container']['State']['Pid']==after['State']['Pid'] and generation['pid_in_container']==1
        assert [r['event'] for r in generation['events']]==['ready']*(index+1)
        labels=list(commands)
        order=[direction+'-response-lost-snapshot',direction+'-pre-kill-state',direction+'-tc-sigkill',direction+'-tc-kill-wait',direction+'-tc-killed-state',direction+'-tc-stopped-snapshot','tc-start-'+str(index),direction+'-post-restart-state',direction+'-retry-pending-snapshot',direction+'-final-snapshot']
        assert [labels.index(k) for k in order]==sorted(labels.index(k) for k in order)
        crashes.append(dict(direction=direction,container=before['Id'],old_pid=before['State']['Pid'],new_pid=after['State']['Pid'],exit_code=137));previous=after
    assert len({crashes[0]['old_pid'],crashes[0]['new_pid'],crashes[1]['new_pid']})==3
    by_xid={p['xid']:p for p in phases.values()}
    requests = {'client': {}, 'server': {}}; replies = {'client': {}, 'server': {}}
    history = {}; pairs = []; orphans=[]; merged = 0; registrations = []; per_xid={identity:[] for identity in by_xid}
    for path in sorted((actor / 'wire').glob('[0-9]*-*-*.bin'), key=lambda p: (int(p.name.split('-')[0]), int(p.stem.split('-')[2]))):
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
        assert replies[origin].keys()<=requests[origin].keys()
        for key, request in requests[origin].items():
            if key not in replies[origin]:
                assert origin=='client' and request['kind']==59 and len(request['children'])==1
                child,=request['children'];assert child['kind'] in [7,9]
                phase=by_xid[child['xid']];assert child['kind']==(7 if phase['direction']=='commit' else 9)
                orphans.append(dict(connection=key[0],parent=key[1],request=child));continue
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
                    assert child['name'] == 'java-tcc-' + phase['direction'] and child['timeout'] == 60000
                else:
                    phase = by_xid[child['xid']]
                if kind in (3, 5, 11, 13):
                    assert child['branch_type'] == (0 if kind==13 else 1)
                if kind == 11:
                    assert origin=='client'
                    assert child['resource'] == phase['resource'] and child['locks'] == ''
                    assert json.loads(child['application_data'])==dict(actionContext={k:v for k,v in phase['action_context'].items() if k!='receipt'}) and result['branch_id']==phase['branch_id']
                elif kind == 13:
                    assert child['branch_id'] == phase['branch_id'] and child['status']==1 and child['resource']=='' and child['application_data']==application_data[phase['xid']]
                elif kind in (3, 5):
                    assert origin == 'server' and child['branch_id'] == result['branch_id'] == phase['branch_id']
                    assert child['resource']==phase['resource'] and child['application_data']==application_data[phase['xid']]
                    assert result['xid'] == child['xid'] and result['status'] == (5 if kind == 3 else 8)
                    assert phase['direction'] == ('commit' if kind == 3 else 'rollback')
                elif kind in (7, 9, 15):
                    assert origin=='client' and kind in ([7,15] if phase['direction']=='commit' else [9,15])
                    assert result['status'] == ((3 if phase['direction']=='commit' else 5) if kind in (7,9) else result['status'])
                    if kind==15:assert result['status'] in ([2,3,9] if phase['direction']=='commit' else [4,5,11])
                per_xid[phase['xid']].append(kind)
                pairs.append(dict(origin=origin, connection=key[0], parent=key[1], request=child, response=result))
    assert registrations.count(101)>=3 and registrations.count(103)>=3
    assert len(orphans)==2 and {r['request']['xid'] for r in orphans}==set(by_xid)
    for identity,kinds in per_xid.items():
        from collections import Counter
        counts=Counter(kinds);commit=by_xid[identity]['direction']=='commit'
        assert counts[1]==counts[11]==counts[13]==1 and counts[3 if commit else 5]==2 and counts[7 if commit else 9]==0 and counts[15]>=1
        assert set(counts)=={1,11,13,15,3 if commit else 5}
        decision=load(actor/(by_xid[identity]['direction']+'-decision-returned.json'))
        assert decision['xid']==identity and decision['pid']==pid and decision['unknown_outcome'] is True and 'initial_status' not in decision
        assert decision['error_class']=='org.apache.seata.core.exception.TmTransactionException' and decision['error_message']=='RPC timeout'
    rawfiles={p.name:p.read_bytes() for p in (actor/'wire').glob('[0-9]*-*-*.bin')}
    delivered={p.name:p.read_bytes() for p in (actor/'wire/delivered').glob('*.bin')}
    assert delivered.keys()<=rawfiles.keys() and all(rawfiles[n]==b for n,b in delivered.items())
    missing=set(rawfiles)-set(delivered);assert len(missing)==2
    dropped=[]
    for kind in [4,6]:
        drop=actor/'wire'/('dropped-'+str(kind)+'.bin');parsed=frame(drop);assert parsed['kind']==kind
        names=[n for n in missing if rawfiles[n]==drop.read_bytes()];assert len(names)==1
        request=next(p['request'] for p in pairs if p['connection']==int(names[0].split('-')[0]) and p['parent']==parsed['id'] and p['response']==parsed)
        assert request['xid']==parsed['xid'] and request['branch_id']==parsed['branch_id']
        dropped.append(dict(name=names[0],kind=kind,xid=parsed['xid'],branch_id=parsed['branch_id']))
    for identity in by_xid:
        callbacks=[p for p in pairs if p['origin']=='server' and p['request']['xid']==identity]
        assert len(callbacks)==2 and {k:v for k,v in callbacks[0]['request'].items() if k!='id'}=={k:v for k,v in callbacks[1]['request'].items() if k!='id'} and callbacks[0]['response']['status']==callbacks[1]['response']['status']
        assert callbacks[0]['parent']==frame(actor/'wire'/('dropped-'+str(callbacks[0]['response']['kind'])+'.bin'))['id']
        assert callbacks[0]['connection']<callbacks[1]['connection']
    assert 'field_translation=false' in (actor / 'wire/bridge.txt').read_text()
    events=[]
    for line in (out/'mysql-query-audit.stdout').read_text().splitlines():
        thread,kind,raw=line.split('\t')
        if kind!='Prepare':events.append((int(thread),bytes.fromhex(raw).strip()))
    active={};transactions=[]
    for i,(thread,statement) in enumerate(events):
        upper=statement.upper()
        if upper in [b'BEGIN',b'SET AUTOCOMMIT=0'] or upper.startswith(b'START TRANSACTION'):assert thread not in active;active[thread]=[(i,statement)]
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
                fence_events=[i for i,statement in normalized if statement.startswith(b'insert into tcc_fence_log ') and ("values ('"+xid+"', "+str(bid)+", 'java-tcc-order-action', 1,").encode() in statement]
            else:
                expected_status=2 if local_phase=='confirm' else 3
                fence_events=[i for i,statement in normalized if statement.startswith(('update tcc_fence_log set status = '+str(expected_status)+',').encode()) and ("where xid = '"+xid+"' and branch_id = "+str(bid)+" and status = 1").encode() in statement]
                reads=[i for i,statement in normalized if statement.startswith(b'select xid, branch_id, status, gmt_create, gmt_modified from tcc_fence_log ') and ("where xid = '"+xid+"' and branch_id = "+str(bid)+" for update").encode() in statement]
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
    duplicates=[]
    for direction,phase in phases.items():
        xid=phase['xid'];bid=phase['branch_id'];needle=("where xid = '"+xid+"' and branch_id = "+str(bid)+" for update").encode()
        matches=[(thread,tx,end) for thread,tx,end in transactions if any(re.sub(rb'\s+',b' ',s.lower()).startswith(b'select xid, branch_id, status, gmt_create, gmt_modified from tcc_fence_log ') and needle in re.sub(rb'\s+',b' ',s.lower()) for _,s in tx)]
        assert len(matches)==2
        duplicate,=[(thread,tx,end) for thread,tx,end in matches if not any(s.startswith(b'INSERT INTO tcc_actions') for _,s in tx)]
        thread,tx,end=duplicate
        assert not any(s.lower().startswith((b'update ',b'insert ',b'delete ')) for _,s in tx)
        duplicates.append(dict(direction=direction,thread_id=thread,begin_event=tx[0][0],commit_event=end))
    report=dict(status='JAVA250_TCC_TC_CRASH_WIRE_FENCE_AND_MYSQL_VERIFIED',unknown_tm_outcomes=orphans,task_attempts=task_attempts,crashes=crashes,dropped=dropped,duplicate_fence_transactions=duplicates,pid=pid,branches=branches,application_data=application_data,states=states,pairs=pairs,merged_frames=merged,sql=sql_proof,whole_plan_complete=False,
        verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (out/'wire-sql-verification.json').write_bytes((json.dumps(report,indent=2)+'\n').encode());return report
