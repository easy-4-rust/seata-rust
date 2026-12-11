"""Independently check unknown-COMMIT report RED/GREEN, original regression and exact patch cohort."""
import hashlib
import json
from pathlib import Path
import sys
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def load(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(directory):
    directory = Path(directory); profile = load(directory / 'profile.json'); result = load(directory / 'result.json')
    assert result['status'] == 'GO_COMMIT_UNKNOWN_REPORT_CANDIDATE_TDD_VERIFIED'
    assert sha(directory / 'original-go.tar.gz') == 'a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'
    commands = {r['label']: r for r in load(directory / 'commands.json')}
    assert commands['parent-red']['exit_code'] != 0 and all(r['exit_code'] == 0 for label, r in commands.items() if label != 'parent-red')
    red = (directory / 'parent-red.stdout').read_text() + (directory / 'parent-red.stderr').read_text()
    assert 'unknown COMMIT was reported as definite PhaseOneFailed' in red and '[build failed]' not in red
    assert (directory / 'candidate-green.stdout').read_text().startswith('ok')
    regression = (directory / 'candidate-regression.stdout').read_text()
    for name in ['TestOwnedUnknownCommitDoesNotClaimPhaseOneFailed', 'TestOwnedDefinitePreCommitFailureStillReports',
        'TestATTxCommitFailuresBeforeLocalCommitRollback', 'TestATTxCommitFailureDiscardsConnection']:
        assert '--- PASS: ' + name + ' ' in regression
    for name in ['before_commit', 'branch_registration', 'undo_manager_lookup', 'undo_log_flush']:
        assert '--- PASS: TestATTxCommitFailuresBeforeLocalCommitRollback/' + name + ' ' in regression
    for name in ['rollback_failure', 'local_commit_failure']:
        assert '--- PASS: TestATTxCommitFailureDiscardsConnection/' + name + ' ' in regression
    assert regression.count('--- PASS:') == 10 and '\nFAIL' not in regression
    parents = [load(directory / (name + '-manifest.json')) for name in ['parent7', 'parent8']]
    candidate = load(directory / 'candidate-manifest.json')
    assert candidate['requires'] == {p['patch']: p['patch_sha256'] for p in parents}
    assert candidate['production_files'] == candidate['original_test_files_updated'] == 1 and candidate['original_tests_deleted'] is False
    original = {}
    with tarfile.open(directory / 'original-go.tar.gz', 'r:gz') as archive:
        for member in archive:
            if member.isfile():
                name = '/'.join(member.name.split('/')[1:]); original[name] = hashlib.sha256(archive.extractfile(member).read()).hexdigest()
    assert len(original) == 845
    expected = dict(original)
    for label, manifests in [('parent', parents), ('candidate', [candidate])]:
        for manifest in manifests:
            assert manifest['go_pin'] == profile['go_pin']
            path = ROOT / 'compatibility/seata-go' / profile['go_pin'] / manifest['patch']
            assert sha(path) == sha(directory / manifest['patch']) == manifest['patch_sha256']
            for item in manifest['files']:
                assert original[item['path']] == item['parent_sha256']; expected[item['path']] = item['patched_sha256']
        before = load(directory / (label + '-before.json')); assert before == load(directory / (label + '-after.json'))
        assert {r['path']: r['sha256'] for r in before} == expected and all(r['original_sha256'] == original[r['path']] for r in before)
    assert sum(original[p] != expected[p] for p in original) == 4
    cohort = Path(profile['work']) / 'source'
    for path, digest in expected.items(): assert sha(cohort / path) == digest
    own = 'pkg/datasource/sql/commit_unknown_owned_test.go'
    assert (cohort / own).read_bytes() == (ROOT / 'tools/formal-source-junit/GoCommitUnknownReportRegression_test.go').read_bytes()
    with zipfile.ZipFile(directory / 'source-inputs.zip') as snapshot:
        inputs = load(directory / 'source-inputs.json'); assert set(snapshot.namelist()) == {r['path'] for r in inputs}
        for row in inputs: assert hashlib.sha256(snapshot.read(row['path'])).hexdigest() == row['sha256'] == sha(ROOT / row['path'])
    report = dict(status='GO_COMMIT_UNKNOWN_REPORT_TDD_AUDITED', behavioral_red=True, candidate_green=True, passing_tests=10,
        original_files=845, patched_original_files=4, new_candidate_production_files=1, original_test_files_updated=1,
        dependencies_unchanged=True, whole_plan_complete=False, auditor_sha256=sha(Path(__file__)))
    (directory / 'audit.json').write_bytes((json.dumps(report, indent=2) + '\n').encode())
    return report


if __name__ == '__main__':
    print(json.dumps(verify(ROOT / sys.argv[1])))
