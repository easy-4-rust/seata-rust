"""Real TCP EOF RED on 0007, then explicit 0008 candidate and lifecycle regressions."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import time
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PIN = '82570d905919c1c66bb025a3a5979f25390de498'
ARCHIVE = Path('D:/codex-builds/seata-go-exact-20261112.tar.gz')
ARCHIVE_SHA = 'a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'
GO = Path('C:/Program Files/Go/bin/go.exe')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_bytes((json.dumps(value, indent=2) + '\n').encode())


def main():
    token = time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:8]
    out = ROOT / 'docs/phase-5/evidence' / ('go-eof-reconnect-' + token)
    work = Path('D:/codex-builds') / ('go-eof-reconnect-' + token)
    cohort = work / 'source'
    out.mkdir(); cohort.mkdir(parents=True)
    env = os.environ | dict(TEMP='D:/Temp', TMP='D:/Temp', GOCACHE='D:/codex-builds/seata-go-cache',
        GOPATH='D:/codex-builds/seata-go-path', GOMODCACHE='D:/codex-builds/seata-go-path/pkg/mod',
        GOTMPDIR='D:/Temp', GOTOOLCHAIN='local', GOWORK='off', GOENV='off', CGO_ENABLED='0',
        GOPROXY='https://proxy.golang.org', GOSUMDB='sum.golang.org', GOPRIVATE='', GONOSUMDB='',
        GONOPROXY='', GOFLAGS='-mod=readonly -buildvcs=false')
    commands = []

    def command(label, args):
        result = subprocess.run(list(map(str, args)), cwd=cohort, env=env, capture_output=True,
            timeout=180, creationflags=subprocess.CREATE_NO_WINDOW)
        (out / (label + '.stdout')).write_bytes(result.stdout)
        (out / (label + '.stderr')).write_bytes(result.stderr)
        commands.append(dict(label=label, argv=list(map(str, args)), exit_code=result.returncode))
        save(out / 'commands.json', commands)
        return result

    expected = {}; changes = {}; owned = {}
    assert sha(ARCHIVE) == ARCHIVE_SHA
    shutil.copyfile(ARCHIVE, out / 'original-go.tar.gz')
    with tarfile.open(ARCHIVE, 'r:gz') as archive:
        for member in archive:
            if not member.isfile():
                continue
            name = '/'.join(member.name.split('/')[1:]); path = cohort / name
            assert path.resolve().is_relative_to(cohort.resolve())
            raw = archive.extractfile(member).read()
            path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(raw)
            expected[name] = hashlib.sha256(raw).hexdigest()
    assert len(expected) == 845

    def snapshot(label):
        actual = {p.relative_to(cohort).as_posix() for p in cohort.rglob('*') if p.is_file()}
        generated = {p for p in actual if '/logs/' in p or p.endswith('.log')}
        assert actual - generated == set(expected) | set(owned)
        rows = []
        for path, digest in expected.items():
            current = sha(cohort / path)
            assert current == changes.get(path, digest), path
            rows.append(dict(path=path, sha256=current, original_sha256=digest))
        for path, asset in owned.items():
            assert (cohort / path).read_bytes() == (ROOT / 'tools/formal-source-junit' / asset).read_bytes()
        save(out / (label + '.json'), rows)

    def apply(manifest_name, label):
        base = ROOT / 'compatibility/seata-go' / PIN
        manifest = json.loads((base / manifest_name).read_bytes()); patch = base / manifest['patch']
        assert sha(patch) == manifest['patch_sha256'] and manifest['go_pin'] == PIN
        for item in manifest['files']:
            assert sha(cohort / item['path']) == item['parent_sha256']
        assert command(label + '-check', ['git', '-c', 'core.autocrlf=false', 'apply', '--check', patch]).returncode == 0
        assert command(label + '-apply', ['git', '-c', 'core.autocrlf=false', 'apply', patch]).returncode == 0
        for item in manifest['files']:
            changes[item['path']] = item['patched_sha256']
        shutil.copyfile(patch, out / patch.name); save(out / (label + '-manifest.json'), manifest)
        return manifest

    def own(asset, name):
        path = 'pkg/remoting/getty/' + name
        owned[path] = asset
        shutil.copyfile(ROOT / 'tools/formal-source-junit' / asset, cohort / path)

    print('GO_EOF_RECONNECT ' + str(out), flush=True)
    inputs = [Path(__file__), ROOT / 'tools/formal-source-junit/GoEofReconnectRegression_test.go',
        ROOT / 'tools/formal-source-junit/GoEofReconnectGuards_test.go', ROOT / 'docs/phase-5/go-eof-reconnect-contract.md']
    save(out / 'source-inputs.json', [dict(path=p.relative_to(ROOT).as_posix(), sha256=sha(p)) for p in inputs])
    with zipfile.ZipFile(out / 'source-inputs.zip', 'w', zipfile.ZIP_DEFLATED) as z:
        for path in inputs:
            z.write(path, path.relative_to(ROOT).as_posix())
    save(out / 'profile.json', dict(go_pin=PIN, archive_sha256=ARCHIVE_SHA, work=str(work),
        compiler=str(GO), compiler_sha256=sha(GO), environment={k:env[k] for k in ['GOCACHE','GOMODCACHE','GOFLAGS','CGO_ENABLED']},
        candidate_only=True, fault='real loopback TCP EOF after original registration', whole_plan_complete=False))
    try:
        assert command('go-version', [GO, 'version']).returncode == 0
        parent = apply('heartbeat_future_manifest.json', 'parent')
        own('GoEofReconnectRegression_test.go', 'eof_reconnect_owned_test.go')
        snapshot('parent-before')
        args = [GO, 'test', '-count=1', '-run', '^TestOwnedEOFRecreatesStillAvailableEndpoint$', './pkg/remoting/getty']
        red = command('parent-red', args); text = (red.stdout + red.stderr).decode(errors='replace')
        assert red.returncode != 0 and 'closed EOF endpoint was not recreated while it remained registered' in text and '[build failed]' not in text, text[-5000:]
        snapshot('parent-after')
        print('GO_EOF_PARENT_BEHAVIOR_RED', flush=True)
        if not (ROOT / 'compatibility/seata-go' / PIN / 'eof_reconnect_manifest.json').exists():
            save(out / 'result.json', dict(status='EOF_PARENT_RED_AWAITING_CANDIDATE', original_behavior_red=True, whole_plan_complete=False))
            return
        candidate = apply('eof_reconnect_manifest.json', 'candidate')
        assert candidate['requires'] == {parent['patch']:parent['patch_sha256']}
        own('GoEofReconnectGuards_test.go', 'eof_reconnect_guards_owned_test.go')
        snapshot('candidate-before')
        assert command('candidate-green', args).returncode == 0
        assert command('candidate-regression', [GO, 'test', '-count=1', '-v', '-timeout=60s', '-run',
            'TestOwnedEOF|TestSessionManager|TestGetXid|TestSyncCallback|TestSendAsync|TestRepeatedTimeouts|TestSendSyncTimeout',
            './pkg/remoting/getty']).returncode == 0
        snapshot('candidate-after')
        save(out / 'result.json', dict(status='GETTY_EOF_RECONNECT_CANDIDATE_TDD_VERIFIED', original_behavior_red=True,
            candidate_green=True, original_files=845, patched_original_files=2, owned_test_files=2, whole_plan_complete=False))
        print('GO_EOF_CANDIDATE_GREEN ' + str(out), flush=True)
    except BaseException as error:
        save(out / 'failure.json', dict(type=type(error).__name__, message=str(error)))
        raise
    finally:
        save(out / 'catalog.json', [dict(path=p.relative_to(out).as_posix(), sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name != 'catalog.json'])


if __name__ == '__main__':
    main()
