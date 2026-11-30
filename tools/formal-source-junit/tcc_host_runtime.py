"""Normal TCC host with two real actions against the unmodified pinned Java TC."""
import argparse
import datetime
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
import uuid
import struct
import zlib
import zipfile
from native_rm_host_recovery import reg, BASE
from rm_host_recovery_proxy import RecoveryWireProxy
from tcc_binding_runtime import ROOT, IMAGE


def run(versions=('199', '185'), directions=('commit', 'rollback')):
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S') + '_' + uuid.uuid4().hex[:8]
    out = ROOT / 'docs/phase-4/evidence/mysql-rm-host-tcc-runtime' / stamp
    work = Path('E:/codex-builds') / ('normal-tcc-host-' + stamp)
    out.mkdir(parents=True)
    (work / 'data').mkdir(parents=True)
    env = os.environ | dict(TEMP=str(work), TMP=str(work), DOCKER_CONFIG='D:/Temp/seata-docker-config')
    for key in ['JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS', 'SEATA_JAVA_MYSQL_TLS', 'SEATA_CONFIG_NAME', 'SEATA_ENV']:
        env.pop(key, None)
    commands = []
    processes = []
    container = None
    relay = None
    gates = []
    password = 'seata-mysql-fixture-only'

    def need(ok, message):
        if not ok:
            raise RuntimeError(message)

    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def save(path, value):
        path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')

    def command(label, argv, data=None, check=True):
        value = subprocess.run(list(map(str, argv)), input=data, cwd=work, env=env,
            capture_output=True, timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)
        (out / (label + '.stdout')).write_bytes(value.stdout)
        (out / (label + '.stderr')).write_bytes(value.stderr)
        commands.append(dict(label=label, exit_code=value.returncode))
        save(out / 'commands.json', commands)
        need(not check or value.returncode == 0, label + ': ' + (value.stdout + value.stderr)[-2500:].decode(errors='replace'))
        return value

    def port():
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            return sock.getsockname()[1]

    def wait_file(path, process, timeout=30):
        deadline = time.monotonic() + timeout
        while not path.is_file():
            need(process.poll() is None, 'Actor exited before ' + path.name)
            need(time.monotonic() < deadline, 'Actor deadline: ' + path.name)
            time.sleep(.05)

    def spawn(argv, folder, label, extra=None):
        with (folder / (label + '.stdout')).open('wb') as stdout, (folder / (label + '.stderr')).open('wb') as stderr:
            process = subprocess.Popen(list(map(str, argv)), cwd=work, env=env | (extra or {}),
                stdout=stdout, stderr=stderr, creationflags=subprocess.CREATE_NO_WINDOW)
        processes.append(process)
        return process

    def fetch(address, path):
        connection = http.client.HTTPConnection(address, timeout=3)
        try:
            connection.request('GET', path, headers={'Authorization': 'Bearer normal-tcc-host-token-12345678901234567890'})
            response = connection.getresponse()
            return dict(status=response.status, body=response.read().decode())
        finally:
            connection.close()

    def readiness(address, expected, process):
        deadline = time.monotonic() + 12
        observations = []
        while True:
            need(process.poll() is None, 'Host exited during readiness check')
            observations.append(fetch(address, '/readyz'))
            if observations[-1]['status'] == expected:
                return observations
            need(time.monotonic() < deadline, 'Readiness did not become ' + str(expected))
            time.sleep(.1)

    def journal_states(data):
        need(data[:8] == b'SRMJNL01', 'Unexpected journal header')
        at, result = 8, []
        while at < len(data):
            if at + 4 > len(data):
                return []
            length = struct.unpack('>I', data[at:at+4])[0]
            at += 4
            if at + length > len(data):
                return []
            row = data[at:at+length]
            need(length >= 13 and zlib.crc32(row[:-4]) == struct.unpack('>I', row[-4:])[0], 'Journal CRC differs')
            result.append(row[8])
            at += length
        return result

    inputs = sorted([p for base in ['crates', 'examples/mysql_rm_host'] for p in (ROOT / base).rglob('*')
                     if p.is_file() and p.suffix in ['.rs', '.toml', '.sql']]
                    + [ROOT / 'Cargo.toml', ROOT / 'Cargo.lock', Path(__file__).resolve(),
                       ROOT / 'tools/formal-source-junit/rm_host_recovery_proxy.py',
                       ROOT / 'tools/formal-source-junit/verify_tcc_host.py',
                       ROOT / 'tools/formal-source-junit/tcc_host_controls.py',
                       ROOT / 'tools/java-go-at-shared-lock/proxy.py'])
    sources = [dict(path=p.relative_to(ROOT).as_posix(), sha256=sha(p)) for p in inputs]
    save(out / 'source-inputs.json', sources)
    with zipfile.ZipFile(out / 'source-inputs.zip', 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in inputs:
            archive.writestr(path.relative_to(ROOT).as_posix(), path.read_bytes())

    try:
        jar = reg.ORACLE / 'server/target/seata-server.jar'
        need(sha(jar) == reg.JAR_SHA, 'Pinned original TC JAR differs')
        need(command('java-pin', ['git', '-C', reg.ORACLE, 'rev-parse', 'HEAD']).stdout.decode().strip() == reg.PIN, 'Java pin differs')
        drivers = [Path(r['path']) for r in json.loads((BASE / 'dependencies.json').read_bytes()) if Path(r['path']).name == 'mysql-connector-java-8.0.27.jar']
        need(len(drivers) == 1, 'Pinned driver missing')
        driver = drivers[0]
        row = next(r for r in json.loads((BASE / 'dependencies.json').read_bytes()) if Path(r['path']) == driver)
        need(sha(driver) == row['sha256'], 'Pinned driver differs')
        save(out / 'original-java.json', dict(pin=reg.PIN, jar_sha256=sha(jar), driver_sha256=sha(driver), test_overlay=False))
        db_port, tc_port = port(), port()
        container = command('create', ['docker', 'create', '--pull=never', '--name', 'normal-tcc-' + stamp.replace('_', '-'),
            '--label', 'seata.tcc.normal.owner=' + stamp, '--mount', 'type=bind,source=' + (work / 'data').as_posix() + ',target=/var/lib/mysql',
            '-p', f'127.0.0.1:{db_port}:3306', '-e', 'MYSQL_ROOT_PASSWORD=' + password, '-e', 'MYSQL_ROOT_HOST=%',
            '-e', 'MYSQL_DATABASE=admission', IMAGE]).stdout.decode().strip()
        command('start', ['docker', 'start', container])
        mysql = ['docker', 'exec', '-e', 'MYSQL_PWD=' + password, container, 'mysql', '-h127.0.0.1', '-uroot', '-r', '-N', '-B', 'admission', '-e']
        deadline = time.monotonic() + 120
        while subprocess.run(mysql + ['SELECT 1'], env=env, capture_output=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW).returncode:
            need(time.monotonic() < deadline, 'MySQL startup deadline')
            time.sleep(.3)
        ddl = command('original-server-schema', ['git', '-C', reg.ORACLE, 'show', reg.PIN + ':script/server/db/mysql.sql']).stdout
        command('apply-original-schema', ['docker', 'exec', '-i', '-e', 'MYSQL_PWD=' + password, container, 'mysql', '-uroot', 'admission'], ddl)
        config = (ROOT / 'docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml').read_text()
        config = re.sub(r'service-port: \d+', 'service-port: ' + str(tc_port), config)
        config = re.sub(r'path: .*?/logs', 'path: ' + (work / 'logs').as_posix(), config)
        config = re.sub(r'jdbc:mysql://127\.0\.0\.1:\d+/admission', f'jdbc:mysql://127.0.0.1:{db_port}/admission', config)
        (work / 'application.yml').write_text(config, encoding='utf-8')
        (out / 'application.yml').write_text(config, encoding='utf-8')
        tc = spawn([reg.JAVA, '-XX:ActiveProcessorCount=2', '-Xmx384m', '-Djava.io.tmpdir=' + str(work), '-Duser.home=' + str(work),
            '-Dspring.config.location=file:' + (work / 'application.yml').as_posix(), '-Dloader.path=' + driver.as_posix(),
            '-cp', jar, 'org.springframework.boot.loader.launch.PropertiesLauncher', '-h', '127.0.0.1'], out, 'tc')
        deadline = time.monotonic() + 60
        while b'service listen port:' not in (out / 'tc.stdout').read_bytes():
            need(tc.poll() is None and time.monotonic() < deadline, 'Original TC startup failed')
            time.sleep(.2)
        for version in versions:
            command(version + '-rustc', ['rustc', '+' + ('1.99.0' if version == '199' else '1.85.0'), '-Vv'])
            manifest = Path('E:/codex-builds/tcc-host-live-build-' + version + '.jsonl')
            artifacts = [Path(r['executable']) for line in manifest.read_text().splitlines() if line.startswith('{')
                and (r := json.loads(line)).get('executable') and r['target']['name'] == 'live_tcc_host']
            need(len(artifacts) == 1, 'Unique TCC actor missing')
            artifact = work / ('live-tcc-host-' + version + '.exe')
            artifact.write_bytes(artifacts[0].read_bytes())
            for direction, mode in [(d, m) for d in directions for m in ['normal', 'recover']]:
                label = version + '-' + direction + '-' + mode
                evidence = out / label
                evidence.mkdir()
                case = work / label
                case.mkdir()
                listener = port()
                relay = RecoveryWireProxy(evidence, listener, tc_port)
                relay.start()
                extra = dict(SEATA_TCC_HOST_OUT=str(case), SEATA_TCC_HOST_DIRECTION=direction,
                    SEATA_TCC_HOST_APPLICATION_ID='tcc-' + stamp[-8:] + '-' + version + '-' + direction[0] + mode[0],
                    SEATA_MYSQL_PORT=str(db_port), SEATA_MYSQL_DATABASE='admission', SEATA_MYSQL_PASSWORD=password,
                    SEATA_RM_ENDPOINT=f'127.0.0.1:{listener}', SEATA_TM_ENDPOINT=f'127.0.0.1:{listener}',
                    SEATA_TCC_HOST_TOKEN='normal-tcc-host-token-12345678901234567890')
                command(label + '-logging', mysql + ["SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON"])
                producer = spawn([artifact, '--ignored', '--exact', 'original_tc_two_action_producer', '--nocapture'], evidence, 'producer', extra)
                wait_file(case / 'tried.json', producer)
                client = json.loads((ROOT / 'crates/seata_client/tests/data/client_config.json').read_bytes())
                client['roles'] = 'rm'
                client['identity'] = dict(version='1.1.0', application_id=extra['SEATA_TCC_HOST_APPLICATION_ID'], transaction_service_group='rm-group')
                client['network']['endpoint'] = f'127.0.0.1:{listener}'
                client['startup_timeout_ms'] = 10000
                save(case / 'client.json', client)
                host = dict(schema_version=1, transaction_mode='tcc', database=dict(host='127.0.0.1', port=db_port, user='root',
                    password_env='SEATA_MYSQL_PASSWORD', database='admission', maximum_connections=4, acquire_timeout_ms=2000,
                    operation_timeout_ms=5000, no_auto_value_on_zero=False, tls=dict(mode='insecure_loopback')),
                    journal=dict(path=str(case / 'host.log'), max_branches=16, max_file_bytes=1048576, max_record_bytes=65536, max_leases=16),
                    metrics=dict(address='127.0.0.1:0', token_env='SEATA_TCC_HOST_TOKEN'))
                save(case / 'host.json', host)
                host_process = spawn([artifact, '--ignored', '--exact', 'serve_normal_tcc_host', '--nocapture'], evidence, 'host', extra | dict(SEATA_TCC_HOST_ROLE='host'))
                wait_file(case / 'host-started.json', host_process)
                address = json.loads((case / 'host-started.json').read_bytes())['probe']
                checks = [dict(stage='initial', observations=readiness(address, 200, host_process))]
                for table, mutation, restore in [
                    ('fence', 'ALTER TABLE seata_rs_tcc_fence_v1 ALTER COLUMN schema_version SET DEFAULT 2', 'ALTER TABLE seata_rs_tcc_fence_v1 ALTER COLUMN schema_version SET DEFAULT 1'),
                    ('context', 'ALTER TABLE seata_rs_tcc_context_v1 ADD COLUMN host_probe_extra INT NULL', 'ALTER TABLE seata_rs_tcc_context_v1 DROP COLUMN host_probe_extra')]:
                    command(label + '-' + table + '-damage', mysql + [mutation])
                    checks.append(dict(stage=table + '-damaged', observations=readiness(address, 503, host_process)))
                    command(label + '-' + table + '-restore', mysql + [restore])
                    checks.append(dict(stage=table + '-restored', observations=readiness(address, 200, host_process)))
                save(evidence / 'health.json', dict(pid=host_process.pid, checks=checks))
                gate = None
                if mode == 'recover':
                    tried = json.loads((case / 'tried.json').read_bytes())
                    need(len(tried['branches']) == 2, 'Two original business rows required')
                    gate_output = evidence / 'business-gate.stdout'
                    with gate_output.open('wb') as stdout, (evidence / 'business-gate.stderr').open('wb') as stderr:
                        gate = subprocess.Popen(['docker', 'exec', '-i', '-e', 'MYSQL_PWD=' + password, container, 'mysql',
                            '-h127.0.0.1', '-uroot', '-N', '-B', '--unbuffered', 'admission'], env=env,
                            stdin=subprocess.PIPE, stdout=stdout, stderr=stderr, creationflags=subprocess.CREATE_NO_WINDOW)
                    gates.append(gate)
                    gate.stdin.write(b"BEGIN; SELECT id FROM tcc_managed WHERE id IN (1,2) FOR UPDATE; SELECT 'BUSINESS_GATE_READY';\n")
                    gate.stdin.flush()
                    deadline = time.monotonic() + 10
                    while b'BUSINESS_GATE_READY' not in gate_output.read_bytes():
                        need(gate.poll() is None and time.monotonic() < deadline, 'Original business row gate was not held')
                        time.sleep(.05)
                (case / 'end').write_text('end\n')
                if mode == 'recover':
                    deadline = time.monotonic() + 12
                    while True:
                        metrics = fetch(address, '/metrics')
                        save(evidence / 'pending-last-observation.json', metrics)
                        observed = re.search(r'seata_rm_journal_branches\{phase="' + direction + r'",state="pending"\} ([12])(?:\n|$)', metrics['body'])
                        if metrics['status'] == 200 and observed:
                            save(evidence / 'pending-metrics.json', metrics)
                            break
                        need(host_process.poll() is None and time.monotonic() < deadline, 'Original callback did not persist Pending')
                        time.sleep(.02)
                    host_process.kill()
                    host_process.wait(timeout=10)
                    pending = (case / 'host.log').read_bytes()
                    states = journal_states(pending)
                    need(1 <= len(states) <= 2 and all(state == 1 for state in states), 'Killed host changed Pending state')
                    (evidence / 'pending-journal.bin').write_bytes(pending)
                    first_pid = host_process.pid
                    host_process = spawn([artifact, '--ignored', '--exact', 'serve_normal_tcc_host', '--nocapture'], evidence,
                        'host-recovered', extra | dict(SEATA_TCC_HOST_ROLE='host-recovered'))
                    wait_file(case / 'host-recovered-started.json', host_process)
                    need(host_process.pid != first_pid, 'Recovery reused original process')
                    gate.stdin.write(b'ROLLBACK;\nquit\n')
                    gate.stdin.flush()
                    gate.wait(timeout=10)
                    need(gate.returncode == 0, 'Business row gate release failed')
                    save(evidence / 'recovery.json', dict(first_pid=first_pid, recovered_pid=host_process.pid, killed=True,
                        original_pending_sha256=sha(evidence / 'pending-journal.bin'), gate_release_exit=gate.returncode))
                producer.wait(timeout=90)
                need(producer.returncode == 0 and (case / 'completed.json').is_file(), 'Original two-action global failed: ' + label)
                command(label + '-fence', mysql + ['SELECT HEX(xid),branch_id,HEX(resource_id),status FROM seata_rs_tcc_fence_v1 ORDER BY resource_id'])
                command(label + '-business', mysql + ['SELECT id,v FROM tcc_managed ORDER BY id'])
                command(label + '-tc', mysql + ['SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table)'])
                (case / ('host-recovered-stop' if mode == 'recover' else 'host-stop')).write_text('stop\n')
                host_process.wait(timeout=20)
                need(host_process.returncode == 0, 'Normal host shutdown failed')
                command(label + '-logging-stop', mysql + ['SET GLOBAL general_log=OFF'])
                command(label + '-queries', mysql + ['SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log ORDER BY event_time,thread_id'])
                relay.close()
                relay = None
                for path in case.glob('*.json'):
                    (evidence / path.name).write_bytes(path.read_bytes())
                (evidence / 'host.log').write_bytes((case / 'host.log').read_bytes())
                save(evidence / 'execution.json', dict(binary=str(artifact), sha256=sha(artifact), producer_pid=producer.pid,
                    host_pid=host_process.pid, producer_exit=producer.returncode, host_exit=host_process.returncode))
        for row in sources:
            need(sha(ROOT / row['path']) == row['sha256'], 'Executed source drift: ' + row['path'])
        full_matrix = list(versions) == ['199', '185'] and list(directions) == ['commit', 'rollback']
        save(out / 'result.json', dict(status='NORMAL_TCC_HOST_DUAL_NATIVE_NORMAL_AND_RECOVERY_PASSED' if full_matrix else 'SCOPED_NORMAL_TCC_HOST_RUNTIME_PASSED',
            versions=list(versions), directions=list(directions), globals=len(versions)*len(directions)*2,
            full_host_gate=False, recovery_verified=True, full_native_matrix=full_matrix))
    finally:
        if relay:
            relay.close()
        for gate in gates:
            if gate.poll() is None:
                gate.kill()
            gate.wait(timeout=15)
        for process in reversed(processes):
            if process.poll() is None:
                process.kill()
            process.wait(timeout=15)
        save(out / 'process-cleanup.json', [dict(pid=p.pid, exit_code=p.returncode) for p in processes])
        if container:
            state = json.loads(command('inspect', ['docker', 'inspect', container]).stdout)[0]
            need(state['Id'] == container and state['Image'] == IMAGE and state['Config']['Labels'].get('seata.tcc.normal.owner') == stamp, 'Owned MySQL identity changed')
            command('mysql-log', ['docker', 'logs', container], check=False)
            command('stop', ['docker', 'stop', '--time', '10', container])
            command('remove', ['docker', 'rm', container])
            missing = command('confirm-removed', ['docker', 'inspect', container], check=False)
            need(missing.returncode != 0, 'Owned MySQL remains')
            save(out / 'cleanup.json', dict(owned_container_removed=True))
        save(out / 'catalog.json', [dict(path=p.relative_to(out).as_posix(), sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name != 'catalog.json'])
        print(out, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--rust', choices=['199', '185'])
    parser.add_argument('--direction', choices=['commit', 'rollback'])
    args = parser.parse_args()
    run([args.rust] if args.rust else ['199', '185'], [args.direction] if args.direction else ['commit', 'rollback'])
