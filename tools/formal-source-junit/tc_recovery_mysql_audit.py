"""Audit executed recovery source and independently selected persistent state."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(packet, name):
    return (packet / name).read_text(encoding='utf-8')


def rows(packet, name):
    return [line.split('\t') for line in read(packet, name).splitlines()]


def decode(value):
    return bytes.fromhex(value).decode('utf-8')


def verify(packet):
    result = json.loads(read(packet, 'result.json'))
    assert len(result['runs']) == 10 and all(row['passed'] for row in result['runs'])
    assert result['whole_plan_complete'] is False and result['standalone_tc_complete'] is False
    assert json.loads(read(packet, 'cleanup.json'))['removed'] is True
    sources = json.loads(read(packet, 'source-inputs.json'))
    with zipfile.ZipFile(packet / 'source-inputs.zip') as archive:
        assert set(archive.namelist()) == {row['path'] for row in sources}
        for row in sources:
            assert sha(archive.read(row['path'])) == row['sha256'] == sha((ROOT / row['path']).read_bytes())
    commands = json.loads(read(packet, 'commands.json'))
    expected = {3001:(2,1), 3101:(9,9), 3102:(11,9), 3103:(13,8), 3104:(9,8), 3105:(12,5),
                3106:(9,5), 3107:(5,3), 3108:(11,6), 3109:(1,3), 3110:(19,3), 3111:(9,8), 3112:(20,4)}
    report = []
    for version in ['1.99', '1.85']:
        assert ('rustc ' + version + '.') in read(packet, 'rustc-' + version + '.stdout')
        for test in ['mysql_transaction_store', 'mysql_commit_unknown', 'mysql_global_locks', 'mysql_lock_commit_unknown', 'mysql_recovery_engine']:
            label = version + '-' + test
            assert next(row for row in commands if row['label'] == label)['exit_code'] == 0
            assert 'test result: ok. 1 passed;' in read(packet, label + '.stdout')
        log = read(packet, version + '-mysql_recovery_engine.stdout')
        for marker in ['TC_RECOVERY_PHASE_FREEZE_VERIFIED', 'TC_RECOVERY_NATIVE_ORDER_REOPEN_RETRY_FAILURE_CANCEL_LOCKS_VERIFIED', 'TC_ORIGINAL_DUPLICATE_SHARED_LOCK_UPGRADE_1213_REPRODUCED']:
            assert marker in log
        physical = rows(packet, version + '-physical.stdout')
        globals_ = [row for row in physical if len(row) == 6]
        revisions = [row for row in physical if len(row) == 3]
        receipts = [row for row in physical if len(row) == 4]
        assert len(globals_) == 22 and len(revisions) == 24 and len(receipts) == 96 and physical[-1] == ['9']
        current = {}
        for row in globals_:
            raw = bytes.fromhex(row[4])
            assert sha(raw) == row[5].lower()
            value = json.loads(raw)
            assert value['transaction_id'] == int(row[0]) and value['status'] == int(row[1]) and value['xid'] == decode(row[3])
            if int(row[0]) >= 3000:
                current[int(row[0])] = (int(row[1]), int(row[2]))
        assert current == expected
        receipt_map = {decode(row[0]): row for row in receipts}
        assert len(receipt_map) == 96 and 'late-registration' not in receipt_map
        assert 'stop-during-callback' in receipt_map
        recovery_receipts = {key: row for key, row in receipt_map.items() if key.startswith('r:')}
        assert len(recovery_receipts) == 32
        for key, row in recovery_receipts.items():
            _, xid_hash, revision, kind, branch = key.split(':')
            assert xid_hash == sha(bytes.fromhex(row[1])) and int(row[3]) == int(revision) + 1
            assert len(key.encode()) <= 128 and len(bytes.fromhex(row[2])) == 32
            assert kind in ['branch-result', 'branch-remove', 'global-status']
            assert (int(branch) == 0) == (kind == 'global-status')
        branches = rows(packet, version + '-branches.stdout')
        retained = {}
        for row in branches:
            raw = bytes.fromhex(row[2]); value = json.loads(raw)
            assert sha(raw) == row[3].lower() and value['branch_id'] == int(row[0]) and value['xid'] == decode(row[1])
            if int(row[0]) >= 30000:
                retained[int(row[0])] = value['status']
        assert retained == {31051:10, 31071:14, 31091:1, 31101:1, 31121:1}
        locks = rows(packet, version + '-locks.stdout'); claims = rows(packet, version + '-claims.stdout')
        assert len(locks) == 11 and len(claims) == 11
        by_key = {row[0].lower(): row for row in locks}
        for row in locks:
            fields = [bytes.fromhex(value) for value in row[1:4]]
            assert sha(b''.join(len(value).to_bytes(8,'big') + value for value in fields)) == row[0].lower()
        for branch in retained:
            fields = [b'recovery-resource', b'account', str(branch).encode()]
            key = sha(b''.join(len(value).to_bytes(8,'big') + value for value in fields))
            xid = '127.0.0.1:8091:' + str(branch // 10)
            assert decode(by_key[key][4]) == xid
            assert any(row[0].lower() == key and int(row[1]) == branch and decode(row[2]) == xid for row in claims)
        report.append(dict(version=version, recovery_globals=13, recovery_metadata_receipts=32,
                           retained_recovery_branches=5, physical_globals=22, physical_receipts=96, physical_locks=11))
    return dict(status='TC_RECOVERY_MYSQL_AUDITED', runtime_cases=10, verified_source_files=len(sources),
                physical=report, whole_plan_complete=False, standalone_tc_complete=False, owned_container_removed=True)


def main():
    packet = ROOT / sys.argv[1]
    report = verify(packet)
    regression = {}
    for version in ['199', '185']:
        for kind in ['clippy', 'workspace']:
            path = Path('D:/codex-builds') / ('tc-recovery-' + kind + '-' + version + '.log')
            raw = path.read_bytes(); text = raw.decode('utf-8', errors='replace')
            assert 'error:' not in text and 'FAILED' not in text
            if kind == 'workspace':
                counts = re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;', text)
                assert counts and 'Doc-tests seata_server' in text
                regression[version] = dict(passed=sum(int(row[0]) for row in counts), ignored=sum(int(row[2]) for row in counts))
            else:
                assert 'Finished `dev` profile' in text
            (packet / ('verification-' + path.name)).write_bytes(raw)
    assert not subprocess.check_output(['git', 'diff', '--name-only', '6f83b5c0bfa6eca3778e41531c8c398918339a37', '--', 'crates', 'third_party'], cwd=ROOT).strip()
    report['existing_client_rm_sources_unchanged'] = True
    report['regression'] = regression
    (packet / 'audit.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    catalog = [dict(path=p.relative_to(packet).as_posix(),sha256=sha(p.read_bytes())) for p in sorted(packet.rglob('*')) if p.is_file() and p.name != 'catalog.json']
    (packet / 'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
