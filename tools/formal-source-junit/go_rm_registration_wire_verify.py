"""Independent decoder for the original shared-channel RM registration baseline."""
import json
from pathlib import Path
import struct
from java250_tm_wire_verify import Cursor


def decode(path):
    raw = path.read_bytes()
    assert raw[:3] == b'\xda\xda\x01' and struct.unpack('>i', raw[3:7])[0] == len(raw)
    assert raw[7:9] == b'\x00\x10' and raw[10:12] == b'\x01\x00'
    row = dict(connection=int(path.name.split('-')[0]), id=struct.unpack('>i', raw[12:16])[0],
               envelope=raw[9], filename=path.name)
    if raw[9] in (3, 4):
        assert len(raw) == 16
        return row
    cursor = Cursor(raw[16:]); kind = cursor.number('>H'); row['kind'] = kind
    if kind in (101, 103):
        row.update(version=cursor.string(), application=cursor.string(), group=cursor.string(), extra=cursor.string())
        if kind == 103:
            length = cursor.number('>i'); row['resource'] = cursor.take(length).decode()
    elif kind in (102, 104):
        row['identified'] = cursor.number('>B'); assert row['identified'] in (0, 1)
        row['version'] = cursor.string()
    else:
        raise AssertionError('baseline must not send business transactions: ' + str(kind))
    cursor.done(); return row


def verify(directory):
    directory = Path(directory)
    requests = {}; responses = {}
    for path in sorted((directory / 'bridge/wire').glob('*.bin')):
        row = decode(path)
        if 'kind' not in row: continue
        key = row['connection'], row['id']
        if '-client-' in path.name:
            assert row['envelope'] in (0, 2) and key not in requests
            requests[key] = row
        else:
            assert row['envelope'] == 1 and key not in responses
            responses[key] = row
    rm = [(key, row) for key, row in requests.items() if row['kind'] == 103]
    assert len(rm) == 1
    key, registration = rm[0]; reply = responses[key]
    assert registration['envelope'] == 0 and registration['version'] == '1.5.2'
    assert registration['application'] == 'go-sdk' and registration['group'] == 'go_interop'
    assert reply['kind'] == 104 and reply['identified'] == 0
    tm = [(k, row) for k, row in requests.items() if row['kind'] == 101 and k[0] == key[0]]
    assert len(tm) == 1
    tm_key, tm_request = tm[0]; tm_reply = responses[tm_key]
    assert tm_request['envelope'] == 2 and tm_request['version'] == '1.1.0'
    assert tm_request['application'] == registration['application'] and tm_request['group'] == registration['group']
    assert tm_reply['kind'] == 102 and tm_reply['identified'] == 1
    assert tm_key[1] < key[1]
    config = json.loads((directory / 'tc-config.json').read_bytes()); credentials = config['credentials']
    assert len(credentials) == 2 and {row['role'] for row in credentials} == {'tm', 'rm'}
    assert len({row['client_id'] for row in credentials}) == 2
    assert len({row['peer_certificate_sha256'] for row in credentials}) == 1
    resource = next(row for row in credentials if row['role'] == 'rm')['resources']
    assert resource == [dict(branch_type='at', resource_id=registration['resource'])]
    result = json.loads((directory / 'actor/open-result.json').read_bytes())
    assert result == dict(sql_open_returned_nil=True, database_opened=True)
    assert 'ORIGINAL_GO_RM_REGISTRATION_REJECTED_AFTER_SQL_OPEN_NIL' in (directory / 'go-actor.stderr').read_text()
    assert json.loads((directory / 'go-actor-exit.json').read_bytes())['exit_code'] != 0
    assert (directory / 'physical.stdout').read_text().splitlines() == ['0', '0', '0', '0', '0', '100']
    assert 'SELECT VERSION()' in (directory / 'mysql-query-audit.stdout').read_text()
    report = dict(status='ORIGINAL_GO_RM_SHARED_CHANNEL_BASELINE_REJECTED',
        same_connection=key[0], tm_identified=True, rm_identified=False, sql_open_returned_nil=True,
        tm=tm_request, rm=registration, response=reply, whole_plan_complete=False, go_rm_complete=False)
    (directory / 'wire-sql-verification.json').write_bytes((json.dumps(report, indent=2) + '\n').encode())
    return report
