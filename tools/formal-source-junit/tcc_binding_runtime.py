"""Run the exact TCC deployment probes against an exclusively owned pinned MySQL."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[2]
IMAGE = 'sha256:a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902'


def run():
    token = datetime.datetime.now().strftime('%Y%m%d_%H%M%S') + '_' + uuid.uuid4().hex[:8]
    out = ROOT / 'docs/phase-4/evidence/mysql-rm-host-tcc-binding' / token
    work = Path('E:/codex-builds') / ('tcc-binding-' + token)
    out.mkdir(parents=True)
    (work / 'data').mkdir(parents=True)
    password = uuid.uuid4().hex
    name = 'tcc-binding-' + token.replace('_', '-')
    env = os.environ | dict(DOCKER_CONFIG='D:/Temp/seata-docker-config', TEMP='D:/Temp', TMP='D:/Temp')
    for key in ['SEATA_JAVA_MYSQL_TLS', 'RUSTC', 'RUSTDOC']:
        env.pop(key, None)
    commands = []

    def save(path, data):
        path.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')

    def command(label, args, *, check=True, timeout=120):
        value = subprocess.run(list(map(str, args)), cwd=ROOT, env=env, capture_output=True,
                               timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
        (out / (label + '.stdout')).write_bytes(value.stdout)
        (out / (label + '.stderr')).write_bytes(value.stderr)
        commands.append(dict(label=label, exit_code=value.returncode))
        save(out / 'commands.json', commands)
        if check and value.returncode:
            raise RuntimeError(label + ': ' + (value.stdout + value.stderr)[-3000:].decode(errors='replace'))
        return value

    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    inputs = sorted([p for base in ['crates', 'examples/mysql_rm_host']
                     for p in (ROOT / base).rglob('*') if p.is_file() and p.suffix in ['.rs', '.toml', '.sql']]
                    + [ROOT / 'Cargo.toml', ROOT / 'Cargo.lock', Path(__file__).resolve()])
    sources = [dict(path=p.relative_to(ROOT).as_posix(), sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in inputs]
    save(out / 'source-inputs.json', sources)
    with zipfile.ZipFile(out / 'source-inputs.zip', 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for p in inputs:
            archive.writestr(p.relative_to(ROOT).as_posix(), p.read_bytes())
    container = None
    try:
        container = command('create', ['docker', 'create', '--pull=never', '--name', name,
            '--label', 'seata.tcc.binding.owner=' + token, '--mount',
            'type=bind,source=' + (work / 'data').as_posix() + ',target=/var/lib/mysql',
            '-p', '127.0.0.1:' + str(port) + ':3306', '-e', 'MYSQL_ROOT_PASSWORD=' + password,
            '-e', 'MYSQL_ROOT_HOST=%', '-e', 'MYSQL_DATABASE=admission', IMAGE]).stdout.decode().strip()
        command('start', ['docker', 'start', container])
        mysql = ['docker', 'exec', '-e', 'MYSQL_PWD=' + password, container, 'mysql',
                 '-h127.0.0.1', '-uroot', '-r', '-N', '-B', 'admission', '-e']
        deadline = time.monotonic() + 120
        while True:
            ready = subprocess.run(mysql + ['SELECT VERSION()'], env=env, capture_output=True,
                                   timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
            if ready.returncode == 0:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError('Owned MySQL startup deadline')
            time.sleep(.3)
        command('server', mysql + ['SELECT VERSION(),@@server_uuid,@@GLOBAL.innodb_flush_log_at_trx_commit'])
        for version in ['199', '185']:
            manifest = Path('D:/Temp/tcc-binding-build-' + version + '.jsonl')
            rows = [json.loads(line) for line in manifest.read_text().splitlines() if line.startswith('{')]
            binaries = [Path(row['executable']) for row in rows if row.get('executable')
                        and row['target']['name'] == 'live_tcc_binding']
            if len(binaries) != 1:
                raise RuntimeError('Missing unique test binary: ' + version)
            binary = binaries[0]
            command(version + '-rustc', ['rustc', '+' + ('1.99.0' if version == '199' else '1.85.0'), '-Vv'])
            case = out / version
            case.mkdir()
            observations = work / version
            observations.mkdir()
            artifact = observations / 'live_tcc_binding.exe'
            artifact.write_bytes(binary.read_bytes())
            command(version + '-logging', mysql + ["SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON"])
            test_env = env | dict(SEATA_TCC_BINDING_OWNED='1', SEATA_MYSQL_DATABASE='admission',
                SEATA_MYSQL_PORT=str(port), SEATA_MYSQL_PASSWORD=password, SEATA_TCC_OUT=str(observations))
            value = subprocess.run([str(artifact), '--ignored', '--test-threads=1', '--nocapture'],
                cwd=ROOT, env=test_env, capture_output=True, timeout=90,
                creationflags=subprocess.CREATE_NO_WINDOW)
            (case / 'test.stdout').write_bytes(value.stdout)
            (case / 'test.stderr').write_bytes(value.stderr)
            save(case / 'execution.json', dict(binary=str(artifact), sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(), exit_code=value.returncode))
            command(version + '-logging-stop', mysql + ['SET GLOBAL general_log=OFF'])
            command(version + '-queries', mysql + ["SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log ORDER BY event_time,thread_id"])
            for path in observations.glob('*.json'):
                (case / path.name).write_bytes(path.read_bytes())
            if value.returncode != 0 or b'test result: ok. 2 passed;' not in value.stdout:
                raise RuntimeError('Real binding tests failed ' + version + ': ' + (value.stdout + value.stderr)[-3000:].decode(errors='replace'))
            command(version + '-physical-rows', mysql + ['SELECT (SELECT COUNT(*) FROM seata_rs_tcc_fence_v1),(SELECT COUNT(*) FROM seata_rs_tcc_context_v1),(SELECT COUNT(*) FROM tcc_managed)'])
        for row in sources:
            if hashlib.sha256((ROOT / row['path']).read_bytes()).hexdigest() != row['sha256']:
                raise RuntimeError('Executed source changed: ' + row['path'])
        save(out / 'result.json', dict(status='TCC_BINDING_DUAL_NATIVE_PASSED', versions=['1.99', '1.85'], full_host_gate=False))
    finally:
        if container:
            state = json.loads(command('inspect', ['docker', 'inspect', container]).stdout)[0]
            if state['Id'] != container or state['Image'] != IMAGE or state['Config']['Labels'].get('seata.tcc.binding.owner') != token:
                raise RuntimeError('Owned container identity changed')
            command('mysql-log', ['docker', 'logs', container], check=False)
            command('stop', ['docker', 'stop', '--time', '10', container])
            command('remove', ['docker', 'rm', container])
            missing = command('confirm-removed', ['docker', 'inspect', container], check=False)
            if missing.returncode == 0:
                raise RuntimeError('Owned container remains')
            save(out / 'cleanup.json', dict(owned_container_removed=True, work=str(work)))
        save(out / 'catalog.json', [dict(path=p.relative_to(out).as_posix(), sha256=hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(out.rglob('*')) if p.is_file() and p.name != 'catalog.json'])
        print(out, flush=True)


if __name__ == '__main__':
    run()
