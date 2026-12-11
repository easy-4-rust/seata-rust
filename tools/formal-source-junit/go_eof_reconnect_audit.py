"""Check original archive, exact candidate sources, actual behavioral RED and regression GREEN."""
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
    directory = Path(directory)
    profile = load(directory / 'profile.json')
    assert profile['candidate_only'] and not profile['whole_plan_complete']
    assert sha(directory / 'original-go.tar.gz') == 'a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'
    result = load(directory / 'result.json')
    assert result['status'] == 'GETTY_EOF_RECONNECT_CANDIDATE_TDD_VERIFIED'
    commands = {row['label']: row for row in load(directory / 'commands.json')}
    assert commands['parent-red']['exit_code'] != 0
    assert all(row['exit_code'] == 0 for label, row in commands.items() if label != 'parent-red')
    red = (directory / 'parent-red.stdout').read_text() + (directory / 'parent-red.stderr').read_text()
    assert 'closed EOF endpoint was not recreated while it remained registered' in red and '[build failed]' not in red
    assert (directory / 'candidate-green.stdout').read_text().startswith('ok')
    regression = (directory / 'candidate-regression.stdout').read_text()
    tests = ['TestOwnedEOFRecreatesStillAvailableEndpoint', 'TestOwnedEOFGuardsDuplicateCloseCreatesOneNewEntry',
        'TestOwnedEOFGuardsRemovedEndpointIsNotResurrected', 'TestOwnedEOFGuardsOldEntryCannotRemoveNewClient',
        'TestOwnedEOFGuardsLiveSameOwnerSessionIsPreserved', 'TestOwnedEOFGuardsReconnectHonorsConfiguredInterval',
        'TestOwnedEOFGuardsNonpositiveIntervalUsesGettyDefault', 'TestOwnedEOFGuardsRegistryRefreshPreservesCooldown',
        'TestOwnedEOFGuardsClosedOwnerCannotRegisterLateSession',
        'TestSessionManagerRefreshesServerListFromRegistrySubscription',
        'TestSessionManagerFallsBackToLookupWhenRegistryDoesNotSubscribe', 'TestSessionManagerSelectSessionSkipsRemovedServerAddress',
        'TestSessionManagerClosesStaleClientWhenAddressRemovedDuringStart', 'TestGetXidUnwrapsRpcMessage']
    for test in tests:
        assert '--- PASS: ' + test + ' ' in regression, test
    assert '\nFAIL' not in regression
    original = {}
    with tarfile.open(directory / 'original-go.tar.gz', 'r:gz') as archive:
        for member in archive:
            if member.isfile():
                name = '/'.join(member.name.split('/')[1:])
                original[name] = hashlib.sha256(archive.extractfile(member).read()).hexdigest()
    assert len(original) == 845
    parent = load(directory / 'parent-manifest.json'); candidate = load(directory / 'candidate-manifest.json')
    assert parent['requires'] == {} and candidate['requires'] == {parent['patch']: parent['patch_sha256']}
    expected = dict(original)
    for label, manifests in [('parent', [parent]), ('candidate', [parent, candidate])]:
        for manifest in manifests:
            assert manifest['go_pin'] == profile['go_pin']
            base = ROOT / 'compatibility/seata-go' / profile['go_pin']
            assert sha(base / manifest['patch']) == sha(directory / manifest['patch']) == manifest['patch_sha256']
            for item in manifest['files']:
                assert original[item['path']] == item['parent_sha256']
                expected[item['path']] = item['patched_sha256']
        before = load(directory / (label + '-before.json'))
        assert before == load(directory / (label + '-after.json'))
        assert {row['path']: row['sha256'] for row in before} == expected
        assert all(row['original_sha256'] == original[row['path']] for row in before)
    assert sum(expected[p] != original[p] for p in original) == 2
    cohort = Path(profile['work']) / 'source'
    for name, digest in expected.items():
        assert sha(cohort / name) == digest
    with zipfile.ZipFile(directory / 'source-inputs.zip') as snapshot:
        inputs = load(directory / 'source-inputs.json')
        assert set(snapshot.namelist()) == {row['path'] for row in inputs}
        for row in inputs:
            assert sha(ROOT / row['path']) == hashlib.sha256(snapshot.read(row['path'])).hexdigest() == row['sha256']
    report = dict(status='GO_EOF_RECONNECT_TDD_AUDITED', behavioral_red=True, candidate_green=True,
        required_regressions=len(tests), total_passing_tests=regression.count('--- PASS:'), original_files=845,
        patched_original_files=2, dependencies_unchanged=True, whole_plan_complete=False, auditor_sha256=sha(Path(__file__)))
    (directory / 'audit.json').write_bytes((json.dumps(report, indent=2) + '\n').encode())
    return report


if __name__ == '__main__':
    print(json.dumps(verify(ROOT / sys.argv[1])))
