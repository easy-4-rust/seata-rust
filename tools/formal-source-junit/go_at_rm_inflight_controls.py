"""Isolated evidence mutations for the in-flight UPDATE interruption checker; no live injection."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import uuid
from go_at_rm_inflight_wire_verify import verify
from java250_rm_wire_verify import frame


def main():
    original = Path(sys.argv[1]).resolve(); work = Path('D:/codex-builds') / ('go-inflight-checker-' + uuid.uuid4().hex[:12]); work.mkdir()
    for name in ['actor', 'bridge']: shutil.copytree(original / name, work / name)
    for pattern in ['*.stdout', '*.json']:
        for path in original.glob(pattern): shutil.copyfile(path, work / path.name)
    proof = verify(work); controls = []

    def rejected(name, changes):
        prior = {p: p.read_bytes() for p in changes}
        try:
            for path, raw in changes.items(): path.write_bytes(raw)
            try: verify(work)
            except (AssertionError, KeyError): controls.append(name)
            else: raise AssertionError('checker accepted corruption: ' + name)
        finally:
            for path, raw in prior.items(): path.write_bytes(raw)

    def group_change(label, group, transform):
        path = work / (label + '-' + group + '.stdout'); values = [line.split(b'\t') for line in path.read_bytes().splitlines()]
        changed = [b'\t'.join(transform(row)) for row in values]
        snapshot = work / (label + '-snapshot.stdout'); iterator = iter(changed); raw = []
        for line in snapshot.read_bytes().splitlines():
            key, value = line.split(b'\t', 1)
            raw.append(key + b'\t' + (next(iterator) if key.decode() == group else value))
        return {path: b''.join(v + b'\n' for v in changed), snapshot: b''.join(v + b'\n' for v in raw)}

    callback = next(p for p in (work / 'bridge/wire').glob('*-client-*.bin') if frame(p).get('kind') == 6)
    value = frame(callback); raw = callback.read_bytes(); offset = 22 + len(value['xid'].encode())
    changed = raw[:offset] + (value['branch_id'] + 1).to_bytes(8, 'big') + raw[offset + 8:]
    rejected('wrong_callback_branch', {callback: changed, callback.parent / 'delivered' / callback.name: changed})
    rejected('physical_checksum', group_change('rollback-phase-one', 'globals', lambda r: r[:-1] + [b'0' * 64]))
    phase_path = work / 'actor/rollback-phase-one.json'; phase = json.loads(phase_path.read_bytes()); undo = json.loads(bytes.fromhex(phase['undo_hex']))
    next(f for f in undo['sqlUndoLogs'][0]['beforeImage']['rows'][0]['fields'] if f['name'] == 'amount')['value'] = 201
    changed = json.dumps(undo, separators=(',', ':')).encode(); phase['undo_hex'] = changed.hex(); phase['undo_sha256'] = hashlib.sha256(changed).hexdigest()
    mutations = {phase_path: json.dumps(phase).encode()}
    for stage in ['phase-one', 'waiting', 'crashed']:
        mutations.update(group_change('rollback-' + stage, 'business', lambda r: r[:3] + [changed.hex().upper().encode()] + r[4:] if len(r) == 5 else r))
    rejected('coherent_undo_before_image', mutations)
    query = work / 'mysql-query-audit.stdout'; lines = query.read_bytes().splitlines()
    old_thread = proof['sql_transactions']['abandoned_compensation']['thread_id']; new_thread = proof['sql_transactions']['committed_compensation']['thread_id']
    for name, operation in [('missing_locked_undo_read', 'read'), ('undo_delete_separate_transaction', 'delete')]:
        changed = list(lines); found = False
        for i, line in enumerate(lines):
            row = line.split(b'\t'); statement = bytes.fromhex(row[2].decode())
            if int(row[0]) != new_thread or row[1] == b'Prepare': continue
            if operation == 'read' and statement.startswith(b'SELECT `branch_id`,`xid`,`context`,`rollback_info`,`log_status` FROM undo_log '):
                assert not found and statement.endswith(b' FOR UPDATE'); row[2] = statement.removesuffix(b' FOR UPDATE').hex().encode(); found = True
            elif operation == 'delete' and statement.upper().startswith(b'DELETE FROM UNDO_LOG '):
                assert not found; row[0] = b'999998'; found = True
            changed[i] = b'\t'.join(row)
        assert found; rejected(name, {query: b'\n'.join(changed) + b'\n'})
    wait_path = work / 'rollback-wait.json'; wait = json.loads(wait_path.read_bytes()); wait['fields'][1] = str(int(wait['fields'][1]) + 999)
    rejected('wrong_waiting_blocker', {wait_path: json.dumps(wait).encode()})
    wait = json.loads(wait_path.read_bytes()); wait['fields'][3] = b'SELECT amount,id FROM business.orders WHERE id=2 FOR UPDATE'.hex()
    commands_path = work / 'commands.json'; commands = json.loads(commands_path.read_bytes())
    observed = [r for r in commands if r['label'].startswith('rollback-wait-check-')][-1]
    rejected('waiting_select_instead_of_update', {wait_path: json.dumps(wait).encode(), work / (observed['label'] + '.stdout'): ('\t'.join(wait['fields']) + '\n').encode()})
    granted = work / 'rollback-waiting-undo-locks.stdout'; records = [line.split(b'\t') for line in granted.read_bytes().splitlines()]
    rejected('missing_granted_undo_lock', {granted: b''.join(b'\t'.join(r) + b'\n' for r in records if r[2] != b'RECORD')})
    rejected('different_granted_transaction', {granted: b''.join(b'\t'.join(r[:1] + [b'999999'] + r[2:]) + b'\n' for r in records)})
    old_update = next(i for i, line in enumerate(lines) if int(line.split(b'\t')[0]) == old_thread and line.split(b'\t')[1] != b'Prepare' and bytes.fromhex(line.split(b'\t')[2].decode()).startswith(b'UPDATE `business`.`orders` SET amount = 200'))
    committed = lines[:old_update + 1] + [(str(old_thread) + '\tQuery\t' + b'COMMIT'.hex()).encode()] + lines[old_update + 1:]
    rejected('old_transaction_committed', {query: b'\n'.join(committed) + b'\n'})
    new_update = next(i for i, line in enumerate(lines) if int(line.split(b'\t')[0]) == new_thread and line.split(b'\t')[1] != b'Prepare' and bytes.fromhex(line.split(b'\t')[2].decode()).startswith(b'UPDATE `business`.`orders` SET amount = 200'))
    duplicate = lines[:new_update + 1] + [lines[new_update]] + lines[new_update + 1:]
    rejected('duplicate_committed_compensation', {query: b'\n'.join(duplicate) + b'\n'})
    process_path = work / 'sdk-processes.json'; processes = json.loads(process_path.read_bytes()); processes[1]['pid'] = processes[0]['pid']
    rejected('same_old_new_pid', {process_path: json.dumps(processes).encode()})
    recovered = next(p for p in json.loads(process_path.read_bytes()) if p['mode'] == 'recover')
    connection = int(json.loads((work / (recovered['label'] + '-102.json')).read_bytes())['response_files'][0].split('-')[0])
    wire = work / 'bridge/wire'; begin = next(p for p in wire.glob('*-client-*.bin') if frame(p).get('kind') == 1)
    response = next(p for p in wire.glob('*-server-*.bin') if frame(p).get('kind') == 2 and p.name.split('-')[0] == begin.name.split('-')[0] and frame(p)['id'] == frame(begin)['id'])
    added = []
    try:
        for origin, path in [('client', begin), ('server', response)]:
            raw = path.read_bytes(); raw = raw[:12] + (65000).to_bytes(4, 'big') + raw[16:]
            for parent in [wire, wire / 'delivered']:
                target = parent / (str(connection) + '-' + origin + '-999991.bin'); assert not target.exists(); target.write_bytes(raw); added.append(target)
        try: verify(work)
        except AssertionError: controls.append('recover_process_begin')
        else: raise AssertionError('checker accepted recovery Begin')
    finally:
        for path in added: path.unlink()
    processes = json.loads(process_path.read_bytes()); swapped = {}
    for kind in [102, 104]:
        a = work / (processes[0]['label'] + '-' + str(kind) + '.json'); b = work / (processes[1]['label'] + '-' + str(kind) + '.json')
        first = json.loads(a.read_bytes()); second = json.loads(b.read_bytes()); first['response_files'], second['response_files'] = second['response_files'], first['response_files']
        swapped[a] = json.dumps(first).encode(); swapped[b] = json.dumps(second).encode()
    rejected('swapped_process_connections', swapped)
    commands = json.loads(commands_path.read_bytes()); record = next(r for r in commands if r['label'] == 'rollback-crashed-snapshot')
    record['argv'][-1] = record['argv'][-1].replace('START TRANSACTION WITH CONSISTENT SNAPSHOT; ', '')
    rejected('snapshot_without_consistent_transaction', {commands_path: json.dumps(commands).encode()})
    crash_path = work / 'rollback-sdk-crash.json'; crash = json.loads(crash_path.read_bytes()); crash['tc_after']['State']['StartedAt'] += 'changed'
    rejected('tc_restarted', {crash_path: json.dumps(crash).encode()})
    verify(work); assert len(controls) == 16 and len(set(controls)) == 16
    (original / 'verifier-negative-controls.json').write_bytes((json.dumps(dict(kind='offline copied evidence only', all_rejected=True, controls=controls,
        tool_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()), indent=2) + '\n').encode())
    print('GO_AT_RM_INFLIGHT_CONTROLS_PASS', controls)


if __name__ == '__main__':
    main()
