"""Independently decode original RM native traffic and physical TC/business snapshots."""
import hashlib
import json
from pathlib import Path
import struct
from java250_tm_wire_verify import Cursor, node as tm_node


def string32(cursor):
    length = cursor.number('>i')
    assert length >= 0
    return cursor.take(length).decode()


def prefix(cursor):
    assert cursor.number('>B') == 1, 'non-success result in normal integration profile'
    assert cursor.number('>B') == 0


def node(cursor):
    start = cursor.pos
    kind = cursor.number('>H')
    row = dict(kind=kind)
    if kind in (1, 2, 7, 8, 9, 10, 15, 16):
        cursor.pos = start
        return tm_node(cursor)
    if kind in (59, 60):
        content = Cursor(cursor.take(cursor.number('>i')))
        count = content.number('>h'); assert 0 < count <= 128
        row['children'] = [node(content) for _ in range(count)]
        if kind == 59:
            row['ids'] = [content.number('>i') for _ in range(count)]
            assert len(set(row['ids'])) == count
        content.done()
    elif kind in (101, 103):
        row.update(version=cursor.string(), application=cursor.string(), group=cursor.string(), extra=cursor.string())
        if kind == 103:
            row['resource'] = string32(cursor)
    elif kind in (102, 104):
        assert cursor.number('>B') == 1
        row['version'] = cursor.string()
    elif kind == 11:
        row.update(xid=cursor.string(), branch_type=cursor.number('>B'), resource=cursor.string(),
                   locks=string32(cursor), application_data=string32(cursor))
    elif kind == 12:
        prefix(cursor); row['branch_id'] = cursor.number('>q')
    elif kind == 13:
        row.update(xid=cursor.string(), branch_id=cursor.number('>q'), status=cursor.number('>B'),
                   resource=cursor.string(), application_data=string32(cursor), branch_type=cursor.number('>B'))
    elif kind == 14:
        prefix(cursor)
    elif kind in (3, 5):
        row.update(xid=cursor.string(), branch_id=cursor.number('>q'), branch_type=cursor.number('>B'),
                   resource=cursor.string(), application_data=string32(cursor))
    elif kind in (4, 6):
        prefix(cursor)
        row.update(xid=cursor.string(), branch_id=cursor.number('>q'), status=cursor.number('>B'))
    else:
        raise AssertionError('unexpected native kind ' + str(kind))
    return row


def frame(path):
    raw = path.read_bytes()
    assert raw[:3] == b'\xda\xda\x01' and struct.unpack('>i', raw[3:7])[0] == len(raw)
    assert struct.unpack('>h', raw[7:9])[0] == 16 and raw[10:12] == b'\x01\x00'
    envelope = raw[9]; identifier = struct.unpack('>i', raw[12:16])[0]
    if envelope in (3, 4):
        assert len(raw) == 16
        return dict(id=identifier, envelope=envelope, kind=None)
    cursor = Cursor(raw[16:]); value = node(cursor); cursor.done()
    return dict(id=identifier, envelope=envelope, **value)


def rows(path):
    return [line.split('\t') for line in path.read_text(encoding='utf-8').splitlines()]


def unhex(value):
    return bytes.fromhex(value).decode()


def verify(output):
    output = Path(output); actor = output / 'actor'
    phases = {direction: json.loads((actor / (direction + '-phase-one.json')).read_bytes()) for direction in ['commit', 'rollback']}
    by_xid = {value['xid']: value for value in phases.values()}
    assert len(by_xid) == 2 and len({value['branch_id'] for value in phases.values()}) == 2
    business_expected = {1: 100, 2: 200}
    state_report = []
    for direction in ['commit', 'rollback']:
        phase = phases[direction]; xid = phase['xid']; identifier = phase['id']; branch = phase['branch_id']
        assert phase['initial'] == business_expected[identifier] and phase['after'] == business_expected[identifier] - 7
        for stage in ['phase-one', 'final']:
            label = direction + '-' + stage
            globals_ = rows(output / (label + '-globals.stdout'))
            assert len(globals_) == (1 if direction == 'commit' else 2)
            revisions = {}
            for transaction, status, revision, xid_hex, payload_hex, checksum_hex in globals_:
                payload = bytes.fromhex(payload_hex); body = json.loads(payload)
                assert hashlib.sha256(payload).hexdigest() == checksum_hex.lower()
                assert body['xid'] == unhex(xid_hex) and body['transaction_id'] == int(transaction)
                assert body['status'] == int(status) and body['application_id'] == 'java-sdk' and body['transaction_service_group'] == 'interop'
                assert body['transaction_name'] == 'java-at-' + by_xid[body['xid']]['direction']
                revisions[body['xid']] = int(revision)
                if body['xid'] == xid:
                    assert int(status) == (1 if stage == 'phase-one' else 9 if direction == 'commit' else 11)
                    assert int(revision) == 3 if stage == 'phase-one' else int(revision) > 3
            receipts = rows(output / (label + '-receipts.stdout'))
            for identity, revision in revisions.items():
                group = [row for row in receipts if unhex(row[1]) == identity]
                assert sorted(int(row[3]) for row in group) == list(range(1, revision + 1))
                assert len({row[0] for row in group}) == revision and all(len(bytes.fromhex(row[2])) == 32 for row in group)
            branches = rows(output / (label + '-branches.stdout'))
            locks = rows(output / (label + '-locks.stdout')); claims = rows(output / (label + '-claims.stdout'))
            business = rows(output / (label + '-business.stdout'))
            values = {int(row[0]): int(row[1]) for row in business if len(row) == 2}
            undo = [row for row in business if len(row) == 5]
            if stage == 'phase-one':
                assert len(branches) == len(locks) == len(claims) == len(undo) == 1
                branch_row = branches[0]; payload = bytes.fromhex(branch_row[2]); body = json.loads(payload)
                assert hashlib.sha256(payload).hexdigest() == branch_row[3].lower()
                assert int(branch_row[0]) == body['branch_id'] == branch and unhex(branch_row[1]) == body['xid'] == xid
                assert body['branch_type'] == 0 and body['status'] == 2
                assert body['resource_id'] == phase['resource'] and body['client_id'] == 'java-rm-instance'
                assert body['lock_key'] == 'orders:' + str(identifier) and body['application_data'] is None
                assert unhex(locks[0][1]) == phase['resource'] and unhex(locks[0][2]) == 'orders'
                assert unhex(locks[0][3]) == str(identifier) and unhex(locks[0][4]) == xid
                assert int(claims[0][1]) == branch and unhex(claims[0][2]) == xid and claims[0][0] == locks[0][0]
                original = bytes.fromhex(undo[0][3]); recorded = bytes.fromhex(phase['undo_hex'])
                assert int(undo[0][0]) == branch and unhex(undo[0][1]) == xid and undo[0][4] == '0'
                assert original == recorded and unhex(undo[0][2]) == phase['undo_context']
                assert 'serializer=jackson' in phase['undo_context']
                document = json.loads(original)
                assert document['xid'] == xid and document['branchId'] == branch
                sql_undo = document['sqlUndoLogs'][1]
                assert len(sql_undo) == 1 and sql_undo[0]['tableName'] == 'orders' and sql_undo[0]['sqlType'] == 'UPDATE'
                for image_name, amount in [('beforeImage', phase['initial']), ('afterImage', phase['after'])]:
                    image = sql_undo[0][image_name]
                    assert image['tableName'] == 'orders' and image['rows'][0] == 'java.util.ArrayList'
                    assert len(image['rows'][1]) == 1
                    fields = image['rows'][1][0]['fields']
                    assert fields[0] == 'java.util.ArrayList'
                    columns = {field['name']: field for field in fields[1]}
                    assert set(columns) == {'id', 'amount'}
                    assert columns['id']['keyType'] == 'PRIMARY_KEY' and columns['id']['type'] == -5
                    assert columns['id']['value'] == ['java.lang.Long', identifier]
                    assert columns['amount']['type'] == 4 and columns['amount']['value'] == amount
                business_expected[identifier] -= 7
            else:
                assert not branches and not locks and not claims and not undo
                if direction == 'rollback': business_expected[identifier] += 7
                finished = json.loads((actor / (direction + '-finished.json')).read_bytes())
                assert finished['final'] == business_expected[identifier] and finished['undo_remaining'] == 0
            assert values == business_expected
            state_report.append(dict(direction=direction, stage=stage, global_revisions=revisions, business_values=values, undo_records=len(undo), branch_records=len(branches)))
    requests = {'client': {}, 'server': {}}; replies = {'client': {}, 'server': {}}
    history = {}; pairs = []; merged = 0; registrations = []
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
                    phase = by_xid[result['xid']]
                    assert child['name'] == 'java-at-' + phase['direction'] and child['timeout'] == 60000
                else:
                    phase = by_xid[child['xid']]
                if kind in (3, 5, 11, 13):
                    assert child['branch_type'] == 0
                if kind == 11:
                    assert child['resource'] == phase['resource'] and child['locks'] == 'orders:' + str(phase['id'])
                    assert json.loads(child['application_data']) == {'autoCommit': False} and result['branch_id'] == phase['branch_id']
                elif kind == 13:
                    assert child['branch_id'] == phase['branch_id'] and child['status'] == 2 and child['application_data'] == ''
                elif kind in (3, 5):
                    assert origin == 'server' and child['branch_id'] == result['branch_id'] == phase['branch_id']
                    assert child['resource'] == phase['resource'] and child['application_data'] == ''
                    assert result['xid'] == child['xid'] and result['status'] == (5 if kind == 3 else 8)
                    assert phase['direction'] == ('commit' if kind == 3 else 'rollback')
                elif kind in (7, 9, 15):
                    assert result['status'] == (9 if phase['direction'] == 'commit' else 11)
                pairs.append(dict(origin=origin, connection=key[0], parent=key[1], request=child, response=result))
    assert sorted(registrations) == [101, 103]
    assert len(pairs) == 12 and sorted(pair['request']['kind'] for pair in pairs) == [1, 1, 3, 5, 7, 9, 11, 11, 13, 13, 15, 15]
    assert merged == 10
    assert 'field_translation=false' in (actor / 'wire/bridge.txt').read_text()
    report = dict(status='JAVA250_RM_WIRE_SQL_VERIFIED', states=state_report, original_tm_rm_calls=10, actual_callbacks=2, merged_frames=merged, pairs=pairs)
    (output / 'wire-sql-verification.json').write_bytes((json.dumps(report, indent=2) + '\n').encode())
    return report
