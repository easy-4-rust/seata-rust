"""双版本完整回归，并在隔离 ORM 副本中破坏原回执映射以验证真实夹具。"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from java_writer_jdbc_profile_tc import ROOT, IMAGE, PASSWORD, need, save, sha
from validate_rbatis_mysql import verify as rbatis_verify
from validate_seaorm_borrowed import verify as seaorm_verify


def run(rbatis, seaorm):
    for packet, verify in [(rbatis, rbatis_verify), (seaorm, seaorm_verify)]:
        verify(packet, True)
        need(json.loads((packet / 'result.json').read_bytes())['batches'] is True, 'Batch packet required')
    out = rbatis / 'regression'; out.mkdir(exist_ok=False)
    frozen = {}
    for packet in [rbatis, seaorm]:
        for row in json.loads((packet / 'source-inputs.json').read_bytes()):
            need(row['path'] not in frozen or frozen[row['path']] == row['sha256'], 'ORM epochs differ')
            frozen[row['path']] = row['sha256']
    frozen[Path(__file__).relative_to(ROOT).as_posix()] = sha(Path(__file__))
    for path in sorted((ROOT / 'examples').rglob('*')):
        if path.is_file():
            name = path.relative_to(ROOT).as_posix(); frozen[name] = sha(path)
            target = out / 'source' / name; target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    save(out / 'source-inputs.json', frozen)
    candidate = Path('D:/codex-builds') / ('orm-batch-receipt-counterexample-' + rbatis.name) / 'workspace'
    candidate.mkdir(parents=True)
    for name, filename, old, new in [
        ('seata_orm_rbatis', 'rbatis_mysql_executor.rs', 'Value::U64(result.last_insert_id())', 'Value::U64(result.last_insert_id().saturating_add(1))'),
        ('seata_orm_seaorm', 'sea_orm_mysql_connection.rs', 'ProxyExecResult::new(result.last_insert_id(),', 'ProxyExecResult::new(result.last_insert_id().saturating_add(1),')]:
        package = candidate / 'crates' / name; shutil.copytree(ROOT / 'crates' / name, package)
        manifest = (package / 'Cargo.toml').read_text(encoding='utf-8').replace('path = "../', 'path = "' + ROOT.as_posix() + '/crates/')
        (package / 'Cargo.toml').write_text(manifest, encoding='utf-8')
        path = package / 'src' / filename; source = path.read_text(encoding='utf-8')
        need(source.count(old) == 1, 'Receipt mutation location differs')
        path.write_text(source.replace(old, new), encoding='utf-8')
    manifest = (ROOT / 'Cargo.toml').read_text(encoding='utf-8')
    manifest = re.sub(r'^members = .*$', 'members = ["crates/seata_orm_rbatis", "crates/seata_orm_seaorm"]', manifest, flags=re.M)
    manifest = re.sub(r'^exclude = .*\n', '', manifest, flags=re.M).replace('path = "third_party/', 'path = "' + ROOT.as_posix() + '/third_party/')
    (candidate / 'Cargo.toml').write_text(manifest, encoding='utf-8'); shutil.copyfile(ROOT / 'Cargo.lock', candidate / 'Cargo.lock')
    shutil.copytree(candidate, out / 'counterexample')
    counter = {p.relative_to(candidate).as_posix(): sha(p) for p in candidate.rglob('*') if p.is_file() and p.name != 'Cargo.lock'}
    save(out / 'counterexample-inputs.json', counter)
    env = os.environ | dict(CARGO_HOME=str(ROOT.parent / '.seata-cargo-cache'), TEMP='D:/Temp', TMP='D:/Temp', DOCKER_CONFIG='D:/Temp/seata-docker-config',
        CARGO_PROFILE_TEST_DEBUG='0', CARGO_PROFILE_DEV_DEBUG='0', CARGO_INCREMENTAL='0', CARGO_BUILD_JOBS='2')
    commands = []; totals = {}

    def command(label, args, cwd=ROOT, expected=0, timeout=1200, extra_env=None):
        print(label, flush=True)
        value = subprocess.run(list(map(str, args)), cwd=cwd, env=env | (extra_env or {}), capture_output=True, timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
        (out / (label + '.stdout')).write_bytes(value.stdout); (out / (label + '.stderr')).write_bytes(value.stderr)
        commands.append(dict(label=label, argv=list(map(str, args)), cwd=str(cwd), target=env.get('CARGO_TARGET_DIR'), exit_code=value.returncode)); save(out / 'commands.json', commands)
        need(value.returncode == expected, label + ': ' + (value.stdout + value.stderr)[-3000:].decode(errors='replace'))
        return value

    data = candidate.parent / 'data'; data.mkdir()
    container = command('create-counter-mysql', ['docker', 'create', '--pull=never', '--name', 'orm-batch-counter-' + rbatis.name.replace('_', '-'),
        '--label', 'seata.fixture.owner=' + rbatis.name, '--mount', 'type=bind,source=' + data.as_posix() + ',target=/var/lib/mysql',
        '-p', '127.0.0.1::3306', '-e', 'MYSQL_ROOT_PASSWORD=' + PASSWORD, '-e', 'MYSQL_ROOT_HOST=%', '-e', 'MYSQL_DATABASE=admission', IMAGE,
        '--auto-increment-increment=7', '--auto-increment-offset=3']).stdout.decode().strip()
    try:
        command('start-counter-mysql', ['docker', 'start', container])
        command('ready-counter-mysql', ['docker', 'exec', container, 'mysqladmin', '-h127.0.0.1', '-uroot', '-p' + PASSWORD, '--wait=60', 'ping'])
        address = command('counter-port', ['docker', 'port', container, '3306/tcp']).stdout.decode().strip()
        need(address.startswith('127.0.0.1:'), 'Counter DB must be loopback')
        formatting = [ROOT / 'crates' / name for name in [
            'seata_db_mysql/src/mysql/my_sql_insert_key_plan_tests.rs',
            'seata_orm_rbatis/tests/live_rbatis_mysql_java.rs', 'seata_orm_rbatis/tests/support/batch_item.rs',
            'seata_orm_rbatis/tests/support/batch_cases.rs', 'seata_orm_rbatis/tests/support/batch_observer.rs',
            'seata_orm_rbatis/tests/support/batch_capture.rs', 'seata_orm_seaorm/tests/live_borrowed_mysql_java.rs',
            'seata_orm_seaorm/tests/support/batch_cases.rs', 'seata_orm_seaorm/tests/support/batch_observer.rs']]
        command('format', ['rustfmt', '+1.85.0', '--check', '--edition', '2021', '--config', 'skip_children=true', *formatting])
        for version in ['1.99', '1.85']:
            env['CARGO_TARGET_DIR'] = str(ROOT.parent / ('.seata-target-nodebug' if version == '1.99' else '.seata-target-nodebug-185'))
            base = ['cargo', '+' + version + '.0']
            value = command(version + '-workspace', base + ['test', '--offline', '--locked', '--workspace', '--all-features'])
            rows = re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored', value.stdout)
            counts = [sum(int(row[i]) for row in rows) for i in range(3)]
            need(counts == [912, 0, 428], 'Workspace totals differ'); totals[version] = counts
            command(version + '-clippy', base + ['clippy', '--offline', '--locked', '-p', 'seata-db-mysql', '-p', 'seata-datasource', '-p', 'seata-orm-seaorm', '-p', 'seata-orm-rbatis', '--all-targets', '--all-features', '--', '-D', 'warnings'])
            command(version + '-orm-default', base + ['test', '--offline', '--locked', '-p', 'seata-orm-seaorm', '-p', 'seata-orm-rbatis'])
            env['CARGO_TARGET_DIR'] = str(candidate.parent / ('target-' + version))
            for orm, test, features in [('rbatis', 'live_rbatis_mysql_java', 'experimental_changed_commit'), ('seaorm', 'live_borrowed_mysql_java', 'experimental_changed_commit,borrowed_connection')]:
                local = candidate.parent / ('failed-' + orm + '-' + version)
                counter_env = dict(SEATA_MYSQL_PORT=address.rsplit(':', 1)[1], SEATA_MYSQL_DATABASE='admission', SEATA_MYSQL_PASSWORD=PASSWORD, SEATA_ORM_BATCH_LOCAL_OUT=str(local))
                value = command(version + '-' + orm + '-receipt-counterexample', base + ['test', '--offline', '-p', 'seata-orm-' + orm, '--features', features,
                    '--test', test, 'native_batch_receipts_and_failure_are_real', '--', '--ignored', '--exact', '--nocapture'], cwd=candidate, expected=101, extra_env=counter_env)
                need(b'test result: FAILED. 0 passed; 1 failed;' in value.stdout and b'original batch statement receipt' in value.stderr, 'Counterexample failed for wrong reason')
        need(all(sha(ROOT / name) == digest for name, digest in frozen.items()), 'Production source drift')
        need(all(sha(candidate / name) == digest for name, digest in counter.items()), 'Counterexample source drift')
        shutil.copyfile(candidate / 'Cargo.lock', out / 'counterexample.final.Cargo.lock')
        save(out / 'source-end.json', frozen)
        save(out / 'result.json', dict(status='passed', totals=totals, globals=56, counterexamples=4, rbatis=str(rbatis), seaorm=str(seaorm)))
    finally:
        command('stop-counter-mysql', ['docker', 'stop', '--time=15', container], timeout=40)
        save(rbatis / 'catalog.json', dict(members=[dict(path=p.relative_to(rbatis).as_posix(), sha256=sha(p)) for p in sorted(rbatis.rglob('*')) if p.is_file() and p.name != 'catalog.json']))
    print('ORM_BATCH_REGRESSION_PASS ' + str(rbatis), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--rbatis', type=Path, required=True); parser.add_argument('--seaorm', type=Path, required=True)
    args = parser.parse_args(); run(args.rbatis.resolve(), args.seaorm.resolve())
