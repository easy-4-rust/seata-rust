"""Audit fixed original Java RM modules, native wire, physical SQL and owned cleanup."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile
from tc_certificate_auth_audit import source
from tc250_client_oracle import verify as client_dependencies
from tc250_runtime import DRIVER_SHA, schema_bytes
from java250_rust_tc_tm import ARCHIVE, ROOT
from java250_rm_wire_verify import verify

BASE = 'bd509db68e3f2c7f34a2bba37049a0ace30c8402'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_bytes((json.dumps(value, indent=2) + '\n').encode())


def main():
    directories = [ROOT / name for name in sys.argv[1:]]
    assert len(directories) == 2
    assert sha(ARCHIVE) == '65a6495a6f17aae8f7219dcc96ffd3303d9df33aec2fe55cc33d3e9656a15aa1'
    original = {}
    with tarfile.open(ARCHIVE, 'r:gz') as archive:
        for member in archive.getmembers():
            if not member.isfile(): continue
            name = member.name.removeprefix('apache-seata-2.5.0-incubating-src/')
            if name == 'tm/src/main/java/org/apache/seata/tm/DefaultTransactionManager.java' or name.startswith('sqlparser/seata-sqlparser-druid/src/main/'):
                original[name] = archive.extractfile(member).read()
    binary_archive = ARCHIVE.with_name('apache-seata-2.5.0-incubating-bin.tar.gz')
    assert sha(binary_archive) == '8072a119626454958188f8aeceafd1677c58a99b91ebc8a04424bf2b245d51a6'
    with tarfile.open(binary_archive, 'r:gz') as archive:
        original_jars = {Path(member.name).name: hashlib.sha256(archive.extractfile(member).read()).hexdigest()
                         for member in archive.getmembers() if member.isfile() and '/lib/' in member.name and member.name.endswith('.jar')}
        server_jars = {Path(member.name).name: hashlib.sha256(archive.extractfile(member).read()).hexdigest()
                       for member in archive.getmembers() if member.isfile() and member.name.startswith('apache-seata-2.5.0-incubating-bin/seata-server/lib/')
                       and member.name.endswith('.jar') and Path(member.name).parent.name == 'lib'}
    assert len(server_jars) == 212 and len(original_jars) == 234
    clients, client_report = client_dependencies()
    client_hashes = {path.name: sha(path) for path in clients}
    profiles = set(); results = []; source_sets = []
    for directory in directories:
        source_count = source(directory)
        source_sets.append({row['path']: row['sha256'] for row in json.loads((directory / 'source-inputs.json').read_bytes())})
        profile = json.loads((directory / 'profile.json').read_bytes()); version = profile['rust_version']; profiles.add(version)
        assert profile['java_version'] == '2.5.0' and profile['java_tm_merge'] is True and profile['java_rm_merge'] is True
        assert profile['transport'] == 'explicit opaque mTLS bridge'
        assert 'release: ' + version + '.0' in (directory / 'rustc.stdout').read_text()
        artifact = json.loads((directory / 'tc-artifact.json').read_bytes())
        assert artifact['source_commit'] == BASE and sha(Path(artifact['path'])) == artifact['sha256']
        assert Path(artifact['path']).read_bytes()[:2] == b'MZ'
        commands = json.loads((directory / 'commands.json').read_bytes()); labels = {row['label']: row for row in commands}
        assert all(row['exit_code'] == 0 for row in commands if row['label'] != 'mysql-absence')
        assert labels['mysql-absence']['exit_code'] != 0 and b'no such object' in (directory / 'mysql-absence.stderr').read_bytes().lower()
        assert json.loads((directory / 'cleanup.json').read_bytes())['removed'] is True
        assert json.loads((directory / 'actor-exit.json').read_bytes())['exit_code'] == 0
        assert json.loads((directory / 'tc-exit.json').read_bytes())['exit_code'] == 0
        assert (directory / 'java-actor.stderr').read_bytes() == b''
        assert b'JAVA250_ORIGINAL_RM_MYSQL_AT_COMMIT_ROLLBACK_VERIFIED' in (directory / 'java-actor.stdout').read_bytes()
        assert [json.loads(line)['event'] for line in (directory / 'tc.stdout').read_bytes().splitlines()] == ['ready', 'stopped']
        module = json.loads((directory / 'original-module-sources.json').read_bytes())
        assert {row['original'] for row in module} == original.keys()
        with zipfile.ZipFile(directory / 'original-module-sources.zip') as snapshot:
            assert set(snapshot.namelist()) == original.keys()
            for row in module:
                raw = snapshot.read(row['original'])
                assert raw == original[row['original']] and hashlib.sha256(raw).hexdigest() == row['sha256'] == sha(Path(row['path']))
        dependency_rows = json.loads((directory / 'java-dependencies.json').read_bytes())
        expected_dependencies = set(server_jars) | set(client_hashes) | {'mysql-connector-java-8.0.27.jar', 'caffeine-2.9.3.jar'}
        assert len(dependency_rows) == len(expected_dependencies) == 217
        assert {Path(row['path']).name for row in dependency_rows} == expected_dependencies
        for dependency in dependency_rows:
            path = Path(dependency['path']); digest = dependency['sha256']; assert sha(path) == digest
            if path.name in original_jars: assert original_jars[path.name] == digest
            elif path.name in client_hashes: assert client_hashes[path.name] == digest
            elif path.name == 'mysql-connector-java-8.0.27.jar': assert digest == DRIVER_SHA
            elif path.name == 'caffeine-2.9.3.jar': assert digest == '1e0a7bbef1dd791653143f3f05d0e489934bf5481e58a87c9e619cd46b68729b'
            else: raise AssertionError('unlisted Java dependency ' + path.name)
        assert (directory / 'business-schema.sql').read_bytes().endswith(schema_bytes('script/client/at/db/mysql.sql'))
        origins = dict(line.split('|', 1) for line in (directory / 'actor/origins.txt').read_text().splitlines())
        expected = {
            'org.apache.seata.tm.DefaultTransactionManager': '/classes/',
            'org.apache.seata.rm.RMClient': '/seata-rm-2.5.0.jar',
            'org.apache.seata.rm.DefaultResourceManager': '/seata-rm-2.5.0.jar',
            'org.apache.seata.rm.DefaultRMHandler': '/seata-rm-2.5.0.jar',
            'org.apache.seata.rm.datasource.DataSourceProxy': '/seata-rm-datasource-2.5.0.jar',
            'org.apache.seata.rm.datasource.ConnectionProxy': '/seata-rm-datasource-2.5.0.jar',
            'org.apache.seata.rm.datasource.DataSourceManager': '/seata-rm-datasource-2.5.0.jar',
            'org.apache.seata.rm.datasource.undo.parser.JacksonUndoLogParser': '/seata-rm-datasource-2.5.0.jar',
            'org.apache.seata.core.rpc.netty.RmNettyRemotingClient': '/seata-core-2.5.0.jar',
            'org.apache.seata.sqlparser.druid.DruidDelegatingSQLRecognizerFactory': '/classes/',
            'com.alibaba.druid.sql.SQLUtils': '/druid-1.2.20.jar',
            'com.mysql.cj.jdbc.Driver': '/mysql-connector-java-8.0.27.jar'}
        assert origins.keys() == expected.keys() and all(origins[key].endswith(value) for key, value in expected.items())
        verified = verify(directory)
        results.append(dict(path=directory.relative_to(ROOT).as_posix(), version=version, sources=source_count,
                            callbacks=verified['actual_callbacks'], states=verified['states']))
    assert profiles == {'1.99', '1.85'} and source_sets[0] == source_sets[1]
    assert not subprocess.check_output(['git', 'diff', '--name-only', BASE, '--', 'crates', 'server', 'third_party', 'Cargo.toml', 'Cargo.lock'], cwd=ROOT).strip()
    controls = json.loads((directories[0] / 'verifier-negative-controls.json').read_bytes())
    assert controls['all_rejected'] and set(controls['controls']) == {'wrong_parent_reply', 'wrong_callback_branch', 'physical_checksum', 'coherent_undo_before_image'}
    ledger_path = ROOT / 'docs/phase-2/sqlparser_core/对象级对照表.md'
    text = ledger_path.read_text(encoding='utf-8').split('<!-- historical-design-appendix-start -->')[0]
    states = {}
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.split('|')]
        if len(cells) == 5 and cells[1].startswith('org.apache.seata.'):
            states[cells[3]] = states.get(cells[3], 0) + 1
    assert states == {'IMPLEMENTED': 14, 'PARTIAL': 5, 'MISSING': 12}
    ledger = dict(source_parity=dict(complete_source_test_disposition=False, original_junit_cases_claimed=0,
        existing_object_ledger=ledger_path.relative_to(ROOT).as_posix(), object_states=states,
        original_module_assets=len(original), original_client_java_sources=client_report['matching_java_sources']),
        rust_obligation=[dict(case='original-java-at-' + direction, evidence_level='V5_HOST', result='OBSERVED',
            requirements=['native_registration_and_report', 'same_branch_callback', 'actual_business_sql', 'original_undo_cleanup']) for direction in ['commit', 'rollback']],
        value_add=dict(verifier_negative_controls=controls['controls'], whole_plan_complete=False))
    audit = dict(status='JAVA250_ORIGINAL_RM_AUDITED', baseline=BASE, runs=results, original_module_files=len(original),
        original_client_java_sources=219, containers_removed=2, verifier_negative_controls=4,
        original_server_runtime_jars=212, actual_rm_runtime_jars=217, distribution_unique_jar_names=234,
        rust_production_sources_and_cargo_dependencies_unchanged=True, java_sdk_native_tls=False,
        original_java_undo_format_preserved=True, java_full_sdk_complete=False, go_sdk_complete=False,
        whole_plan_complete=False, auditor_sha256=sha(Path(__file__)),
        negative_control_driver_sha256=sha(Path(__file__).with_name('java250_rm_verifier_controls.py')))
    save(directories[0] / 'case-ledger.json', ledger); save(directories[0] / 'audit.json', audit)
    for directory in directories:
        save(directory / 'catalog.json', [dict(path=path.relative_to(directory).as_posix(), sha256=sha(path))
             for path in sorted(directory.rglob('*')) if path.is_file() and path.name != 'catalog.json'])
    print(json.dumps(audit))


if __name__ == '__main__':
    main()
