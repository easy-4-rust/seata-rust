"""Audit original Go RM registration rejection without changing production authorization."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import uuid
from tc_certificate_auth_audit import source
from go_rm_registration_wire_verify import verify

ROOT = Path(__file__).resolve().parents[2]
BASE = '0be4ec02043598bd178d1979ce69ec4cc0f57698'
ARCHIVE_SHA = 'a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'


def load(path): return json.loads(path.read_bytes())
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path, value): path.write_bytes((json.dumps(value, indent=2) + '\n').encode())


def controls(original):
    work = Path('D:/codex-builds') / ('go-rm-registration-checker-' + uuid.uuid4().hex[:12])
    work.mkdir()
    for name in ['actor', 'bridge']: shutil.copytree(original / name, work / name)
    for name in ['tc-config.json', 'go-actor.stderr', 'go-actor-exit.json', 'physical.stdout', 'mysql-query-audit.stdout']:
        shutil.copyfile(original / name, work / name)
    verify(work); rejected = []
    def change(name, path, mutation):
        raw = path.read_bytes()
        try:
            path.write_bytes(mutation(raw))
            try: verify(work)
            except (AssertionError, KeyError): rejected.append(name)
            else: raise AssertionError('baseline checker accepted corruption: ' + name)
        finally: path.write_bytes(raw)
    wire = work / 'bridge/wire'
    response = next(p for p in wire.glob('*-server-*.bin') if p.read_bytes()[16:18] == b'\x00\x68')
    change('rm_identified_changed_to_true', response, lambda raw: raw[:18] + b'\x01' + raw[19:])
    change('rm_response_wrong_id', response, lambda raw: raw[:12] + (900).to_bytes(4, 'big') + raw[16:])
    change('business_value_changed', work / 'physical.stdout', lambda raw: raw.replace(b'100', b'93'))
    request = next(p for p in wire.glob('*-client-*.bin') if p.read_bytes()[16:18] == b'\x00\x67')
    moved = []
    try:
        for path in [request, response]:
            target = path.with_name('2-' + path.name.split('-', 1)[1]); assert not target.exists()
            path.rename(target); moved.append((path, target))
        try: verify(work)
        except (AssertionError, KeyError): rejected.append('rm_on_different_connection')
        else: raise AssertionError('different channel escaped baseline checker')
    finally:
        for path, target in moved: target.rename(path)
    verify(work); assert len(rejected) == 4
    save(original / 'verifier-negative-controls.json', dict(kind='offline copied evidence only', all_rejected=True, controls=rejected))
    return rejected


def main():
    directories = [ROOT / value for value in sys.argv[1:]]; assert len(directories) == 2
    versions = set(); results = []
    assert not subprocess.check_output(['git', 'diff', '--name-only', BASE, '--', 'crates', 'server', 'third_party', 'Cargo.toml', 'Cargo.lock'], cwd=ROOT).strip()
    for directory in directories:
        inputs = source(directory); profile = load(directory / 'profile.json'); version = profile['rust_version']
        assert version in ['1.99', '1.85'] and version not in versions; versions.add(version)
        assert profile['baseline_only'] and profile['expected_rm_identified'] is False
        assert profile['compatibility_patches'] == [] and profile['original_go_unmodified']
        assert sha(directory / 'original-go.tar.gz') == ARCHIVE_SHA
        before = load(directory / 'go-source-before.json'); assert before == load(directory / 'go-source-after.json') and len(before) == 845
        artifact = load(directory / 'go-artifact.json'); executable = Path(artifact['path']); assert sha(executable) == artifact['sha256']
        assert sha(Path('C:/Program Files/Go/bin/go.exe')) == artifact['compiler_sha256']
        cohort = executable.parent / 'source'; expected = {}; sums = set()
        with tarfile.open(directory / 'original-go.tar.gz', 'r:gz') as archive:
            for member in archive:
                if not member.isfile(): continue
                name = '/'.join(member.name.split('/')[1:]); raw = archive.extractfile(member).read()
                assert raw == (cohort / name).read_bytes(); expected[name] = hashlib.sha256(raw).hexdigest()
                if name == 'go.sum': sums = set(raw.decode().splitlines())
        assert expected == {row['path']: row['sha256'] for row in before}
        owned = 'tools/rust-tc-rm-registration-actor/main.go'
        assert {p.relative_to(cohort).as_posix() for p in cohort.rglob('*') if p.is_file()} == set(expected) | {owned}
        assert (cohort / owned).read_bytes() == (ROOT / 'tools/formal-source-junit/GoTcRmRegistrationActor.go').read_bytes()
        for line in (directory / 'go-build-info.stdout').read_text().splitlines():
            fields = line.split()
            if len(fields) == 4 and fields[0] in ['dep', '=>']: assert ' '.join(fields[1:]) in sums
        assert 'go1.25.3' in (directory / 'go-version.stdout').read_text()
        assert 'release: ' + version + '.0' in (directory / 'rustc.stdout').read_text()
        tc = load(directory / 'tc-artifact.json'); assert tc['source_commit'] == BASE and sha(Path(tc['path'])) == tc['sha256']
        for name in ['bridge', 'tc']: assert load(directory / (name + '-exit.json'))['exit_code'] == 0
        assert [json.loads(line)['event'] for line in (directory / 'tc.stdout').read_bytes().splitlines()] == ['ready', 'stopped']
        assert load(directory / 'cleanup.json')['removed'] is True
        assert len(list((directory / 'bridge/wire').glob('*.bin'))) == 4
        verified = verify(directory); negative = controls(directory)
        results.append(dict(path=directory.relative_to(ROOT).as_posix(), rust_version=version, sources=inputs,
            original_files=845, go_and_module_files=sum(n.endswith('.go') or n in ['go.mod', 'go.sum'] for n in expected),
            same_connection=verified['same_connection'], tm_identified=True, rm_identified=False,
            sql_open_returned_nil=True, controls=negative))
    assert versions == {'1.99', '1.85'}
    report = dict(status='ORIGINAL_GO_RM_REGISTRATION_BASELINE_AUDITED', baseline=BASE, results=results,
        production_modified=False, containers_removed=2, go_rm_complete=False, whole_plan_complete=False,
        auditor_sha256=sha(Path(__file__)))
    save(directories[0] / 'audit.json', report)
    for directory in directories:
        save(directory / 'catalog.json', [dict(path=p.relative_to(directory).as_posix(), sha256=sha(p)) for p in sorted(directory.rglob('*')) if p.is_file() and p.name != 'catalog.json'])
    print(json.dumps(report))


if __name__ == '__main__': main()
