"""Verify native, unpatched Go TM traffic against Java V1 fields and physical SQL."""
import hashlib
import json
from pathlib import Path
import re
import tarfile
from java250_rm_wire_verify import frame


def verify(directory):
    directory = Path(directory)
    original_version = []
    with tarfile.open(directory / 'original-go.tar.gz', 'r:gz') as archive:
        for member in archive:
            if member.isfile() and '/pkg/constant/' in member.name and member.name.endswith('.go'):
                original_version.extend(re.findall(r'SeataVersion\s*=\s*"([^"]+)"', archive.extractfile(member).read().decode()))
    assert len(original_version) == 1
    transactions = json.loads((directory / 'actor/transactions.json').read_bytes())
    assert len(transactions) == 2 and {row['direction'] for row in transactions} == {'commit', 'rollback'}
    identities = {row['xid']: row for row in transactions}
    assert len(identities) == 2 and all(row['status'] == (9 if row['direction'] == 'commit' else 11) for row in transactions)
    requests = {}; replies = {}; response_files = {}; heartbeat_requests = set(); heartbeat_replies = set()
    for path in sorted((directory / 'bridge/wire').glob('*.bin')):
        connection, origin, _ = path.stem.split('-')
        value = frame(path); key = (int(connection), value['id'])
        if value['envelope'] in (3, 4):
            if value['envelope'] == 3:
                assert origin == 'client' and key not in heartbeat_requests; heartbeat_requests.add(key)
            else:
                assert origin == 'server' and key not in heartbeat_replies; heartbeat_replies.add(key)
            continue
        if origin == 'client':
            assert value['envelope'] in (0, 2) and key not in requests; requests[key] = value
        else:
            assert value['envelope'] == 1 and key not in replies; replies[key] = value; response_files[key] = path.name
    assert len(requests) == 7 and requests.keys() == replies.keys()
    registrations = []; pairs = []; beginnings = set()
    for key, request in requests.items():
        response = replies[key]
        assert response['kind'] == request['kind'] + 1
        if request['kind'] == 101:
            assert request['envelope'] == 2 and request['version'] == original_version[0]
            assert request['application'] == 'go-sdk' and request['group'] == 'go_interop'
            registrations.append(response_files[key]); continue
        assert request['envelope'] == 0
        if request['kind'] == 1:
            xid = response['xid']; assert xid in identities and xid not in beginnings; beginnings.add(xid)
            assert request['name'] == 'go-native-' + identities[xid]['direction'] and request['timeout'] == 60000
        else:
            xid = request['xid']; assert xid in identities
            assert response['status'] == identities[xid]['status']
        pairs.append(dict(connection=key[0], request_id=key[1], request=request, response=response))
    assert len(registrations) == 1 and beginnings == identities.keys()
    assert sorted(pair['request']['kind'] for pair in pairs) == [1, 1, 7, 9, 15, 15]
    assert heartbeat_replies <= heartbeat_requests
    barrier = json.loads((directory / 'registration-barrier.json').read_bytes())
    assert barrier['actual_response_files'] == registrations
    rows = [line.split('\t') for line in (directory / 'physical.stdout').read_text(encoding='utf-8').splitlines()]
    globals_ = [row for row in rows if len(row) == 6]; receipts = [row for row in rows if len(row) == 4]
    assert len(globals_) == 2 and len(receipts) == 6
    assert [row for row in rows if len(row) == 1] == [['0'], ['0'], ['0']]
    found = set()
    for transaction_id, status, revision, xid_hex, payload_hex, checksum_hex in globals_:
        xid = bytes.fromhex(xid_hex).decode(); payload = bytes.fromhex(payload_hex); body = json.loads(payload)
        assert xid in identities and xid not in found; found.add(xid)
        assert hashlib.sha256(payload).hexdigest() == checksum_hex.lower()
        assert body['xid'] == xid and body['transaction_id'] == int(transaction_id)
        assert body['status'] == int(status) == identities[xid]['status'] and revision == '3'
        assert body['application_id'] == 'go-sdk' and body['transaction_service_group'] == 'go_interop'
        assert body['transaction_name'] == 'go-native-' + identities[xid]['direction'] and body['timeout'] == 60000
        group = [row for row in receipts if bytes.fromhex(row[1]).decode() == xid]
        assert sorted(int(row[3]) for row in group) == [1, 2, 3]
        assert len({row[0] for row in group}) == 3 and all(len(bytes.fromhex(row[2])) == 32 for row in group)
    assert found == identities.keys()
    assert 'field_translation=false' in (directory / 'bridge/wire/bridge.txt').read_text()
    report = dict(status='ORIGINAL_GO_TM_WIRE_SQL_VERIFIED', native_wire_version=original_version[0],
        transactions=2, tm_calls=6, registration_oneway=1, receipts=6,
        heartbeat_requests=len(heartbeat_requests), heartbeat_responses=len(heartbeat_replies), pairs=pairs)
    (directory / 'wire-sql-verification.json').write_bytes((json.dumps(report, indent=2) + '\n').encode())
    return report
