"""Check executed source, actual test logs and independently selected physical rows."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify(packet):
    result = json.loads((packet / 'result.json').read_text())
    assert result['status'] == 'TC_STORE_MYSQL_EXECUTED'
    assert result['whole_plan_complete'] is False
    assert result['standalone_tc_complete'] is False
    assert json.loads((packet / 'cleanup.json').read_text())['removed'] is True
    sources = json.loads((packet / 'source-inputs.json').read_text())
    with zipfile.ZipFile(packet / 'source-inputs.zip') as archive:
        assert set(archive.namelist()) == {row['path'] for row in sources}
        for row in sources:
            assert digest(archive.read(row['path'])) == row['sha256']
            assert digest((ROOT / row['path']).read_bytes()) == row['sha256']
    commands = json.loads((packet / 'commands.json').read_text())
    for version in ['1.99', '1.85']:
        assert ('rustc ' + version + '.') in (packet / ('rustc-' + version + '.stdout')).read_text()
        for case, marker in [
            ('mysql_transaction_store', 'TC_STORE_DURABLE_CONDITIONS_REPLAY_CONCURRENCY_TOMBSTONE_VERIFIED'),
            ('mysql_commit_unknown', 'TC_STORE_ACTUAL_DURABLE_COMMIT_ACK_LOST_ORIGINAL_RECEIPT_RECONCILED'),
        ]:
            label = version + '-' + case
            command = next(row for row in commands if row['label'] == label)
            assert command['exit_code'] == 0
            assert command['argv'][-4:] == ['--', '--ignored', '--nocapture', '--test-threads=1']
            log = (packet / (label + '.stdout')).read_text()
            assert marker in log and 'test result: ok. 1 passed;' in log
        lines = [line.split('\t') for line in (packet / (version + '-physical.stdout')).read_text().splitlines()]
        assert len(lines) == 22
        globals_, revisions, receipts, branch_count = lines[:5], lines[5:11], lines[11:21], lines[21]
        assert [int(row[0]) for row in globals_] == [2, 3, 4, 5, 900]
        assert [int(row[1]) for row in globals_] == [9, 5, 20, 1, 1]
        for row in globals_:
            transaction_id, status, revision = map(int, row[:3])
            xid = bytes.fromhex(row[3]).decode()
            payload = bytes.fromhex(row[4])
            assert digest(payload) == row[5].lower()
            value = json.loads(payload)
            assert value['transaction_id'] == transaction_id and value['status'] == status
            assert value['xid'] == xid and revision == 1
            assert value['application_id'] is None
            if transaction_id != 900:
                assert value['transaction_service_group'] == ''
                assert value['transaction_name'] == '事务🌱'
                assert value['application_data'] == '{"精度":1.23000000000000000001}'
        assert [(int(row[1]), int(row[2])) for row in revisions] == [(1, 5), (2, 1), (3, 1), (4, 1), (5, 1), (900, 1)]
        receipt_map = {bytes.fromhex(row[0]).decode(): row for row in receipts}
        assert len(receipt_map) == 10 and branch_count == ['0']
        assert int(receipt_map['create-one'][3]) == 1
        assert int(receipt_map['remove-global'][3]) == 5
        assert int(receipt_map['lost-ack-original'][3]) == 1
        assert 'repair-without-proof' not in receipt_map
        assert len({'concurrent-a', 'concurrent-b'} & receipt_map.keys()) == 1
        assert all(len(bytes.fromhex(row[2])) == 32 for row in receipts)
    return {'runtime_cases': 4, 'verified_source_files': len(sources), 'physical_globals_per_version': 5,
            'revision_rows_per_version': 6, 'receipt_rows_per_version': 10, 'owned_container_removed': True}


def main():
    packet = ROOT / sys.argv[1]
    evidence = verify(packet)
    regression = {}
    for version in ['199', '185']:
        for kind in ['clippy', 'workspace']:
            path = Path('D:/codex-builds') / ('tc-store-' + kind + '-' + version + '.log')
            raw = path.read_bytes()
            text = raw.decode('utf-8', errors='replace')
            assert 'error:' not in text and 'FAILED' not in text
            if kind == 'workspace':
                counts = re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;', text)
                assert counts and 'Doc-tests ' in text
                regression[version] = {'passed': sum(int(row[0]) for row in counts),
                                       'ignored': sum(int(row[2]) for row in counts), 'test_suites': len(counts)}
            else:
                assert 'Finished `dev` profile' in text
            (packet / ('verification-' + path.name)).write_bytes(raw)
    old_sources = subprocess.check_output(['git', 'diff', '--name-only', '771613d63444357fd1e3b0b08a9e241b871a58cd', '--', 'crates', 'third_party'], cwd=ROOT)
    assert not old_sources.strip(), 'Existing client/RM/adapter production changed'
    report = dict(status='TC_STORE_MYSQL_AUDITED', **evidence, regression=regression,
                  existing_client_rm_sources_unchanged=True, whole_plan_complete=False, standalone_tc_complete=False)
    (packet / 'audit.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    catalog = [dict(path=p.relative_to(packet).as_posix(), sha256=digest(p.read_bytes()))
               for p in sorted(packet.rglob('*')) if p.is_file() and p.name != 'catalog.json']
    (packet / 'catalog.json').write_text(json.dumps(catalog, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
