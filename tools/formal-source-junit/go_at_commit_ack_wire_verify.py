"""Verify real MySQL COMMIT/OK loss and distinguish unsafe baseline from candidate compensation."""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import parse_qsl
from java250_rm_wire_verify import frame, rows, unhex
from go_at_rm_inflight_wire_verify import snapshot


def load(path):
    return json.loads(path.read_bytes())


def packet(encoded):
    raw = bytes.fromhex(encoded)
    assert len(raw) >= 4 and int.from_bytes(raw[:3], 'little') == len(raw) - 4
    return raw[3], raw[4:]


def bound_values(encoded, count):
    sequence, payload = packet(encoded); assert sequence == 0 and payload[0] == 23 and payload[6:10] == b'\x01\x00\x00\x00'
    bitmap = payload[10:10 + (count + 7) // 8]; assert not any(bitmap)
    at = 10 + len(bitmap); assert payload[at] == 1; at += 1
    types = [payload[at + 2*i:at + 2*i + 2] for i in range(count)]; at += 2*count
    values = []
    for kind, flags in types:
        if kind in [1, 2, 3, 8]:
            size = {1:1, 2:2, 3:4, 8:8}[kind]; values.append(int.from_bytes(payload[at:at+size], 'little', signed=not bool(flags & 128))); at += size
        else:
            assert kind in [15, 252, 253, 254]
            length = payload[at]; at += 1
            if length in [252, 253, 254]:
                size = {252:2, 253:3, 254:8}[length]; length = int.from_bytes(payload[at:at+size], 'little'); at += size
            else: assert length < 251
            values.append(payload[at:at+length]); at += length
    assert at == len(payload)
    return int.from_bytes(payload[1:5], 'little'), values


def sql_transactions(output, phase, branch, physical, candidate):
    events = []
    for line in (output / 'mysql-query-audit.stdout').read_text().splitlines():
        thread, kind, raw = line.split('\t'); events.append((int(thread), kind, bytes.fromhex(raw).strip()))
    active = {}; transactions = []
    for index, (thread, kind, statement) in enumerate(events):
        if kind == 'Prepare': continue
        upper = statement.upper()
        if upper == b'BEGIN' or upper.startswith(b'START TRANSACTION'):
            assert thread not in active; active[thread] = [(index, statement)]
        elif upper in [b'COMMIT', b'ROLLBACK']:
            tx = active.pop(thread, None)
            if tx and upper == b'COMMIT': transactions.append((thread, tx, index))
        elif thread in active: active[thread].append((index, statement))
    executed = [(i,t,s) for i,(t,k,s) in enumerate(events) if k != 'Prepare']
    forward = b'UPDATE orders SET amount=amount-7 WHERE id=2'; reverse = rb'UPDATE `business`\.`orders` SET amount = 200\s+WHERE id = 2'
    assert sum(s == forward for _,_,s in executed) == 1
    inserts = [(i,t,s) for i,t,s in executed if s.upper().startswith(b'INSERT INTO UNDO_LOG(')]
    assert len(inserts) == 1 and re.search(rb',\s*0,\s*now\(6\),\s*now\(6\)\)$', inserts[0][2], re.I)
    local = [(t,tx,end) for t,tx,end in transactions if any(s == forward for _,s in tx)]; assert len(local) == 1
    thread, tx, end = local[0]; updates = [i for i,s in tx if s == forward]; undos = [i for i,s in tx if s.upper().startswith(b'INSERT INTO UNDO_LOG(')]
    assert thread == physical and len(updates) == len(undos) == 1 and tx[0][0] < updates[0] < undos[0] < end
    report = dict(local_transaction=dict(thread_id=thread, begin_event=tx[0][0], update_event=updates[0], undo_event=undos[0], commit_event=end))
    reverses = [(i,t) for i,t,s in executed if re.fullmatch(reverse,s)]
    deletes = [(i,t) for i,t,s in executed if s.upper().startswith(b'DELETE FROM UNDO_LOG ') and phase['xid'].encode() in s]
    if candidate:
        assert len(reverses) == len(deletes) == 1
        completed = [(t,tx,end) for t,tx,end in transactions if any(re.fullmatch(reverse,s) for _,s in tx)]; assert len(completed) == 1
        new_thread,new_tx,new_end = completed[0]
        expected = ("SELECT `branch_id`,`xid`,`context`,`rollback_info`,`log_status` FROM undo_log WHERE branch_id = " + str(branch) + " AND xid = '" + phase['xid'] + "' FOR UPDATE").encode()
        reads = [i for i,s in new_tx if s == expected]
        assert len(reads) == 1 and new_thread != physical and reverses[0][1] == deletes[0][1] == new_thread
        assert new_tx[0][0] < reads[0] < reverses[0][0] < deletes[0][0] < new_end
        report['compensation'] = dict(thread_id=new_thread, begin_event=new_tx[0][0], undo_read_event=reads[0], update_event=reverses[0][0], undo_delete_event=deletes[0][0], commit_event=new_end)
    else: assert not reverses and not deletes
    return report


def verify(directory):
    output = Path(directory); actor = output / 'actor'; profile = load(output / 'profile.json'); candidate = profile['commit_unknown_candidate']
    phase = load(actor / 'before-commit.json'); xid = phase['xid']; assert phase['id'] == 2 and phase['initial'] == 200 and phase['after'] == 193
    commands = {r['label']:r for r in load(output / 'commands.json')}; branch = None; original = None; original_context = None; states = []
    for stage in ['commit-ack-held','local-error','global-returned','final']:
        snapshot(output,stage,commands)
        row, = rows(output / (stage + '-globals.stdout')); transaction,status,revision,xid_hex,payload_hex,checksum = row
        body = json.loads(bytes.fromhex(payload_hex)); status = int(status); revision = int(revision)
        assert hashlib.sha256(bytes.fromhex(payload_hex)).hexdigest() == checksum.lower()
        assert body['xid'] == unhex(xid_hex) == xid and body['transaction_id'] == int(transaction) and body['status'] == status
        assert body['application_id'] == 'go-sdk' and body['transaction_service_group'] == 'go_interop' and body['transaction_name'] == 'go-at-commit-ack-loss' and body['timeout'] == 60000
        if stage in ['commit-ack-held','local-error']: assert status == 1 and revision == (3 if stage == 'local-error' and not candidate else 2)
        else: assert status == 11 and revision >= 5
        receipts = rows(output / (stage + '-receipts.stdout'))
        assert len(receipts) == revision and sorted(int(r[3]) for r in receipts) == list(range(1,revision+1)) and len({r[0] for r in receipts}) == revision
        assert all(unhex(r[1]) == xid and 1 <= len(bytes.fromhex(r[0])) <= 128 and len(bytes.fromhex(r[2])) == 32 for r in receipts)
        branches = rows(output / (stage + '-branches.stdout')); locks = rows(output / (stage + '-locks.stdout')); claims = rows(output / (stage + '-claims.stdout'))
        business = rows(output / (stage + '-business.stdout')); values = {int(r[0]):int(r[1]) for r in business if len(r) == 2}; undo = [r for r in business if len(r) == 5]
        pending = stage in ['commit-ack-held','local-error']
        if pending:
            assert len(branches) == len(locks) == len(claims) == 1
            row, = branches; value = json.loads(bytes.fromhex(row[2])); assert hashlib.sha256(bytes.fromhex(row[2])).hexdigest() == row[3].lower()
            if branch is None: branch = value['branch_id']
            assert int(row[0]) == value['branch_id'] == branch and unhex(row[1]) == value['xid'] == xid
            assert value['branch_type'] == 0 and value['status'] == (3 if stage == 'local-error' and not candidate else 1)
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
    local = load(actor / 'commit-returned.json'); global_ = load(actor / 'global-returned.json'); finished = load(actor / 'finished.json'); pid = phase['pid']
    assert local['pid'] == global_['pid'] == finished['pid'] == load(actor / 'process.json')['pid'] == pid
    assert local['xid'] == global_['xid'] == finished['xid'] == xid and local['error_type'] == '*sql.atCommitError' and local['error'].startswith('AT commit failed: ')
    assert local['error'] in global_['error'] and finished['status'] == 11 and finished['final'] == (200 if candidate else 193) and finished['undo_remaining'] == (0 if candidate else 1)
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
            kind = request['kind']; assert key[0] == 1
            if kind in [101,103]:
                assert origin == 'client' and request['application'] == 'go-sdk' and request['group'] == 'go_interop' and request['version'] == ('1.1.0' if kind == 101 else '1.5.2')
                assert request['envelope'] == (2 if kind == 101 else 0)
                if kind == 103: assert request['resource'] == phase['resource']
                registrations.append(kind); continue
            assert request['envelope'] == 0
            if kind == 1: assert request['name'] == 'go-at-commit-ack-loss' and request['timeout'] == 60000 and response['xid'] == xid
            else: assert request['xid'] == xid
            if kind == 11: assert request['resource'] == phase['resource'] and request['locks'] == 'ORDERS:2;' and response['branch_id'] == branch
            elif kind == 13: assert not candidate and request['branch_id'] == branch and request['status'] == 3
            elif kind == 5: assert candidate and origin == 'server' and request['branch_id'] == response['branch_id'] == branch and request['resource'] == phase['resource'] and response['xid'] == xid and response['status'] == 8
            elif kind in [9,15]: assert response['status'] == 11
            else: assert kind in [1,11]
            pairs.append(dict(origin=origin,request_id=key[1],request=request,response=response))
    assert sorted(registrations) == [101,103] and sorted(p['request']['kind'] for p in pairs) == ([1,5,9,11,15] if candidate else [1,9,11,13,15])
    assert 'connections=1\n' in (frames / 'bridge.txt').read_text()
    transactions = sql_transactions(output,phase,branch,physical,candidate)
    report = dict(status='GO_COMMIT_ACK_LOSS_CANDIDATE_WIRE_SQL_VERIFIED' if candidate else 'GO_COMMIT_ACK_LOSS_UNSAFE_BASELINE_REPRODUCED',
        candidate=candidate,states=states,original_undo_sha256=hashlib.sha256(original).hexdigest(),mysql_target_connection=connection,mysql_physical_connection_id=physical,
        original_commit_packet=received['wire_hex'],original_ok_packet=reply['wire_hex'],pairs=pairs,sql_transactions=transactions,
        callback_count=int(candidate),wire_verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),whole_plan_complete=False)
    (output / 'wire-sql-verification.json').write_bytes((json.dumps(report,indent=2)+'\n').encode())
    return report
