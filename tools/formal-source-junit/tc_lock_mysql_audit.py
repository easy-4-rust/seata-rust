"""Verify actual lock matrix sources, receipts and independently selected SQL rows."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(value):
    return bytes.fromhex(value).decode('utf-8')


def lines(packet, name):
    return [row.split('\t') for row in (packet / name).read_text(encoding='utf-8').splitlines()]


def verify(packet):
    result = json.loads((packet / 'result.json').read_text(encoding='utf-8'))
    assert result['status'] == 'TC_STORE_MYSQL_EXECUTED' and len(result['runs']) == 8
    assert result['whole_plan_complete'] is False and result['standalone_tc_complete'] is False
    assert json.loads((packet / 'cleanup.json').read_text(encoding='utf-8'))['removed'] is True
    sources = json.loads((packet / 'source-inputs.json').read_text(encoding='utf-8'))
    with zipfile.ZipFile(packet / 'source-inputs.zip') as archive:
        assert set(archive.namelist()) == {row['path'] for row in sources}
        for row in sources:
            assert sha(archive.read(row['path'])) == row['sha256'] == sha((ROOT / row['path']).read_bytes())
    commands = json.loads((packet / 'commands.json').read_text(encoding='utf-8'))
    outcomes = []
    for version in ['1.99', '1.85']:
        assert ('rustc ' + version + '.') in (packet / ('rustc-' + version + '.stdout')).read_text(encoding='utf-8')
        for case, marker in [
            ('mysql_transaction_store', 'TC_STORE_DURABLE_CONDITIONS_REPLAY_CONCURRENCY_TOMBSTONE_VERIFIED'),
            ('mysql_commit_unknown', 'TC_STORE_ACTUAL_DURABLE_COMMIT_ACK_LOST_ORIGINAL_RECEIPT_RECONCILED'),
            ('mysql_global_locks', 'TC_AT_GLOBAL_ROW_LOCK_ATOMIC_COMPETITION_VERIFIED'),
            ('mysql_lock_commit_unknown', 'TC_AT_LOCK_BRANCH_RECEIPT_ACTUAL_COMMIT_ACK_LOST_RECONCILED'),
        ]:
            label = version + '-' + case
            command = next(row for row in commands if row['label'] == label)
            assert command['exit_code'] == 0
            assert command['argv'][-4:] == ['--', '--ignored', '--nocapture', '--test-threads=1']
            log = (packet / (label + '.stdout')).read_text(encoding='utf-8')
            assert marker in log and 'test result: ok. 1 passed;' in log
        physical = lines(packet, version + '-physical.stdout')
        globals_ = [row for row in physical if len(row) == 6]
        revisions = [row for row in physical if len(row) == 3]
        receipts = [row for row in physical if len(row) == 4]
        assert len(globals_) == 9 and len(revisions) == 11 and len(receipts) == 24 and physical[-1] == ['4']
        assert {int(row[0]) for row in globals_} == {2, 3, 4, 5, 900, 901, 1002, 2001, 2002}
        for row in globals_:
            raw = bytes.fromhex(row[4])
            assert sha(raw) == row[5].lower()
            value = json.loads(raw)
            assert value['xid'] == decode(row[3]) and value['transaction_id'] == int(row[0]) and value['status'] == int(row[1])
        revisions = {int(row[1]): int(row[2]) for row in revisions}
        assert revisions[1] == 5 and revisions[1001] == 6 and revisions[1002] == 3 and revisions[901] == 2
        receipts = {decode(row[0]): row for row in receipts}
        assert len(receipts) == 24 and len({'race-a', 'race-b'} & receipts.keys()) == 1
        for refused in ['wrong-owner-release', 'corrupt-release', 'missing-claim-update', 'orphan-claim-delete', 'malformed-locks']:
            assert refused not in receipts
        assert int(receipts['at-lost-ack-original'][3]) == 2
        assert int(receipts['delete-released-global'][3]) == 6
        winner = 2001 if 'race-a' in receipts else 2002
        assert revisions[winner] == 2 and revisions[4003 - winner] == 1
        branches = lines(packet, version + '-branches.stdout')
        assert {int(row[0]) for row in branches} == {10021, 10023, 9011, winner * 10 + 1}
        for row in branches:
            raw = bytes.fromhex(row[2])
            assert sha(raw) == row[3].lower()
            value = json.loads(raw)
            assert value['branch_id'] == int(row[0]) and value['xid'] == decode(row[1]) and value['branch_type'] == 0
        # 期望来自固定验收场景，不通过再次运行 Rust 解析器构造期望。
        expected = [
            ('resource-one', 'account', '0', 1002, 10021),
            ('resource-one', 'account', '1', 1002, 10021),
            ('resource-two', 'account', '1', 1002, 10023),
            ('resource-one', 'race', '1', winner, winner * 10 + 1),
            ('ack-resource', 'account', '1', 901, 9011),
            ('ack-resource', 'account', '2', 901, 9011),
        ]
        lock_map = {row[0].lower(): tuple(decode(value) for value in row[1:]) for row in lines(packet, version + '-locks.stdout')}
        claim_set = {(row[0].lower(), int(row[1]), decode(row[2])) for row in lines(packet, version + '-claims.stdout')}
        assert len(lock_map) == 6 and len(claim_set) == 6
        expected_claims = set()
        for resource, table, pk, owner, branch in expected:
            fields = [value.encode('utf-8') for value in [resource, table, pk]]
            key = sha(b''.join(len(value).to_bytes(8, 'big') + value for value in fields))
            xid = '127.0.0.1:8091:' + str(owner)
            assert lock_map[key] == (resource, table, pk, xid)
            expected_claims.add((key, branch, xid))
        assert claim_set == expected_claims
        outcomes.append(dict(version=version, race_winner=winner, globals=9, revisions=11, receipts=24, branches=4, locks=6, claims=6))
    return dict(status='TC_LOCK_MYSQL_AUDITED', runtime_cases=8, verified_source_files=len(sources), physical=outcomes,
                owned_container_removed=True, standalone_tc_complete=False, whole_plan_complete=False)


def main():
    packet = ROOT / sys.argv[1]
    report = verify(packet)
    for version in ['199', '185']:
        for kind in ['clippy', 'default']:
            path = Path('D:/codex-builds') / ('tc-lock-' + kind + '-' + version + '.log')
            raw = path.read_bytes()
            text = raw.decode('utf-8', errors='replace')
            assert 'error:' not in text and 'FAILED' not in text
            assert ('Finished `dev` profile' if kind == 'clippy' else 'Doc-tests seata_server') in text
            (packet / ('verification-' + path.name)).write_bytes(raw)
    assert not subprocess.check_output(['git', 'diff', '--name-only', '6574d96feee3e112fd775a87757acc85776647db', '--', 'crates', 'third_party', 'Cargo.toml', 'Cargo.lock'], cwd=ROOT).strip()
    report['existing_client_rm_dependencies_unchanged'] = True
    (packet / 'audit.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    catalog = [dict(path=p.relative_to(packet).as_posix(), sha256=sha(p.read_bytes())) for p in sorted(packet.rglob('*')) if p.is_file() and p.name != 'catalog.json']
    (packet / 'catalog.json').write_text(json.dumps(catalog, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
