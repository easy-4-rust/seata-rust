"""Audit original Java TM wire/SQL evidence and the affected dual-platform TC suites."""
import hashlib
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path
from tc_certificate_auth_audit import source, migration, rows, read
from java250_tm_wire_verify import verify

ROOT = Path(__file__).resolve().parents[2]
BASE = '2116968b0d6f1807d7f3c0aa5c99b87e7ec8abc6'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    gnu, windows, *java = [ROOT / value for value in sys.argv[1:]]
    assert len(java) == 4
    counts = dict(gnu_sources=source(gnu), windows_sources=source(windows))
    for directory, cases in [(gnu, 26), (windows, 24)]:
        result = json.loads(read(directory, 'result.json'))
        assert len(result['runs']) == cases and all(row['passed'] for row in result['runs'])
        assert result['whole_plan_complete'] is False
        assert sum(row['test'] == 'mysql_tc_merged_requests' for row in result['runs']) == 2
    cleanup = json.loads(read(gnu, 'cleanup.json'))
    assert cleanup['all_removed'] and cleanup['created'] == cleanup['removed'] == 69
    controls = json.loads(read(gnu, 'verifier-negative-controls.json'))
    assert controls['all_rejected'] and set(controls['controls']) == {'wrong_parent_reply', 'physical_payload_checksum', 'duplicate_child_ids'}
    component = json.loads(read(gnu, 'gnu-185-stdlib.json'))
    assert component['component_sha256'] == '285e105d25ebdf501341238d4c0594ecdda50ec9078f45095f793a736b1f1ac2'
    assert all(sha(Path(component['sysroot']) / name) == digest for name, digest in component['files'].items())
    assert json.loads(read(windows, 'cleanup.json'))['removed'] is True
    commands = json.loads(read(gnu, 'commands.json'))
    command_map = {row['label']: row for row in commands}
    for command in commands:
        if command['label'].startswith('absence-'):
            assert command['exit_code'] != 0 and 'no such object' in read(gnu, command['label'] + '.stderr').lower()
    artifacts = json.loads(read(gnu, 'artifacts.json'))
    result = json.loads(read(gnu, 'result.json'))
    assert {(row['version'], row['signal']) for row in result['signals']} == {(v, s) for v in ['1.99', '1.85'] for s in ['SIGINT', 'SIGTERM']}
    for version in ['1.99', '1.85']:
        assert 'release: ' + version + '.0' in read(gnu, version + '-rustc.stdout')
        assert command_map[version + '-clippy']['exit_code'] == 0
        for artifact in artifacts[version].values():
            raw = Path(artifact['path']).read_bytes()
            assert sha(Path(artifact['path'])) == artifact['sha256'] and raw[:6] == b'\x7fELF\x02\x01' and raw[18:20] == b'\x3e\x00'
            assert artifact['compiler_marker'].startswith('rustc version ' + version + '.0 ')
        for run in [row for row in result['runs'] if row['version'] == version]:
            assert command_map[run['label'] + '-wait']['exit_code'] == 0
            assert read(gnu, run['label'] + '-wait.stdout').strip() == '0'
            assert 'test result: ok. 1 passed;' in read(gnu, run['label'] + '.stdout') + read(gnu, run['label'] + '.stderr')
        for signal in ['SIGINT', 'SIGTERM']:
            row = next(row for row in result['signals'] if row['version'] == version and row['signal'] == signal)
            assert row['pid'] == 1 and row['exit_code'] == 0 and [item['event'] for item in row['events']] == ['ready', 'stopped']
            assert command_map[version + '-' + signal + '-deliver']['argv'][:4] == ['docker', 'kill', '--signal', signal]
        log = read(gnu, version + '-mysql_tc_linux_crash-live.stdout')
        manifest = json.loads(re.search(r'TC_LINUX_CRASH_MANIFEST (.*)', log).group(1))
        assert manifest['tm_unknown_outcome'] and manifest['signal'] == 9 and manifest['resource_actions'] == 1
        assert manifest['binary_sha256'] == artifacts[version]['host']['sha256']
        physical = rows(gnu, version + '-physical.stdout')
        globals_ = [row for row in physical if len(row) == 6]
        assert len(globals_) == 1 and int(globals_[0][1]) == 9
        payload = bytes.fromhex(globals_[0][4])
        assert hashlib.sha256(payload).hexdigest() == globals_[0][5].lower()
        assert json.loads(payload)['xid'] == manifest['xid']
        assert all(not rows(gnu, version + '-' + name + '.stdout') for name in ['branches', 'locks', 'claims'])
        migration(gnu, version, 'schema')
        physical = rows(windows, version + '-physical.stdout')
        assert [(int(row[1]), int(row[2])) for row in physical if len(row) == 6] == [(9, 6), (11, 6)]
    regression = {}
    formatting = json.loads(Path('D:/codex-builds/tc-merged-fmt-matrix.json').read_bytes())
    format_failures = {row['package'] for row in formatting if row['exit_code'] != 0}
    assert format_failures == {'seata-rm', 'seata-db-mysql', 'seata-mysql-rm-host'}
    for directory in ['crates/seata_rm', 'crates/seata_db_mysql', 'examples/mysql_rm_host']:
        assert not subprocess.check_output(['git', 'diff', '--name-only', BASE, '--', directory], cwd=ROOT).strip()
    assert all(row['exit_code'] == 0 for row in formatting if row['package'] in ['seata-server', 'seata-transport'])
    (gnu / 'verification-fmt-matrix.json').write_bytes(Path('D:/codex-builds/tc-merged-fmt-matrix.json').read_bytes())
    (gnu / 'verification-fmt-command-length.log').write_bytes(Path('D:/codex-builds/tc-merged-fmt.log').read_bytes())
    for version in ['199', '185']:
        regression[version] = {}
        for kind in ['default', 'tls', 'clippy', 'clippy-default']:
            path = Path('D:/codex-builds') / ('tc-merged-windows-' + kind + '-' + version + '.log')
            raw = path.read_bytes()
            text = raw.decode(errors='replace')
            assert 'error:' not in text and 'FAILED' not in text
            if kind.startswith('clippy'):
                assert 'Finished `dev` profile' in text
            else:
                matches = re.findall(r'test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;', text)
                assert matches and 'Doc-tests seata_' in text
                regression[version][kind] = dict(passed=sum(int(row[0]) for row in matches), ignored=sum(int(row[1]) for row in matches))
            (gnu / ('verification-' + path.name)).write_bytes(raw)
    archive_path = Path('D:/codex-builds/seata-official-250-preparation-20261201/apache-seata-2.5.0-incubating-bin.tar.gz')
    with tarfile.open(archive_path, 'r:gz') as archive:
        jar_hashes = {Path(member.name).name: hashlib.sha256(archive.extractfile(member).read()).hexdigest()
                      for member in archive.getmembers() if member.isfile() and '/lib/' in member.name and member.name.endswith('.jar')}
    profiles = set()
    java_reports = []
    for directory in java:
        source(directory)
        profile = json.loads(read(directory, 'profile.json'))
        profiles.add((profile['rust_version'], profile['java_tm_merge']))
        assert profile['transport'] == 'explicit opaque mTLS bridge'
        report = verify(directory, profile['java_tm_merge'] == 'true')
        begun = {pair['response']['xid']: pair['request']['name'] for pair in report['pairs'] if pair['request']['kind'] == 1}
        for row in rows(directory, 'physical.stdout'):
            if len(row) == 6:
                body = json.loads(bytes.fromhex(row[4]))
                assert body['transaction_name'] == begun[body['xid']], 'begin reply assigned to the wrong child'
        assert json.loads(read(directory, 'cleanup.json'))['removed'] is True
        assert json.loads(read(directory, 'tc-exit.json'))['exit_code'] == 0
        assert 'JAVA250_ORIGINAL_TM_COMMIT_ROLLBACK_STATUS_VERIFIED' in read(directory, 'java-actor.stdout')
        assert read(directory, 'java-actor.stderr') == ''
        for dependency in json.loads(read(directory, 'java-dependencies.json')):
            assert jar_hashes[Path(dependency['path']).name] == dependency['sha256'] == sha(Path(dependency['path']))
        source_archive = archive_path.with_name('apache-seata-2.5.0-incubating-src.tar.gz')
        assert sha(source_archive) == '65a6495a6f17aae8f7219dcc96ffd3303d9df33aec2fe55cc33d3e9656a15aa1'
        with tarfile.open(source_archive, 'r:gz') as archive:
            original = archive.extractfile('apache-seata-2.5.0-incubating-src/tm/src/main/java/org/apache/seata/tm/DefaultTransactionManager.java').read()
        assert original == (directory / 'DefaultTransactionManager.java').read_bytes()
        origins = read(directory, 'actor/origins.txt').splitlines()
        assert len(origins) == 4 and origins[0].endswith('/classes/')
        assert origins[1].endswith('/seata-core-2.5.0.jar') and origins[2].endswith('/seata-core-2.5.0.jar')
        assert origins[3].endswith('/seata-serializer-seata-2.5.0.jar')
        java_reports.append(dict(path=str(directory.relative_to(ROOT)), profile=profile,
                                 transactions=report['transactions'], requests=report['requests'], maximum_merge_width=report['maximum_merge_width']))
    assert profiles == {(v, b) for v in ['1.99', '1.85'] for b in ['true', 'false']}
    changed = subprocess.check_output(['git', 'diff', '--name-only', BASE, '--', 'crates', 'third_party', 'Cargo.toml', 'Cargo.lock', 'server/seata_server/src'], cwd=ROOT).decode().splitlines()
    assert set(changed) <= {'crates/seata_transport/src/netty/connection_handle.rs', 'crates/seata_transport/tests/accepted_connection.rs', 'server/seata_server/src/service/mod.rs', 'server/seata_server/src/service/tc_coordinator.rs', 'server/seata_server/src/service/tc_server.rs'}
    new_sources = subprocess.check_output(['git', 'ls-files', '--others', '--exclude-standard', '--', 'crates', 'third_party', 'server'], cwd=ROOT).decode().splitlines()
    assert set(new_sources) == {'server/seata_server/src/service/tc_batch.rs', 'server/seata_server/tests/mysql_tc_merged_requests.rs'}
    audit = dict(status='TC_MERGED_JAVA_TM_AUDITED', **counts, gnu_cases=26, windows_cases=24,
                 java=java_reports, windows_regression=regression, containers_removed=cleanup['removed'] + 1 + len(java), verifier_negative_controls=len(controls['controls']),
                 changed_packages_format_passed=True, existing_format_failures=sorted(format_failures),
                 original_distribution_sha256=sha(archive_path), java_sdk_native_tls=False,
                 java_full_sdk_complete=False, go_sdk_complete=False, whole_plan_complete=False)
    (gnu / 'audit.json').write_bytes((json.dumps(audit, indent=2) + '\n').encode())
    (gnu / 'catalog.json').write_bytes((json.dumps([dict(path=p.relative_to(gnu).as_posix(), sha256=sha(p)) for p in sorted(gnu.rglob('*')) if p.is_file() and p.name != 'catalog.json'], indent=2) + '\n').encode())
    print(json.dumps(audit))


if __name__ == '__main__':
    main()
