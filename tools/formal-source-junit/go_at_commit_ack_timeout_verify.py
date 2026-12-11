"""Verify actual timeout recovery in a new RM after local COMMIT OK loss and SDK death."""
import hashlib
import json
from pathlib import Path
from urllib.parse import parse_qsl
from java250_rm_wire_verify import frame, rows, unhex
from go_at_rm_inflight_wire_verify import snapshot
from go_at_commit_ack_wire_verify import packet, bound_values, sql_transactions


def load(path):
    return json.loads(path.read_bytes())


def verify(directory):
    output = Path(directory); actor = output / 'actor/prepare'; profile = load(output / 'profile.json'); candidate = profile['commit_unknown_candidate']
    phase = load(actor / 'before-commit.json'); xid = phase['xid']; assert phase['id'] == 2 and phase['initial'] == 200 and phase['after'] == 193
    commands = {r['label']:r for r in load(output / 'commands.json')}; branch = None; original = None; original_context = None; states = []
    for stage in ['commit-ack-held','local-error','sdk-lost','new-rm-registered','timeout-recovered','final']:
        snapshot(output,stage,commands)
        row, = rows(output / (stage + '-globals.stdout')); transaction,status,revision,xid_hex,payload_hex,checksum = row
        body = json.loads(bytes.fromhex(payload_hex)); status = int(status); revision = int(revision)
        assert hashlib.sha256(bytes.fromhex(payload_hex)).hexdigest() == checksum.lower()
        assert body['xid'] == unhex(xid_hex) == xid and body['transaction_id'] == int(transaction) and body['status'] == status
        assert body['application_id'] == 'go-sdk' and body['transaction_service_group'] == 'go_interop' and body['transaction_name'] == 'go-at-commit-ack-timeout' and body['timeout'] == 20000
        if stage in ['commit-ack-held','local-error','sdk-lost','new-rm-registered']: assert status == 1 and revision == (3 if stage != 'commit-ack-held' and not candidate else 2)
        else: assert status == 13 and revision >= 5
        receipts = rows(output / (stage + '-receipts.stdout'))
        assert len(receipts) == revision and sorted(int(r[3]) for r in receipts) == list(range(1,revision+1)) and len({r[0] for r in receipts}) == revision
        assert all(unhex(r[1]) == xid and 1 <= len(bytes.fromhex(r[0])) <= 128 and len(bytes.fromhex(r[2])) == 32 for r in receipts)
        branches = rows(output / (stage + '-branches.stdout')); locks = rows(output / (stage + '-locks.stdout')); claims = rows(output / (stage + '-claims.stdout'))
        business = rows(output / (stage + '-business.stdout')); values = {int(r[0]):int(r[1]) for r in business if len(r) == 2}; undo = [r for r in business if len(r) == 5]
        pending = stage in ['commit-ack-held','local-error','sdk-lost','new-rm-registered']
        if pending:
            assert len(branches) == len(locks) == len(claims) == 1
            row, = branches; value = json.loads(bytes.fromhex(row[2])); assert hashlib.sha256(bytes.fromhex(row[2])).hexdigest() == row[3].lower()
            if branch is None: branch = value['branch_id']
            assert int(row[0]) == value['branch_id'] == branch and unhex(row[1]) == value['xid'] == xid
            assert value['branch_type'] == 0 and value['status'] == (3 if stage != 'commit-ack-held' and not candidate else 1)
            assert value['resource_id'] == phase['resource'] and value['client_id'] == 'go-shared-instance' and value['lock_key'] == 'ORDERS:2;' and value['application_data'] is None
            assert [unhex(v) for v in locks[0][1:]] == [phase['resource'],'ORDERS','2',xid]
            assert claims[0][0] == locks[0][0] and int(claims[0][1]) == branch and unhex(claims[0][2]) == xid
        else: assert not branches and not locks and not claims
        expect_undo = pending or not candidate
        assert values == {1:100,2:193 if expect_undo else 200} and len(undo) == int(expect_undo)
        if undo:
            record, = undo; raw = bytes.fromhex(record[3]); context = unhex(record[2])
            assert int(record[0]) == branch and unhex(record[1]) == xid and record[4] == '0'
            if original is None: original,original_context = raw,context
            assert raw == original and context == original_context
            pairs = parse_qsl(context,strict_parsing=True); assert len(pairs) == 2 and dict(pairs) == dict(serializerKey='json',compressorTypeKey='None')
            document = json.loads(raw); assert document['xid'] == xid and document['branchId'] == branch and len(document['sqlUndoLogs']) == 1
            log, = document['sqlUndoLogs']; key = dict(dbName='business',schema='',tableName='orders')
            assert log['sqlType'] == 'UPDATE' and log['tableName'] == 'orders' and log['tableMetaKey'] == key
            for name,amount in [('beforeImage',200),('afterImage',193)]:
                image = log[name]; assert image['tableName'] == 'orders' and image['sqlType'] == 'UPDATE' and image['tableMetaKey'] == key and len(image['rows']) == 1
                assert {f['name']:f for f in image['rows'][0]['fields']} == dict(id=dict(keyType='PRIMARY_KEY',name='id',type=-5,value=2),amount=dict(keyType='NULL',name='amount',type=4,value=amount))
        states.append(dict(stage=stage,status=status,revision=revision,business_values=values,undo_records=len(undo)))
    local = load(actor/'commit-returned.json'); recover=output/'actor/recover'; finished=load(recover/'finished.json'); pid=phase['pid']
    assert local['pid']==load(actor/'process.json')['pid']==pid and local['xid']==finished['xid']==xid
    assert local['error_type']=='*sql.atCommitError' and local['error'].startswith('AT commit failed: ')
    assert finished['pid']==load(recover/'process.json')['pid'] and finished['pid']!=pid and finished['mode']=='recover'
    assert load(actor/'process.json')['mode']=='prepare' and load(recover/'process.json')['mode']=='recover'
    assert not (actor/'decision-release').exists() and not (actor/'global-returned.json').exists()
    assert finished['status']==13 and finished['final']==(200 if candidate else 193) and finished['undo_remaining']==(0 if candidate else 1)
    assert load(recover/'observed-xid.json')==dict(xid=xid)
    before_clock=rows(output/'clock-after-loss.stdout'); after_clock=rows(output/'clock-after-timeout.stdout')
    assert len(before_clock)==len(after_clock)==2 and len(before_clock[0])==len(after_clock[0])==1
    begin,timeout,status=map(int,before_clock[1]); assert timeout==20000 and status==1
    assert list(map(int,after_clock[1]))==[begin,timeout,13]
    assert begin<=int(before_clock[0][0])<begin+timeout<=int(after_clock[0][0])
    final_global=json.loads(bytes.fromhex(rows(output/'final-globals.stdout')[0][4]))
    assert final_global['begin_time']==begin and final_global['timeout']==timeout
    schedules=rows(output/'timeout-schedule.stdout'); assert len(schedules)==1
    schedule=schedules[0]; assert unhex(schedule[0])==xid
    assert len(schedule)==6 and schedule[1:3]==['1','2'] and 1<=int(schedule[3])<=20
    assert int(schedule[4])>=begin+timeout and int(schedule[5])==states[-1]['revision']
    processes=load(output/'sdk-processes.json'); assert len(processes)==2
    assert [p['mode'] for p in processes]==['prepare','recover']
    assert [p['pid'] for p in processes]==[pid,finished['pid']]
    assert processes[0]['executable_sha256']==processes[1]['executable_sha256']
    assert load(output/'go-prepare-exit.json')['exit_code']!=0 and load(output/'go-recover-exit.json')['exit_code']==0
    crash=load(output/'sdk-crash.json');assert crash['old_sdk_pid']==pid and crash['tc_restarted'] is False
    initial=load(output/'tc-generation-0.json')['container']
    for state in [crash['tc_before'],crash['tc_after']]:
        assert state['Id']==initial['Id'] and state['State']['Running'] and state['State']['Pid']==initial['State']['Pid'] and state['State']['StartedAt']==initial['State']['StartedAt']
    wire = load(output / 'mysql-wire.json'); held = load(output / 'mysql-wire-at-hold.json'); events = wire['events']
    assert wire['mode'] == held['mode'] == 'drop_ok' and wire['claimed'] and held['claimed'] and events[:len(held['events'])] == held['events']
    assert not any(e['kind'] == 'observer_error' for e in events)
    dropped = [e for e in events if e['kind'] == 'commit_reply_dropped']; assert len(dropped) == 1
    connection = dropped[0]['connection']; session = [e for e in events if e['connection'] == connection]
    received, = [e for e in session if e['kind'] == 'commit_received']; forwarded, = [e for e in session if e['kind'] == 'commit_forwarded']; reply, = [e for e in session if e['kind'] == 'commit_reply']
    assert received['fault'] and packet(received['wire_hex']) == (0,b'\x03COMMIT') and forwarded['wire_hex'] == received['wire_hex']
    sequence, ok = packet(reply['wire_hex']); assert sequence == 1 and ok == b'\x00\x00\x00\x02\x00\x00\x00' and reply['ok']
    assert reply['payload_hex'] == ok.hex() and reply['sha256'] == hashlib.sha256(ok).hexdigest()
    assert received['qpc_ns'] < forwarded['qpc_ns'] < reply['qpc_ns'] < dropped[0]['qpc_ns'] and dropped[0] in held['events']
    assert not any(e['kind'] == 'commit_reply_forwarded' for e in session)
    greeting, = [e for e in session if e['kind'] == 'greeting']; physical = greeting['mysql_connection_id']
    _, payload = packet(greeting['wire_hex']); end = payload.index(0,1); assert int.from_bytes(payload[end+1:end+5],'little') == physical
    execute, = [e for e in session if e['kind'] == 'execute' and e.get('sql','').startswith('INSERT INTO undo_log(')]
    prepared, = [e for e in session if e['kind'] == 'prepare_ok' and e['sql'] == execute['sql']]
    _, payload = packet(prepared['wire_hex']); assert payload[0] == 0 and int.from_bytes(payload[7:9],'little') == 5
    statement, values = bound_values(execute['wire_hex'],5); assert statement == execute['statement'] == int.from_bytes(payload[1:5],'little')
    assert values == [branch,xid.encode(),original_context.encode(),original,0] and execute['qpc_ns'] < received['qpc_ns']
    assert sum(e['kind'] == 'commit_received' for e in events) == (2 if candidate else 1)
    binding = load(output / 'mysql-proxy-binding.json'); assert binding['listen_host'] == binding['upstream_host'] == '127.0.0.1' and binding['mode'] == 'drop_ok'
    assert '@tcp(127.0.0.1:' + str(binding['port']) + ')/business' in phase['resource'] and binding['port'] != binding['upstream_port']
    frames = output / 'bridge/wire'; delivered = frames / 'delivered'; requests = {'client':{},'server':{}}; replies = {'client':{},'server':{}}
    assert not list((frames / 'fault').iterdir())
    for path in frames.glob('*.bin'):
        conn,origin,_ = path.stem.split('-'); value = frame(path)
        if value['envelope'] in [3,4]: continue
        key = (int(conn),value['id']); opposite = 'server' if origin == 'client' else 'client'; target = replies[opposite] if value['envelope'] == 1 else requests[origin]
        assert key not in target; target[key] = (path.name,value)
    pairs = []; registrations = []
    for origin in ['client','server']:
        assert requests[origin].keys() == replies[origin].keys()
        for key,(name,request) in requests[origin].items():
            response_name,response = replies[origin][key]; assert response['kind'] == request['kind'] + 1
            assert (delivered / name).read_bytes() == (frames / name).read_bytes() and (delivered / response_name).read_bytes() == (frames / response_name).read_bytes()
            kind = request['kind']; assert key[0] in [1,2]
            if kind in [101,103]:
                assert origin == 'client' and request['application'] == 'go-sdk' and request['group'] == 'go_interop' and request['version'] == ('1.1.0' if kind == 101 else '1.5.2')
                assert request['envelope'] == (2 if kind == 101 else 0)
                if kind == 103: assert request['resource'] == phase['resource']
                registrations.append((key[0],kind)); continue
            assert request['envelope'] == 0
            if kind == 1: assert key[0] == 1 and request['name'] == 'go-at-commit-ack-timeout' and request['timeout'] == 20000 and response['xid'] == xid
            else: assert request['xid'] == xid
            if kind == 11: assert key[0] == 1 and request['resource'] == phase['resource'] and request['locks'] == 'ORDERS:2;' and response['branch_id'] == branch
            elif kind == 13: assert key[0] == 1 and not candidate and request['branch_id'] == branch and request['status'] == 3
            elif kind == 5: assert key[0] == 2 and candidate and origin == 'server' and request['branch_id'] == response['branch_id'] == branch and request['resource'] == phase['resource'] and response['xid'] == xid and response['status'] == 8
            elif kind == 15: assert key[0] == 2 and response['status'] == 13
            else: assert kind in [1,11]
            pairs.append(dict(origin=origin,connection=key[0],request_id=key[1],request=request,response=response))
    assert sorted(registrations) == [(1,101),(1,103),(2,101),(2,103)] and sorted(p['request']['kind'] for p in pairs) == ([1,5,11,15] if candidate else [1,11,13,15])
    for seata_connection,process in enumerate(processes,1):
        for kind in [102,104]:
            barrier=load(output/(process['label']+'-'+str(kind)+'.json'))
            assert barrier['sdk_pid']==process['pid'] and len(barrier['response_files'])==1
            filename=barrier['response_files'][0]; assert int(filename.split('-')[0])==seata_connection
            value=frame(frames/filename);assert value['kind']==kind and filename.split('-')[1]=='server'
    assert 'connections=2\n' in (frames / 'bridge.txt').read_text()
    transactions = sql_transactions(output,phase,branch,physical,candidate)
    report = dict(status='GO_COMMIT_ACK_TIMEOUT_CANDIDATE_WIRE_SQL_VERIFIED' if candidate else 'GO_COMMIT_ACK_TIMEOUT_UNSAFE_BASELINE_REPRODUCED',
        candidate=candidate,states=states,wall_clock_before=int(before_clock[0][0]),wall_clock_after=int(after_clock[0][0]),begin_time=begin,timeout_ms=timeout,schedule=schedule,original_undo_sha256=hashlib.sha256(original).hexdigest(),mysql_target_connection=connection,mysql_physical_connection_id=physical,
        original_commit_packet=received['wire_hex'],original_ok_packet=reply['wire_hex'],pairs=pairs,sql_transactions=transactions,
        callback_count=int(candidate),wire_verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),whole_plan_complete=False)
    (output / 'wire-sql-verification.json').write_bytes((json.dumps(report,indent=2)+'\n').encode())
    return report
