"""Verify an actual UPDATE wait, aborted old transaction and one committed fresh-RM compensation."""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import parse_qsl
from java250_rm_wire_verify import frame, rows, unhex


def load(path):
    return json.loads(path.read_bytes())


def snapshot(output, label, commands):
    groups = {key: [] for key in ['globals', 'branches', 'locks', 'claims', 'receipts', 'business']}
    for line in (output / (label + '-snapshot.stdout')).read_bytes().splitlines():
        key, value = line.split(b'\t', 1)
        groups[key.decode()].append(value)
    for key, values in groups.items():
        assert (output / (label + '-' + key + '.stdout')).read_bytes() == b''.join(v + b'\n' for v in values)
    query = commands[label + '-snapshot']['argv'][-1]
    assert query.startswith('SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ; START TRANSACTION WITH CONSISTENT SNAPSHOT; ')
    assert query.endswith('; COMMIT') and query.count('START TRANSACTION') == query.count('; COMMIT') == 1
    assert all("SELECT '" + key + "'," in query for key in groups)


def sql_transactions(output, phase, old_connection):
    events = []
    for line in (output / 'mysql-query-audit.stdout').read_text().splitlines():
        thread, kind, encoded = line.split('\t')
        events.append((int(thread), kind, bytes.fromhex(encoded).strip()))
    forward = b'UPDATE orders SET amount=amount-7 WHERE id=2'
    reverse_pattern = rb'UPDATE `business`\.`orders` SET amount = 200\s+WHERE id = 2'
    expected_read = ("SELECT `branch_id`,`xid`,`context`,`rollback_info`,`log_status` FROM undo_log WHERE branch_id = "
        + str(phase['branch_id']) + " AND xid = '" + phase['xid'] + "' FOR UPDATE").encode()
    active = {}; committed = []; abandoned = []
    for event, (thread, kind, statement) in enumerate(events):
        if kind == 'Prepare':
            continue
        if kind == 'Quit':
            if thread in active:
                abandoned.append((thread, active.pop(thread), event))
            continue
        upper = statement.upper()
        if upper == b'BEGIN' or upper.startswith(b'START TRANSACTION'):
            assert thread not in active
            active[thread] = [(event, statement)]
        elif upper in [b'COMMIT', b'ROLLBACK']:
            transaction = active.pop(thread, None)
            if transaction:
                (committed if upper == b'COMMIT' else abandoned).append((thread, transaction, event))
        elif thread in active:
            active[thread].append((event, statement))
    abandoned.extend((thread, transaction, None) for thread, transaction in active.items())
    executed = [(i, t, s) for i, (t, k, s) in enumerate(events) if k not in ['Prepare', 'Quit']]
    assert sum(s == forward for _, _, s in executed) == 1
    attempts = [(i, t) for i, t, s in executed if re.fullmatch(reverse_pattern, s)]
    assert len(attempts) == 2 and len({t for _, t in attempts}) == 2
    inserts = [(i, t, s) for i, t, s in executed if s.upper().startswith(b'INSERT INTO UNDO_LOG(')]
    assert len(inserts) == 1 and phase['xid'].encode() in inserts[0][2]
    assert re.search(rb',\s*0,\s*now\(6\),\s*now\(6\)\)$', inserts[0][2], re.I)
    local = [(t, tx, end) for t, tx, end in committed if any(s == forward for _, s in tx)]
    assert len(local) == 1
    local_thread, local_tx, local_commit = local[0]
    update = [i for i, s in local_tx if s == forward]
    undo = [i for i, s in local_tx if s.upper().startswith(b'INSERT INTO UNDO_LOG(')]
    assert len(update) == len(undo) == 1 and local_tx[0][0] < update[0] < undo[0] < local_commit
    completed = [(t, tx, end) for t, tx, end in committed if any(re.fullmatch(reverse_pattern, s) for _, s in tx)]
    assert len(completed) == 1
    new_thread, new_tx, new_commit = completed[0]
    assert new_thread != old_connection and new_thread != local_thread
    reads = [i for i, s in new_tx if s == expected_read]
    reverses = [i for i, s in new_tx if re.fullmatch(reverse_pattern, s)]
    deletes = [i for i, s in new_tx if s.upper().startswith(b'DELETE FROM UNDO_LOG ') and phase['xid'].encode() in s]
    assert len(reads) == len(reverses) == len(deletes) == 1
    assert new_tx[0][0] < reads[0] < reverses[0] < deletes[0] < new_commit
    old = [(t, tx, end) for t, tx, end in abandoned if t == old_connection and any(re.fullmatch(reverse_pattern, s) for _, s in tx)]
    assert len(old) == 1 and not any(t == old_connection and any(re.fullmatch(reverse_pattern, s) for _, s in tx) for t, tx, _ in committed)
    _, old_tx, old_end = old[0]
    old_reads = [i for i, s in old_tx if s == expected_read]
    old_updates = [i for i, s in old_tx if re.fullmatch(reverse_pattern, s)]
    assert len(old_reads) == len(old_updates) == 1
    assert not any(s.upper().startswith(b'DELETE FROM UNDO_LOG ') for _, s in old_tx)
    assert local_commit < old_tx[0][0] < old_reads[0] < old_updates[0] < new_tx[0][0]
    return dict(local_transaction=dict(thread_id=local_thread, begin_event=local_tx[0][0], update_event=update[0], undo_event=undo[0], commit_event=local_commit),
        abandoned_compensation=dict(thread_id=old_connection, begin_event=old_tx[0][0], undo_read_event=old_reads[0], update_attempt_event=old_updates[0], end_event=old_end, committed=False),
        committed_compensation=dict(thread_id=new_thread, begin_event=new_tx[0][0], undo_read_event=reads[0], update_event=reverses[0], undo_delete_event=deletes[0], commit_event=new_commit),
        reverse_attempts=2, committed_reverse_transactions=1, global_finished_inserts=0)


def verify(directory):
    output = Path(directory); actor = output / 'actor'; phase = load(actor / 'rollback-phase-one.json')
    xid = phase['xid']; branch = phase['branch_id']
    assert phase['id'] == 2 and phase['direction'] == 'rollback' and phase['initial'] == 200 and phase['after'] == 193
    commands = {r['label']: r for r in load(output / 'commands.json')}
    states = []
    for stage in ['phase-one', 'waiting', 'crashed', 'recovered', 'final']:
        label = 'rollback-' + stage; snapshot(output, label, commands)
        global_row, = rows(output / (label + '-globals.stdout'))
        transaction, status, revision, xid_hex, payload_hex, checksum = global_row
        body = json.loads(bytes.fromhex(payload_hex)); status = int(status); revision = int(revision)
        assert hashlib.sha256(bytes.fromhex(payload_hex)).hexdigest() == checksum.lower()
        assert body['xid'] == unhex(xid_hex) == xid and body['transaction_id'] == int(transaction) and body['status'] == status
        assert body['application_id'] == 'go-sdk' and body['transaction_service_group'] == 'go_interop' and body['transaction_name'] == 'go-at-rollback' and body['timeout'] == 60000
        if stage == 'phase-one':
            assert status == 1 and revision == 3
        elif stage in ['waiting', 'crashed']:
            assert status in [4, 5] and revision >= 4
        else:
            assert status == 11 and revision >= 7
        receipts = rows(output / (label + '-receipts.stdout'))
        assert len(receipts) == revision and sorted(int(r[3]) for r in receipts) == list(range(1, revision + 1))
        assert len({r[0] for r in receipts}) == revision and all(unhex(r[1]) == xid and 1 <= len(bytes.fromhex(r[0])) <= 128 and len(bytes.fromhex(r[2])) == 32 for r in receipts)
        branches = rows(output / (label + '-branches.stdout')); locks = rows(output / (label + '-locks.stdout')); claims = rows(output / (label + '-claims.stdout'))
        business = rows(output / (label + '-business.stdout')); values = {int(r[0]): int(r[1]) for r in business if len(r) == 2}; undo = [r for r in business if len(r) == 5]
        if stage in ['phase-one', 'waiting', 'crashed']:
            assert values == {1: 100, 2: 193} and len(branches) == len(locks) == len(claims) == len(undo) == 1
            row, = branches; branch_body = json.loads(bytes.fromhex(row[2]))
            assert hashlib.sha256(bytes.fromhex(row[2])).hexdigest() == row[3].lower()
            assert int(row[0]) == branch_body['branch_id'] == branch and unhex(row[1]) == branch_body['xid'] == xid
            assert branch_body['branch_type'] == 0 and branch_body['status'] in ([2] if stage == 'phase-one' else [2, 9])
            assert branch_body['client_id'] == 'go-shared-instance' and branch_body['resource_id'] == phase['resource'] and branch_body['lock_key'] == 'ORDERS:2;' and branch_body['application_data'] is None
            assert [unhex(v) for v in locks[0][1:]] == [phase['resource'], 'ORDERS', '2', xid]
            assert claims[0][0] == locks[0][0] and int(claims[0][1]) == branch and unhex(claims[0][2]) == xid
            record, = undo; raw = bytes.fromhex(record[3])
            assert int(record[0]) == branch and unhex(record[1]) == xid and record[4] == '0'
            assert raw == bytes.fromhex(phase['undo_hex']) and hashlib.sha256(raw).hexdigest() == phase['undo_sha256']
            assert unhex(record[2]) == phase['undo_context']
            context = parse_qsl(phase['undo_context'], strict_parsing=True)
            assert len(context) == 2 and dict(context) == dict(serializerKey='json', compressorTypeKey='None')
            document = json.loads(raw); assert document['xid'] == xid and document['branchId'] == branch and len(document['sqlUndoLogs']) == 1
            log, = document['sqlUndoLogs']; key = dict(dbName='business', schema='', tableName='orders')
            assert log['sqlType'] == 'UPDATE' and log['tableName'] == 'orders' and log['tableMetaKey'] == key
            for name, amount in [('beforeImage', 200), ('afterImage', 193)]:
                image = log[name]; assert image['tableName'] == 'orders' and image['sqlType'] == 'UPDATE' and image['tableMetaKey'] == key and len(image['rows']) == 1
                fields = {r['name']: r for r in image['rows'][0]['fields']}
                assert fields == dict(id=dict(keyType='PRIMARY_KEY', name='id', type=-5, value=2), amount=dict(keyType='NULL', name='amount', type=4, value=amount))
        else:
            assert values == {1: 100, 2: 200} and not branches and not locks and not claims and not undo
        states.append(dict(stage=stage, status=status, revision=revision, business_values=values, undo_records=len(undo)))
    blocker = load(output / 'blocker.json'); wait = load(output / 'rollback-wait.json'); fields = wait['fields']
    assert len(fields) == 7 and int(fields[1]) == wait['blocker_connection'] == blocker['connection_id']
    old_connection = int(fields[0]); old_thread = int(fields[2]); assert old_connection != blocker['connection_id']
    reverse_pattern = rb'UPDATE `business`\.`orders` SET amount = 200\s+WHERE id = 2'
    assert re.fullmatch(reverse_pattern, bytes.fromhex(fields[3])) and unhex(fields[4]) == blocker['owned_lock'] and fields[5:] == ['PENDING', 'EXCLUSIVE']
    held = (output / 'mysql-blocker.stdout').read_text().splitlines(); assert held == [str(blocker['connection_id']), '1', 'LOCK_HELD']
    wait_commands = [r for r in load(output / 'commands.json') if r['label'].startswith('rollback-wait-check-')]
    assert (output / (wait_commands[-1]['label'] + '.stdout')).read_text().splitlines() == ['\t'.join(fields)]
    assert 'performance_schema.metadata_locks' in wait_commands[-1]['argv'][-1] and blocker['owned_lock'] in wait_commands[-1]['argv'][-1]
    grants = []
    for name in ['undo', 'order']:
        granted = [r for r in rows(output / ('rollback-waiting-' + name + '-locks.stdout')) if r[2] == 'RECORD' and r[4] == 'GRANTED' and r[3].startswith('X')]
        assert granted and all(int(r[0]) == old_thread for r in granted)
        grants.append({r[1] for r in granted})
        assert any((xid in unhex(r[5]) if name == 'undo' else unhex(r[5]) == '2') for r in granted)
    assert grants[0] & grants[1]
    gone = [r for r in load(output / 'commands.json') if r['label'].startswith('rollback-old-thread-check-')]
    assert gone and (output / (gone[-1]['label'] + '.stdout')).read_bytes().strip() == b'0'
    assert 'WHERE ID=' + str(old_connection) in gone[-1]['argv'][-1]
    assert commands['blocker-release']['argv'][-1] == 'KILL CONNECTION ' + str(blocker['connection_id'])
    crash = load(output / 'rollback-sdk-crash.json')
    assert crash['old_sdk_pid'] == wait['sdk_pid'] and crash['waiting_connection'] == old_connection and crash['waiting_thread'] == old_thread and crash['tc_restarted'] is False
    before = crash['tc_before']; after = crash['tc_after']
    assert before['Id'] == after['Id'] and before['State']['Pid'] == after['State']['Pid'] > 0
    assert before['State']['Running'] and after['State']['Running'] and before['State']['StartedAt'] == after['State']['StartedAt']
    wire = output / 'bridge/wire'; delivered = wire / 'delivered'; requests = {'client': {}, 'server': {}}; replies = {'client': {}, 'server': {}}
    assert not list((wire / 'fault').iterdir())
    for path in wire.glob('*.bin'):
        connection, origin, _ = path.stem.split('-'); value = frame(path)
        if value['envelope'] in [3, 4]:
            continue
        key = (int(connection), value['id']); opposite = 'server' if origin == 'client' else 'client'
        target = replies[opposite] if value['envelope'] == 1 else requests[origin]
        assert key not in target; target[key] = (path.name, value)
    pairs = []; missing = []; registered = set()
    for origin in ['client', 'server']:
        assert replies[origin].keys() <= requests[origin].keys()
        for key, (name, request) in requests[origin].items():
            assert (delivered / name).read_bytes() == (wire / name).read_bytes()
            if key not in replies[origin]:
                assert request['kind'] == (9 if origin == 'client' else 5) and request['xid'] == xid
                missing.append((origin, key)); continue
            reply_name, reply = replies[origin][key]; assert reply['kind'] == request['kind'] + 1
            assert (delivered / reply_name).read_bytes() == (wire / reply_name).read_bytes()
            kind = request['kind']
            if kind in [101, 103]:
                assert origin == 'client' and request['application'] == 'go-sdk' and request['group'] == 'go_interop'
                assert request['version'] == ('1.1.0' if kind == 101 else '1.5.2') and request['envelope'] == (2 if kind == 101 else 0)
                if kind == 103: assert request['resource'] == phase['resource']
                registered.add(key[0]); continue
            if kind == 1:
                assert request['name'] == 'go-at-rollback' and request['timeout'] == 60000 and reply['xid'] == xid
            else: assert request['xid'] == xid
            if kind == 11: assert request['resource'] == phase['resource'] and request['locks'] == 'ORDERS:2;' and reply['branch_id'] == branch
            elif kind == 13: assert request['branch_id'] == branch and request['status'] == 2
            elif kind == 5: assert origin == 'server' and request['branch_id'] == reply['branch_id'] == branch and reply['xid'] == xid and reply['status'] == 8 and request['resource'] == phase['resource']
            elif kind == 15: assert reply['status'] == 11
            else: assert kind in [1, 11, 13]
            pairs.append(dict(origin=origin, connection=key[0], request_id=key[1], request=request, response=reply))
    assert len(registered) == 2 and len(pairs) == 5 and sorted(p['request']['kind'] for p in pairs) == [1, 5, 11, 13, 15]
    assert len(missing) == 2 and {origin for origin, _ in missing} == {'client', 'server'}
    processes = load(output / 'sdk-processes.json'); assert len(processes) == 2 and len({p['pid'] for p in processes}) == 2
    assigned = set(); mapping = []
    for process in processes:
        label = process['label']; mode = process['mode']; assert label == 'go-' + mode + '-rollback' and process['direction'] == 'rollback'
        tm = load(output / (label + '-102.json')); rm = load(output / (label + '-104.json'))
        assert tm['sdk_pid'] == rm['sdk_pid'] == process['pid'] and len(tm['response_files']) == len(rm['response_files']) == 1
        connection = int(tm['response_files'][0].split('-')[0]); assert connection == int(rm['response_files'][0].split('-')[0]) and connection in registered and connection not in assigned
        assigned.add(connection)
        assert frame(wire / tm['response_files'][0])['kind'] == 102 and frame(wire / rm['response_files'][0])['kind'] == 104
        kinds = [r['kind'] for (c, _), (_, r) in requests['client'].items() if c == connection]
        assert sorted(kinds) == sorted([101, 103, 1, 11, 13, 9] if mode == 'prepare' else [101, 103, 15])
        callbacks = [(key, r) for key, (_, r) in requests['server'].items() if key[0] == connection]
        assert len(callbacks) == 1 and callbacks[0][1]['kind'] == 5 and callbacks[0][1]['branch_id'] == branch and callbacks[0][1]['xid'] == xid
        assert (callbacks[0][0] in replies['server']) == (mode == 'recover')
        if mode == 'prepare': assert process['pid'] == wait['sdk_pid']
        else:
            finished = load(actor / 'rollback-finished.json'); assert finished == dict(xid=xid, direction='rollback', status=11, final=200, undo_remaining=0, pid=process['pid'], mode='recover')
        mapping.append(dict(label=label, pid=process['pid'], connection=connection, xid=xid, branch_id=branch))
    assert assigned == registered and {p['mode'] for p in processes} == {'prepare', 'recover'}
    task, = rows(output / 'rollback-schedule.stdout'); assert unhex(task[0]) == xid and task[1:3] == ['1', '2'] and 1 <= int(task[3]) <= 20 and int(task[5]) >= 7
    bridge = dict(line.split('=', 1) for line in (wire / 'bridge.txt').read_text().splitlines())
    assert bridge['field_translation'] == 'false' and int(bridge['connections']) == 2
    transactions = sql_transactions(output, phase, old_connection)
    report = dict(status='GO_AT_RM_INFLIGHT_WIRE_SQL_VERIFIED', states=states, pairs=pairs, process_connection_mapping=mapping,
        sql_transactions=transactions, actual_callbacks=2, bridge_connections=2, tc_restarted=False, verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), whole_plan_complete=False)
    (output / 'wire-sql-verification.json').write_bytes((json.dumps(report, indent=2) + '\n').encode())
    return report
