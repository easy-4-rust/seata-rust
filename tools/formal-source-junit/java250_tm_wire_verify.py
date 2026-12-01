"""Independent bounded decoder for the executed original-Java TM success profile."""
import hashlib
import json
import struct
from pathlib import Path


class Cursor:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, count):
        assert 0 <= count <= len(self.data) - self.pos
        value = self.data[self.pos:self.pos + count]
        self.pos += count
        return value

    def number(self, fmt):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]

    def string(self):
        size = self.number('>h')
        assert size >= 0
        return self.take(size).decode('utf-8')

    def done(self):
        assert self.pos == len(self.data)


def node(cursor):
    kind = cursor.number('>H')
    row = dict(kind=kind)
    if kind in (59, 60):
        content = Cursor(cursor.take(cursor.number('>i')))
        count = content.number('>h')
        assert 0 < count <= 128
        row['children'] = [node(content) for _ in range(count)]
        if kind == 59:
            row['ids'] = [content.number('>i') for _ in range(count)]
            assert len(set(row['ids'])) == count
        content.done()
    elif kind == 1:
        row['timeout'] = cursor.number('>i')
        row['name'] = cursor.string()
    elif kind in (7, 9, 15):
        row['xid'] = cursor.string()
        row['extra'] = cursor.string()
    elif kind in (2, 8, 10, 16):
        assert cursor.number('>B') == 1, 'failed response in success profile'
        assert cursor.number('>B') == 0, 'unexpected transaction exception'
        if kind == 2:
            row['xid'] = cursor.string()
            row['extra'] = cursor.string()
        else:
            row['status'] = cursor.number('>B')
    else:
        raise AssertionError('unexpected TM message ' + str(kind))
    return row


def frame(path):
    data = path.read_bytes()
    assert data[:3] == b'\xda\xda\x01'
    assert struct.unpack('>i', data[3:7])[0] == len(data)
    head = struct.unpack('>h', data[7:9])[0]
    assert head == 16 and data[10:12] == b'\x01\x00'
    identifier = struct.unpack('>i', data[12:16])[0]
    kind = struct.unpack('>H', data[head:head + 2])[0]
    if kind in (101, 102):
        return dict(id=identifier, envelope=data[9], kind=kind)
    cursor = Cursor(data[head:])
    value = node(cursor)
    cursor.done()
    return dict(id=identifier, envelope=data[9], **value)


def verify(output, merged):
    output = Path(output)
    actor = output / 'actor'
    sequential = (actor / 'transactions.txt').read_text().splitlines()
    assert len(sequential) == 2
    expected = dict(zip(sequential, (9, 11)))
    concurrent = (actor / 'concurrent.txt').read_text().splitlines()
    assert len(concurrent) == 8
    for ordinal, line in enumerate(concurrent):
        number, xid, status = line.split('|')
        assert int(number) == ordinal
        assert status == ('Committed' if ordinal % 2 == 0 else 'Rollbacked')
        assert xid not in expected
        expected[xid] = 9 if ordinal % 2 == 0 else 11
    requests = {}
    replies = {}
    history = {}
    widths = []
    pairs = []
    for direction, destination in [('client', requests), ('server', replies)]:
        paths = sorted((actor / 'wire').glob('*-' + direction + '-*.bin'),
                       key=lambda p: (int(p.name.split('-')[0]), int(p.stem.split('-')[2])))
        for path in paths:
            connection = int(path.name.split('-')[0])
            value = frame(path)
            key = (connection, value['id'])
            assert key not in destination
            destination[key] = value
            if direction == 'client':
                ids = [value['id']] + value.get('ids', [])
                used = history.setdefault(connection, set())
                assert len(set(ids)) == len(ids) and not used.intersection(ids)
                used.update(ids)
    assert requests.keys() == replies.keys()
    begins = []
    for key, request in requests.items():
        reply = replies[key]
        assert reply['envelope'] == 1
        if request['kind'] == 101:
            assert request['envelope'] == 0 and reply['kind'] == 102
            continue
        if merged:
            assert request['envelope'] == 2 and request['kind'] == 59 and reply['kind'] == 60
            children, results = request['children'], reply['children']
            assert len(children) == len(results)
            widths.append(len(children))
        else:
            assert request['envelope'] == 0 and request['kind'] != 59
            children, results = [request], [reply]
        for child, result in zip(children, results):
            assert result['kind'] == child['kind'] + 1
            if child['kind'] == 1:
                assert child['timeout'] == 60000 and result['xid'] in expected
                begins.append(result['xid'])
            else:
                assert child['xid'] in expected and result['status'] == expected[child['xid']]
            pairs.append(dict(connection=key[0], parent=key[1], request=child, response=result))
    assert len(pairs) == 30 and len(begins) == len(set(begins)) == 10
    if merged:
        assert max(widths) > 1, 'no actual multi-child SDK frame observed'
    rows = [line.split('\t') for line in (output / 'physical.stdout').read_text().splitlines()]
    globals_ = [row for row in rows if len(row) == 6]
    receipts = [row for row in rows if len(row) == 4]
    assert len(globals_) == 10 and len(receipts) == 30
    assert [row for row in rows if len(row) == 1] == [['0'], ['0'], ['0']]
    seen = set()
    for identifier, status, revision, xid_hex, payload_hex, checksum_hex in globals_:
        xid = bytes.fromhex(xid_hex).decode()
        payload = bytes.fromhex(payload_hex)
        assert hashlib.sha256(payload).hexdigest() == checksum_hex.lower()
        body = json.loads(payload)
        assert xid not in seen and expected[xid] == int(status) == body['status']
        seen.add(xid)
        assert body['xid'] == xid and body['transaction_id'] == int(identifier) and revision == '3'
        assert body['application_id'] == 'java-sdk' and body['transaction_service_group'] == 'interop'
    assert seen == expected.keys()
    for operation, xid_hex, digest, revision in receipts:
        assert bytes.fromhex(xid_hex).decode() in expected and len(bytes.fromhex(digest)) == 32
        assert int(revision) in (1, 2, 3) and bytes.fromhex(operation)
    assert 'field_translation=false' in (actor / 'wire/bridge.txt').read_text()
    result = dict(status='VERIFIED', transactions=10, requests=30, receipts=30,
                  actual_merge_widths=widths, maximum_merge_width=max(widths, default=0), pairs=pairs)
    (output / 'wire-sql-verification.json').write_bytes((json.dumps(result, indent=2) + '\n').encode())
    return result
