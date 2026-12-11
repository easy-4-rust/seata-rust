"""Audit async-registration boundaries, native Go TM and Java/GNU regressions."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import zipfile
from tc_certificate_auth_audit import source, migration, rows, read
from go_tm_wire_verify import verify as go_wire
from go_rm_shared_wire_verify import verify as go_shared_wire
from go_rm_registration_wire_verify import verify as go_rm_baseline_wire
from java250_tm_wire_verify import verify as java_tm_wire
from java250_rm_wire_verify import verify as java_rm_wire
from tc250_client_oracle import verify as client_dependencies

ROOT = Path(__file__).resolve().parents[2]
BASE = '79670430dba9f5a0c529543370e2eb8313a28542'
GO_PIN = '82570d905919c1c66bb025a3a5979f25390de498'
GO_ARCHIVE_SHA = 'a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path): return json.loads(path.read_bytes())
def save(path, value): path.write_bytes((json.dumps(value, indent=2) + '\n').encode())


def java_source(directory, is_rm, source_archive):
    origins = dict(line.split('|', 1) for line in read(directory, 'actor/origins.txt').splitlines())
    assert origins['org.apache.seata.tm.DefaultTransactionManager'].endswith('/classes/')
    if is_rm:
        expected = {
            'org.apache.seata.rm.RMClient': 'seata-rm', 'org.apache.seata.rm.DefaultResourceManager': 'seata-rm',
            'org.apache.seata.rm.DefaultRMHandler': 'seata-rm', 'org.apache.seata.rm.datasource.DataSourceProxy': 'seata-rm-datasource',
            'org.apache.seata.rm.datasource.ConnectionProxy': 'seata-rm-datasource', 'org.apache.seata.rm.datasource.DataSourceManager': 'seata-rm-datasource',
            'org.apache.seata.rm.datasource.undo.parser.JacksonUndoLogParser': 'seata-rm-datasource',
            'org.apache.seata.core.rpc.netty.RmNettyRemotingClient': 'seata-core'}
        assert all(origins[name].endswith('/' + jar + '-2.5.0.jar') for name, jar in expected.items())
        assert origins['org.apache.seata.sqlparser.druid.DruidDelegatingSQLRecognizerFactory'].endswith('/classes/')
        assert origins['com.alibaba.druid.sql.SQLUtils'].endswith('/druid-1.2.20.jar')
        assert origins['com.mysql.cj.jdbc.Driver'].endswith('/mysql-connector-java-8.0.27.jar') and len(origins) == 12
        entries = load(directory / 'original-module-sources.json'); assert len(entries) == 74
        with tarfile.open(source_archive, 'r:gz') as archive, zipfile.ZipFile(directory / 'original-module-sources.zip') as snapshot:
            assert set(snapshot.namelist()) == {row['original'] for row in entries}
            for row in entries:
                raw = archive.extractfile('apache-seata-2.5.0-incubating-src/' + row['original']).read()
                assert raw == snapshot.read(row['original']) and hashlib.sha256(raw).hexdigest() == row['sha256'] == sha(Path(row['path']))
    else:
        assert origins['org.apache.seata.core.rpc.netty.TmNettyRemotingClient'].endswith('/seata-core-2.5.0.jar')
        assert origins['org.apache.seata.core.rpc.netty.v1.ProtocolEncoderV1'].endswith('/seata-core-2.5.0.jar')
        assert origins['org.apache.seata.serializer.seata.SeataSerializer'].endswith('/seata-serializer-seata-2.5.0.jar') and len(origins) == 4
        with tarfile.open(source_archive, 'r:gz') as archive:
            assert archive.extractfile('apache-seata-2.5.0-incubating-src/tm/src/main/java/org/apache/seata/tm/DefaultTransactionManager.java').read() == (directory / 'DefaultTransactionManager.java').read_bytes()


def go_source(directory):
    assert sha(directory / 'original-go.tar.gz') == GO_ARCHIVE_SHA
    before = load(directory / 'go-source-before.json'); after = load(directory / 'go-source-after.json')
    assert before == after and len(before) == 845
    recorded = {row['path']: row['sha256'] for row in before}
    artifact = load(directory / 'go-artifact.json'); assert sha(Path(artifact['path'])) == artifact['sha256']
    assert sha(Path('C:/Program Files/Go/bin/go.exe')) == artifact['compiler_sha256']
    cohort = Path(artifact['path']).parent / 'source'; expected = {}; sums = set()
    with tarfile.open(directory / 'original-go.tar.gz', 'r:gz') as archive:
        for member in archive:
            if not member.isfile(): continue
            relative = '/'.join(member.name.split('/')[1:]); raw = archive.extractfile(member).read()
            expected[relative] = hashlib.sha256(raw).hexdigest()
            assert raw == (cohort / relative).read_bytes()
            if relative == 'go.sum': sums = set(raw.decode().splitlines())
    assert expected == recorded
    assert len([name for name in expected if name.endswith('.go') or name in ['go.mod', 'go.sum']]) == 714
    shared = load(directory / 'profile.json').get('expected_rm_identified', False)
    owned = 'tools/rust-tc-rm-shared-actor/main.go' if shared else 'tools/rust-tc-tm-actor/main.go'
    actor_name = 'GoTcRmSharedActor.go' if shared else 'GoTcTmActor.go'
    assert {path.relative_to(cohort).as_posix() for path in cohort.rglob('*') if path.is_file()} == set(expected) | {owned}
    assert (cohort / owned).read_bytes() == (ROOT / 'tools/formal-source-junit' / actor_name).read_bytes()
    info = read(directory, 'go-build-info.stdout')
    for line in info.splitlines():
        fields = line.split()
        if len(fields) == 4 and fields[0] in ['dep', '=>']:
            assert ' '.join(fields[1:]) in sums
    assert 'CGO_ENABLED=0' in info and 'GOOS=windows' in info
    return dict(original_files=845, go_and_module_files=714, compiler=read(directory, 'go-version.stdout').strip())


def main():
    gnu, windows, *sdk = [ROOT / value for value in sys.argv[1:]]
    assert len(sdk) == 10
    source_counts = dict(gnu=source(gnu), windows=source(windows))
    gnu_result = load(gnu / 'result.json'); win_result = load(windows / 'result.json')
    assert len(gnu_result['runs']) == 30 and len(win_result['runs']) == 28
    assert all(row['passed'] for row in gnu_result['runs'] + win_result['runs'])
    assert sum(row['test'] == 'mysql_tc_async_registration' for row in gnu_result['runs']) == 2
    assert sum(row['test'] == 'mysql_tc_async_registration' for row in win_result['runs']) == 2
    cleanup = load(gnu / 'cleanup.json'); assert cleanup['all_removed'] and cleanup['created'] == cleanup['removed'] == 77
    assert load(windows / 'cleanup.json')['removed'] is True
    artifacts = load(gnu / 'artifacts.json'); commands = load(gnu / 'commands.json'); labels = {row['label']: row for row in commands}
    component = load(gnu / 'gnu-185-stdlib.json')
    assert component['component_sha256'] == '285e105d25ebdf501341238d4c0594ecdda50ec9078f45095f793a736b1f1ac2'
    assert all(sha(Path(component['sysroot']) / name) == digest for name, digest in component['files'].items())
    suite_counts = {}
    for version in ['1.99', '1.85']:
        assert 'release: ' + version + '.0' in read(gnu, version + '-rustc.stdout') and labels[version + '-clippy']['exit_code'] == 0
        for artifact in artifacts[version].values():
            raw = Path(artifact['path']).read_bytes()
            assert sha(Path(artifact['path'])) == artifact['sha256'] and raw[:6] == b'\x7fELF\x02\x01' and raw[18:20] == b'\x3e\x00'
            assert artifact['compiler_marker'].startswith('rustc version ' + version + '.0 ')
        suites = [row for row in gnu_result['suites'] if row['version'] == version]; assert len(suites) == 21
        counts = []
        for row in suites:
            match = re.search(r'test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;', read(gnu, row['label'] + '.stdout') + read(gnu, row['label'] + '.stderr'))
            assert match; counts.append(tuple(map(int, match.groups())))
        suite_counts[version] = dict(executables=21, passed=sum(row[0] for row in counts), ignored=sum(row[1] for row in counts))
        for row in [row for row in gnu_result['runs'] if row['version'] == version]:
            assert labels[row['label'] + '-wait']['exit_code'] == 0 and read(gnu, row['label'] + '-wait.stdout').strip() == '0'
            assert 'test result: ok. 1 passed;' in read(gnu, row['label'] + '.stdout') + read(gnu, row['label'] + '.stderr')
        marker = 'TC_ASYNC_REGISTRATION_AUTH_AND_ONEWAY_BOUNDARIES_VERIFIED'
        assert marker in read(windows, version + '-mysql_tc_async_registration.stdout')
        assert marker in read(gnu, version + '-mysql_tc_async_registration-live.stdout')
        log = read(gnu, version + '-mysql_tc_linux_crash-live.stdout')
        manifest = json.loads(re.search(r'TC_LINUX_CRASH_MANIFEST (.*)', log).group(1))
        assert manifest['tm_unknown_outcome'] and manifest['signal'] == 9 and manifest['resource_actions'] == 1
        assert manifest['binary_sha256'] == artifacts[version]['host']['sha256']
        physical = rows(gnu, version + '-physical.stdout'); globals_ = [row for row in physical if len(row) == 6]
        assert len(globals_) == 1 and int(globals_[0][1]) == 9
        payload = bytes.fromhex(globals_[0][4]); assert hashlib.sha256(payload).hexdigest() == globals_[0][5].lower()
        assert json.loads(payload)['xid'] == manifest['xid']
        assert all(not rows(gnu, version + '-' + name + '.stdout') for name in ['branches', 'locks', 'claims'])
        migration(gnu, version, 'schema')
        for signal in ['SIGINT', 'SIGTERM']:
            record = next(row for row in gnu_result['signals'] if row['version'] == version and row['signal'] == signal)
            assert record['pid'] == 1 and record['exit_code'] == 0 and [event['event'] for event in record['events']] == ['ready', 'stopped']
            assert labels[version + '-' + signal + '-deliver']['argv'][:4] == ['docker', 'kill', '--signal', signal]
    assert len(gnu_result['signals']) == 4
    for row in commands:
        if row['label'].startswith('absence-'): assert row['exit_code'] != 0 and 'no such object' in read(gnu, row['label'] + '.stderr').lower()
    red = ROOT / 'docs/phase-5/evidence/go-rust-tm-20261201_191842_d6515256'
    assert load(red / 'cleanup.json')['removed'] is True and read(red, 'diagnostic-global-count.stdout').strip() == '0'
    assert load(red / 'go-actor-exit.json')['exit_code'] != 0
    assert 'original SDK registration was not acknowledged' in read(red, 'go-actor.stderr')
    native_requests = list((red / 'bridge/wire').glob('*-client-*.bin'))
    assert len(native_requests) == 2 and not list((red / 'bridge/wire').glob('*-server-*.bin'))
    for path in native_requests:
        raw = path.read_bytes(); assert raw[9] == 2 and raw[16:18] == b'\x00\x65'
    red_inputs = Path('D:/codex-builds/go-native-registration-red-inputs.zip')
    assert red_inputs.is_file()
    for kind in ['transport', 'admission']:
        path = Path('D:/codex-builds') / ('go-native-registration-' + kind + '-behavior-red.log')
        text = path.read_bytes().decode(errors='replace')
        assert 'FAILED. 0 passed; 1 failed;' in text and 'error[E' not in text
        if kind == 'transport': assert 'only synchronous request envelopes can receive ordinary replies' in text
        else: assert 'assertion failed: TcBatch::reserve' in text
        (gnu / ('verification-' + path.name)).write_bytes(path.read_bytes())
    (gnu / 'verification-red-inputs.zip').write_bytes(red_inputs.read_bytes())
    (gnu / 'verification-red-inputs.json').write_bytes(Path('D:/codex-builds/go-native-registration-red-inputs.json').read_bytes())
    profiles = set(); results = []
    clients, client_report = client_dependencies(); client_hashes = {path.name: sha(path) for path in clients}
    source_archive = Path('D:/codex-builds/seata-official-250-preparation-20261201/apache-seata-2.5.0-incubating-src.tar.gz')
    binary_archive = source_archive.with_name('apache-seata-2.5.0-incubating-bin.tar.gz')
    assert sha(source_archive) == '65a6495a6f17aae8f7219dcc96ffd3303d9df33aec2fe55cc33d3e9656a15aa1'
    assert sha(binary_archive) == '8072a119626454958188f8aeceafd1677c58a99b91ebc8a04424bf2b245d51a6'
    with tarfile.open(binary_archive, 'r:gz') as archive:
        jars = {Path(member.name).name: hashlib.sha256(archive.extractfile(member).read()).hexdigest() for member in archive if member.isfile() and '/lib/' in member.name and member.name.endswith('.jar')}
    for directory in sdk:
        count = source(directory); profile = load(directory / 'profile.json'); version = profile['rust_version']
        assert version in ['1.99', '1.85'] and load(directory / 'cleanup.json')['removed'] is True
        assert load(directory / 'tc-exit.json')['exit_code'] == 0
        assert load(directory / 'tc-artifact.json')['source_commit'] == BASE
        tc_artifact = load(directory / 'tc-artifact.json'); assert sha(Path(tc_artifact['path'])) == tc_artifact['sha256']
        assert [json.loads(line)['event'] for line in (directory / 'tc.stdout').read_bytes().splitlines()] == ['ready', 'stopped']
        if profile.get('go_pin'):
            shared = profile.get('expected_rm_identified', False)
            kind = 'go-shared' if shared else 'go'; assert profile['go_pin'] == GO_PIN and profile['original_go_unmodified'] and profile['compatibility_patches'] == []
            for name in ['go-actor', 'bridge']: assert load(directory / (name + '-exit.json'))['exit_code'] == 0
            marker = 'ORIGINAL_GO_SHARED_IDENTITY_REGISTRATION_AND_DRIVER_READ_VERIFIED' if shared else 'ORIGINAL_GO_TM_COMMIT_ROLLBACK_STATUS_VERIFIED'
            assert read(directory, 'go-actor.stderr') == '' and marker in read(directory, 'go-actor.stdout')
            provenance = go_source(directory); verified = go_shared_wire(directory) if shared else go_wire(directory)
            controls = load(directory / 'verifier-negative-controls.json')
            expected_controls = {'rm_identified_false', 'rm_response_wrong_id', 'shared_authorization_not_explicit', 'driver_read_changed'} if shared else {'wrong_registration_response_id', 'wrong_response_family', 'physical_checksum', 'coherent_status_index_payload'}
            assert controls['all_rejected'] and set(controls['controls']) == expected_controls
            detail = dict(provenance=provenance, original_driver_read=verified['original_driver_read'], global_transactions=0) if shared else dict(provenance=provenance, calls=verified['tm_calls'], receipts=verified['receipts'], heartbeat_responses=verified['heartbeat_responses'])
        else:
            is_rm = profile.get('original_rm_actual_mysql', False)
            kind = 'java-rm' if is_rm else 'java-tm-' + profile['java_tm_merge']
            java_source(directory, is_rm, source_archive)
            verified = java_rm_wire(directory) if is_rm else java_tm_wire(directory, profile['java_tm_merge'] == 'true')
            for dependency in load(directory / 'java-dependencies.json'):
                path = Path(dependency['path']); assert sha(path) == dependency['sha256']
                if path.name in jars: assert jars[path.name] == dependency['sha256']
                elif path.name in client_hashes: assert client_hashes[path.name] == dependency['sha256']
                else: assert path.name == 'mysql-connector-java-8.0.27.jar' and dependency['sha256'] == 'd670e85fa1075a80d91b8f17dbd620d76717bc20c74ab4aea8356e37a8545ffe'
            if is_rm:
                assert load(directory / 'actor-exit.json')['exit_code'] == 0
                assert 'JAVA250_ORIGINAL_RM_MYSQL_AT_COMMIT_ROLLBACK_VERIFIED' in read(directory, 'java-actor.stdout')
                detail = dict(callbacks=verified['actual_callbacks'], states=verified['states'])
            else:
                assert next(row for row in load(directory / 'commands.json') if row['label'] == 'java-actor')['exit_code'] == 0
                assert 'JAVA250_ORIGINAL_TM_COMMIT_ROLLBACK_STATUS_VERIFIED' in read(directory, 'java-actor.stdout')
                detail = dict(calls=verified['requests'], transactions=verified['transactions'], maximum_merge_width=verified['maximum_merge_width'])
        assert (version, kind) not in profiles; profiles.add((version, kind)); results.append(dict(path=directory.relative_to(ROOT).as_posix(), version=version, kind=kind, sources=count, **detail))
    assert profiles == {(version, kind) for version in ['1.99', '1.85'] for kind in ['go', 'go-shared', 'java-rm', 'java-tm-false', 'java-tm-true']}
    regression = {}
    for version in ['199', '185']:
        regression[version] = {}
        for kind in ['default', 'tls', 'clippy', 'clippy-default', 'fmt']:
            path = Path('D:/codex-builds') / ('tc-shared-identity-windows-' + kind + '-' + version + '.log')
            raw = path.read_bytes(); text = raw.decode(errors='replace'); assert 'error:' not in text and 'FAILED' not in text
            if kind.startswith('clippy'): assert 'Finished `dev` profile' in text
            elif kind != 'fmt':
                counts = re.findall(r'test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;', text); assert counts and 'Doc-tests seata_' in text
                regression[version][kind] = dict(passed=sum(int(row[0]) for row in counts), ignored=sum(int(row[1]) for row in counts))
            (gnu / ('verification-' + path.name)).write_bytes(raw)
    red = Path('D:/codex-builds/tc-shared-identity-config-red.log')
    assert 'FAILED. 0 passed; 1 failed;' in red.read_text(errors='replace') and 'assertion failed: TcHost::load' in red.read_text(errors='replace')
    for name in ['tc-shared-identity-config-red.log', 'tc-shared-identity-red-inputs.zip', 'tc-shared-identity-red-inputs.json']:
        (gnu / ('verification-' + name)).write_bytes((Path('D:/codex-builds') / name).read_bytes())
    for directory in [ROOT / 'docs/phase-5/evidence/go-rust-rm-registration-20261211_102836_f273c533', ROOT / 'docs/phase-5/evidence/go-rust-rm-registration-20261211_102928_fd576004']:
        assert go_rm_baseline_wire(directory)['rm_identified'] is False and load(directory / 'cleanup.json')['removed']
    for version in ['1.99', '1.85']:
        marker = 'TC_SHARED_IDENTITY_ACTIVATION_AND_GENERATIONS_VERIFIED'
        for directory, label in [(windows, version + '-mysql_tc_shared_identity.stdout'), (gnu, version + '-mysql_tc_shared_identity-live.stdout')]:
            value = read(directory, label); assert marker in value and 'globals=1 branches=1 locks=1 claims=1 routes=0' in value
    allowed = {'server/seata_server/src/service/' + name + '.rs' for name in ['tc_principal', 'tc_credential', 'tc_access_policy', 'tc_session', 'tc_server', 'tc_coordinator']}
    allowed |= {'server/seata_server/src/host/tc_host_credential.rs', 'server/seata_server/tests/tc_host_config.rs', 'server/seata_server/tests/mysql_tc_shared_identity.rs'}
    changed = set(subprocess.check_output(['git', 'diff', '--name-only', BASE, '--', 'crates', 'server', 'third_party', 'Cargo.toml', 'Cargo.lock'], cwd=ROOT).decode().splitlines())
    assert changed <= allowed and not subprocess.check_output(['git', 'diff', '--name-only', BASE, '--', 'compatibility/seata-go'], cwd=ROOT).strip()
    report = dict(status='TC_EXPLICIT_SHARED_IDENTITY_AND_SDK_REGRESSION_AUDITED', baseline=BASE, source_counts=source_counts,
        gnu_runtime_cases=30, windows_runtime_cases=28, sdk=results, windows_regression=regression, gnu_default=suite_counts,
        containers_removed=88, pid1_signals=4, actual_sigkill_cases=2, original_go_unmodified=True,
        compatibility_patches_applied=[], java_full_sdk_complete=False, go_full_sdk_complete=False,
        whole_plan_complete=False, auditor_sha256=sha(Path(__file__)))
    save(gnu / 'audit.json', report)
    for directory in [gnu, *sdk]: save(directory / 'catalog.json', [dict(path=path.relative_to(directory).as_posix(), sha256=sha(path)) for path in sorted(directory.rglob('*')) if path.is_file() and path.name != 'catalog.json'])
    print(json.dumps(report))


if __name__ == '__main__': main()
