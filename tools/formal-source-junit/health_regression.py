"""Exercise authenticated health routes and a registration-bypass counterexample."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    files = [ROOT/'Cargo.toml', ROOT/'Cargo.lock', Path(__file__).resolve(),
             ROOT/'docs/phase-1/client-health-contract.md']
    for directory in ['crates', 'third_party']:
        files += [p for p in (ROOT/directory).rglob('*') if p.is_file()]
    frozen = {p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(set(files))}
    save(out/'source-inputs.json', frozen)
    work = Path('D:/codex-builds')/('health-counterexample-'+out.name)
    work.mkdir(parents=True, exist_ok=False)
    candidate = work/'workspace'
    package = candidate/'crates/seata_observability'
    shutil.copytree(ROOT/'crates/seata_observability', package)
    for name in ['seata_client', 'seata_transport']:
        shutil.copytree(ROOT/'crates'/name/'tests/support', candidate/'crates'/name/'tests/support')
    manifest = (ROOT/'Cargo.toml').read_text(encoding='utf-8')
    manifest = re.sub(r'^members = .*$', 'members = ["crates/seata_observability"]', manifest, flags=re.M)
    manifest = re.sub(r'^exclude = .*\n', '', manifest, flags=re.M)
    manifest = manifest.replace('path = "third_party/', 'path = "'+ROOT.as_posix()+'/third_party/')
    (candidate/'Cargo.toml').write_text(manifest, encoding='utf-8')
    manifest = (package/'Cargo.toml').read_text(encoding='utf-8')
    manifest = manifest.replace('path = "../', 'path = "'+ROOT.as_posix()+'/crates/')
    (package/'Cargo.toml').write_text(manifest, encoding='utf-8')
    shutil.copyfile(ROOT/'Cargo.lock', candidate/'Cargo.lock')
    source = package/'src/readiness_monitor.rs'
    original = source.read_text(encoding='utf-8')
    anchor = 'registered && self.is_accepting()'
    assert original.count(anchor) == 1
    source.write_text(original.replace(anchor, '{ let _ = registered; self.is_accepting() }'), encoding='utf-8')
    (out/'readiness_monitor.original.rs').write_text(original, encoding='utf-8')
    shutil.copytree(candidate, out/'counterexample')
    env = os.environ | dict(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'), TEMP='D:/Temp', TMP='D:/Temp',
                            CARGO_PROFILE_TEST_DEBUG='0', CARGO_PROFILE_DEV_DEBUG='0', CARGO_INCREMENTAL='0', CARGO_BUILD_JOBS='2')
    commands = []

    def command(label, args, expected=0, cwd=ROOT):
        print(label, flush=True)
        result = subprocess.run(args, cwd=cwd, env=env, capture_output=True, timeout=1200,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        (out/(label+'.stdout')).write_bytes(result.stdout)
        (out/(label+'.stderr')).write_bytes(result.stderr)
        commands.append(dict(label=label, argv=args, cwd=str(cwd), target=env['CARGO_TARGET_DIR'], exit_code=result.returncode))
        save(out/'commands.json', commands)
        assert result.returncode == expected, (label, (result.stdout+result.stderr)[-4000:])
        return result.stdout

    for version in ['1.99', '1.85']:
        env['CARGO_TARGET_DIR'] = str(ROOT.parent/('.seata-target-nodebug' if version == '1.99' else '.seata-target-nodebug-185'))
        base = ['cargo', '+'+version+'.0']
        command(version+'-workspace', base+['test', '--offline', '--locked', '--workspace', '--all-features'])
        command(version+'-clippy', base+['clippy', '--offline', '--locked', '-p', 'seata-observability', '--all-targets', '--all-features', '--', '-D', 'warnings'])
        command(version+'-default', base+['test', '--offline', '--locked', '-p', 'seata-observability', '--no-default-features'])
        command(version+'-default-clippy', base+['clippy', '--offline', '--locked', '-p', 'seata-observability', '--all-targets', '--no-default-features', '--', '-D', 'warnings'])
        env['CARGO_TARGET_DIR'] = str(work/('target-'+version))
        raw = command(version+'-registration-bypass', base+['test', '--offline', '-p', 'seata-observability', '--features', 'client_readiness',
                      '--test', 'client_health', 'registration_and_irreversible_drain_control_http_readiness', '--', '--exact'], expected=101, cwd=candidate)
        assert b'test result: FAILED. 0 passed; 1 failed;' in raw
        assert b'HTTP/1.1 503' in raw
    assert all(digest(ROOT/name) == value for name, value in frozen.items()), 'source drift'
    save(out/'source-end.json', frozen)
    save(out/'catalog.json', {p.relative_to(out).as_posix(): digest(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name != 'catalog.json'})
    print('PASS '+str(out), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args().output.resolve())
