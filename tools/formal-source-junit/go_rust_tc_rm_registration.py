"""Reproduce original Go AT driver RM registration rejection after accepted TM registration."""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import time
import uuid
import zipfile
from java250_rust_tc_tm import ROOT, JAVA, JAVAC, sha, save, port
from tc250_runtime import MYSQL
from go_rm_registration_wire_verify import verify

GO = Path('C:/Program Files/Go/bin/go.exe')
ARCHIVE = Path('D:/codex-builds/seata-go-exact-20261112.tar.gz')
ARCHIVE_SHA = 'a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else '1.99'
    assert version in ['1.99', '1.85']
    tool = 'stable' if version == '1.99' else '1.85.0'
    target = ROOT.parent / ('.seata-target-nodebug' if version == '1.99' else '.seata-target-nodebug-185')
    token = time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:8]
    out = ROOT / 'docs/phase-5/evidence' / ('go-rust-rm-registration-' + token)
    work = Path('D:/codex-builds') / ('go-rust-rm-registration-' + token)
    out.mkdir(); work.mkdir()
    for name in ['data', 'classes', 'tmp', 'java-home', 'actor', 'bridge', 'source']:
        (work / name).mkdir()
    env = os.environ | dict(DOCKER_CONFIG='D:/Temp/seata-docker-config', TEMP='D:/Temp', TMP='D:/Temp',
        CARGO_HOME=str(ROOT.parent / '.seata-cargo-cache'), CARGO_TARGET_DIR=str(target),
        CARGO_PROFILE_DEV_DEBUG='0', CARGO_PROFILE_TEST_DEBUG='0', CARGO_INCREMENTAL='0', CARGO_BUILD_JOBS='2',
        GOCACHE='D:/codex-builds/seata-go-cache', GOPATH='D:/codex-builds/seata-go-path',
        GOMODCACHE='D:/codex-builds/seata-go-path/pkg/mod', GOTMPDIR='D:/Temp', GOTOOLCHAIN='local',
        GOWORK='off', GOENV='off', CGO_ENABLED='0', GOPROXY='https://proxy.golang.org', GOSUMDB='sum.golang.org',
        GOPRIVATE='', GONOSUMDB='', GONOPROXY='', GOFLAGS='-mod=readonly -buildvcs=false')
    for key in ['JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS', 'SEATA_CONFIG_NAME', 'SEATA_ENV']:
        env.pop(key, None)
    commands = []; created = False; migrated = False; tc = None; bridge = None; actor = None
    db = 'go-rust-rm-registration-' + token.replace('_', '-'); password = 'tc-store-owned-fixture-only'

    def command(label, argv, expected=0, extra=None, timeout=120, cwd=None):
        result = subprocess.run(list(map(str, argv)), cwd=cwd or work, env=env | (extra or {}), capture_output=True,
                                timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
        (out / (label + '.stdout')).write_bytes(result.stdout); (out / (label + '.stderr')).write_bytes(result.stderr)
        commands.append(dict(label=label, argv=list(map(str, argv)), exit_code=result.returncode, environment=extra or {}))
        save(out / 'commands.json', commands)
        if expected is not None and result.returncode != expected:
            raise RuntimeError(label + ': ' + (result.stdout + result.stderr)[-3000:].decode(errors='replace'))
        return result

    def sql(label, text):
        return command(label, ['docker', 'exec', '-e', 'MYSQL_PWD=' + password, db, 'mysql', '-uroot',
                               '--batch', '--raw', '--skip-column-names', '-e', text]).stdout

    def cohort():
        rows = []
        with tarfile.open(ARCHIVE, 'r:gz') as archive:
            for member in archive:
                if not member.isfile(): continue
                relative = '/'.join(member.name.split('/')[1:]); path = work / 'source' / relative
                assert path.resolve().is_relative_to((work / 'source').resolve())
                raw = archive.extractfile(member).read(); assert path.read_bytes() == raw
                rows.append(dict(path=relative, sha256=sha(path)))
        assert len(rows) == 845
        originals = {row['path'] for row in rows}
        actual = {path.relative_to(work / 'source').as_posix() for path in (work / 'source').rglob('*') if path.is_file()}
        assert actual == originals | {'tools/rust-tc-rm-registration-actor/main.go'}
        assert (work / 'source/tools/rust-tc-rm-registration-actor/main.go').read_bytes() == (ROOT / 'tools/formal-source-junit/GoTcRmRegistrationActor.go').read_bytes()
        return rows

    def start(label, arguments, cwd, stdin=False):
        stdout = (out / (label + '.stdout')).open('wb'); stderr = (out / (label + '.stderr')).open('wb')
        save(out / (label + '-command.json'), dict(argv=list(map(str, arguments)), cwd=str(cwd)))
        child = subprocess.Popen(list(map(str, arguments)), cwd=cwd, env=env,
            stdin=subprocess.PIPE if stdin else subprocess.DEVNULL, stdout=stdout, stderr=stderr,
            creationflags=subprocess.CREATE_NO_WINDOW)
        return child, stdout, stderr

    def stop(label, child, stdout, stderr, shutdown=False):
        if child.poll() is None:
            try:
                if shutdown: child.communicate(input=b'shutdown\n', timeout=10)
                else: child.kill(); child.wait(timeout=10)
            except subprocess.TimeoutExpired: child.kill(); child.wait(timeout=10)
        stdout.close(); stderr.close()
        save(out / (label + '-exit.json'), dict(pid=child.pid, exit_code=child.returncode))

    print('GO_RUST_RM_REGISTRATION ' + str(out), flush=True)
    save(out / 'profile.json', dict(rust_version=version, go_pin='82570d905919c1c66bb025a3a5979f25390de498',
        original_go_unmodified=True, compatibility_patches=[], transport='explicit opaque mTLS bridge',
        registration_barrier='release only after independently observed original TM response',
        baseline_only=True, expected_rm_identified=False))
    try:
        assert sha(ARCHIVE) == ARCHIVE_SHA
        shutil.copyfile(ARCHIVE, out / 'original-go.tar.gz')
        with tarfile.open(ARCHIVE, 'r:gz') as archive:
            for member in archive:
                if not member.isfile(): continue
                path = work / 'source' / '/'.join(member.name.split('/')[1:])
                assert path.resolve().is_relative_to((work / 'source').resolve())
                path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(archive.extractfile(member).read())
        owned = work / 'source/tools/rust-tc-rm-registration-actor/main.go'; owned.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / 'tools/formal-source-junit/GoTcRmRegistrationActor.go', owned)
        save(out / 'go-source-before.json', cohort())
        inputs = [ROOT / 'Cargo.toml', ROOT / 'Cargo.lock', Path(__file__), ROOT / 'tools/formal-source-junit/GoTcRmRegistrationActor.go',
            ROOT / 'tools/formal-source-junit/JavaTcTlsBridge.java', ROOT / 'tools/formal-source-junit/JavaTcTlsBridgeHost.java',
            ROOT / 'tools/formal-source-junit/java250_rust_tc_tm.py', ROOT / 'docs/phase-5/go-rm-shared-channel-contract.md']
        inputs.extend(ROOT / ('tools/formal-source-junit/' + name) for name in [
            'go_rm_registration_wire_verify.py', 'java250_rm_wire_verify.py', 'java250_tm_wire_verify.py', 'tc250_runtime.py'])
        for name in ['server/seata_server', 'crates/seata_protocol', 'crates/seata_transport', 'third_party/sqlx_mysql']:
            inputs.extend(path for path in (ROOT / name).rglob('*') if path.is_file())
        source_rows = [dict(path=path.relative_to(ROOT).as_posix(), sha256=sha(path)) for path in sorted(inputs)]
        save(out / 'source-inputs.json', source_rows)
        with zipfile.ZipFile(out / 'source-inputs.zip', 'w', zipfile.ZIP_DEFLATED) as snapshot:
            for row in source_rows: snapshot.write(ROOT / row['path'], row['path'])
        command('go-version', [GO, 'version'])
        command('go-build', [GO, 'build', '-o', work / 'actor.exe', './tools/rust-tc-rm-registration-actor'], cwd=work / 'source', timeout=420)
        command('go-build-info', [GO, 'version', '-m', work / 'actor.exe'])
        save(out / 'go-artifact.json', dict(path=str(work / 'actor.exe'), sha256=sha(work / 'actor.exe'), compiler_sha256=sha(GO)))
        command('javac', [JAVAC, '-encoding', 'UTF-8', '-d', work / 'classes', ROOT / 'tools/formal-source-junit/JavaTcTlsBridge.java', ROOT / 'tools/formal-source-junit/JavaTcTlsBridgeHost.java'])
        command('pki', ['cargo', '+' + tool, 'test', '--offline', '--locked', '--manifest-path', ROOT / 'Cargo.toml', '-p',
            'seata-transport', '--features', 'tls', '--test', 'tls_transport', 'export_java_tls_material', '--', '--exact', '--ignored'],
            extra=dict(SEATA_TRANSPORT_TLS_MATERIAL=str(work / 'pki')), timeout=300)
        dbport = port(); tcport = port(); (work / 'password').write_bytes(password.encode())
        dsn = 'root:' + password + '@tcp(127.0.0.1:' + str(dbport) + ')/go_business'
        save(work / 'actor/dsn.json', dict(resource=dsn))
        config = dict(schema_version=1, listen='127.0.0.1:' + str(tcport), mysql=dict(host='127.0.0.1', port=dbport,
            database='tc_store', user='root', password_file='password', allow_loopback_plaintext=True, ca_pem_file=None),
            tls=dict(client_ca_der_files=['pki/root.der'], certificate_der_files=['pki/server.der'], private_key_der_file='pki/server.key.der'),
            credentials=[dict(application_id='go-sdk', group='go_interop', client_id='go-tm-instance', role='tm',
                auth_mode='peer_certificate', peer_certificate_sha256=sha(work / 'pki/client.der'), resources=[]),
                dict(application_id='go-sdk', group='go_interop', client_id='go-rm-instance', role='rm',
                    auth_mode='peer_certificate', peer_certificate_sha256=sha(work / 'pki/client.der'),
                    resources=[dict(branch_type='at', resource_id=dsn)])],
            budgets=dict(maximum_connections=16, maximum_requests=128, maximum_pending=8, maximum_frame_bytes=65536,
                io_timeout_ms=5000, shutdown_timeout_ms=5000, database_connections=8),
            retry=dict(base_ms=20, maximum_ms=1000, maximum_attempts=20, concurrent=2, batch_size=8, interval_ms=20))
        save(work / 'config.json', config); save(out / 'tc-config.json', config)
        command('mysql-create', ['docker', 'create', '--pull=never', '--name', db, '--label', 'seata.go-rust-rm-registration=' + token,
            '--mount', f'type=bind,source={work / "data"},target=/var/lib/mysql', '-p', f'127.0.0.1:{dbport}:3306',
            '-e', 'MYSQL_ROOT_PASSWORD=' + password, '-e', 'MYSQL_ROOT_HOST=%', '-e', 'MYSQL_DATABASE=tc_store', MYSQL]); created = True
        command('mysql-start', ['docker', 'start', db])
        command('mysql-ready', ['docker', 'exec', db, 'mysqladmin', '-h127.0.0.1', '-uroot', '-p' + password, '--wait=60', 'ping'], timeout=150)
        command('tc-build', ['cargo', '+' + tool, 'build', '--offline', '--locked', '--manifest-path', ROOT / 'Cargo.toml',
            '-p', 'seata-server', '--features', 'tls', '--bin', 'seata-server', '--message-format=json'], timeout=300)
        command('rustc', ['rustc', '+' + tool, '-Vv'])
        executable = work / 'seata-server.exe'; shutil.copyfile(target / 'debug/seata-server.exe', executable)
        save(out / 'tc-artifact.json', dict(path=str(executable), sha256=sha(executable), source_commit=command('git-head', ['git', '-C', ROOT, 'rev-parse', 'HEAD']).stdout.decode().strip()))
        command('tc-migrate', [executable, 'migrate-fresh', work / 'config.json']); migrated = True
        sql('business-setup', 'CREATE DATABASE go_business; CREATE TABLE go_business.probe(id INT PRIMARY KEY, value INT NOT NULL) ENGINE=InnoDB; INSERT INTO go_business.probe VALUES(1,100); SET GLOBAL log_output=\"TABLE\"; SET GLOBAL general_log=ON')
        tc, tc_stdout, tc_stderr = start('tc', [executable, 'run', work / 'config.json', '--stdin-shutdown'], work, True)
        deadline = time.monotonic() + 15
        while True:
            assert tc.poll() is None
            lines = (out / 'tc.stdout').read_bytes().splitlines()
            if lines and json.loads(lines[0]).get('event') == 'ready': break
            assert time.monotonic() < deadline; time.sleep(.03)
        bridge, bridge_stdout, bridge_stderr = start('bridge', [JAVA, '-XX:ActiveProcessorCount=2', '-Xmx256m',
            '-Duser.home=' + str(work / 'java-home'), '-Djava.io.tmpdir=' + str(work / 'tmp'), '-cp', work / 'classes',
            'JavaTcTlsBridgeHost', '127.0.0.1', tcport, work / 'pki', work / 'bridge'], work, True)
        deadline = time.monotonic() + 10
        while not (work / 'bridge/bridge-address.txt').exists():
            assert bridge.poll() is None and time.monotonic() < deadline; time.sleep(.03)
        address = (work / 'bridge/bridge-address.txt').read_text()
        actor, actor_stdout, actor_stderr = start('go-actor', [work / 'actor.exe', address, work / 'actor', dsn], work / 'actor')
        deadline = time.monotonic() + 15
        while True:
            assert actor.poll() is None, 'original Go actor exited before registration acceptance'
            observed = []
            for path in (work / 'bridge/wire').glob('*-server-*.bin'):
                raw = path.read_bytes()
                if len(raw) >= 19:
                    head = struct.unpack('>h', raw[7:9])[0]
                    if raw[head:head + 3] == b'\x00\x66\x01': observed.append(path.name)
            if observed:
                save(out / 'registration-barrier.json', dict(actual_response_files=observed))
                (work / 'actor/registration-verified').write_bytes(b'original response independently observed\n')
                break
            assert time.monotonic() < deadline; time.sleep(.03)
        deadline = time.monotonic() + 15
        while True:
            assert actor.poll() is None, 'original RM actor exited before wire response observation'
            observed_rm = []
            for path in (work / 'bridge/wire').glob('*-server-*.bin'):
                raw = path.read_bytes()
                if len(raw) >= 19 and raw[16:18] == b'\x00\x68': observed_rm.append(path)
            if observed_rm:
                assert len(observed_rm) == 1 and observed_rm[0].read_bytes()[18] == 0
                (work / 'actor/rm-identified').write_bytes(b'false')
                (work / 'actor/rm-observation-ready').write_bytes(b'independently observed original false response\n')
                save(out / 'rm-registration-observation.json', dict(response_files=[path.name for path in observed_rm], identified=False))
                break
            assert time.monotonic() < deadline; time.sleep(.03)
        assert actor.wait(timeout=15) != 0, 'original RM rejection was incorrectly accepted by own actor'
        stop('go-actor', actor, actor_stdout, actor_stderr)
        sql('physical', 'SELECT COUNT(*) FROM tc_store.seata_rs_tc_global_v1; SELECT COUNT(*) FROM tc_store.seata_rs_tc_branch_v1; SELECT COUNT(*) FROM tc_store.seata_rs_tc_row_lock_v1; SELECT COUNT(*) FROM tc_store.seata_rs_tc_lock_claim_v1; SELECT COUNT(*) FROM tc_store.seata_rs_tc_receipt_v1; SELECT value FROM go_business.probe WHERE id=1')
        sql('mysql-query-audit', "SELECT argument FROM mysql.general_log WHERE command_type='Query' ORDER BY event_time")
        sql('mysql-disable-query-log', 'SET GLOBAL general_log=OFF')
        save(out / 'go-source-after.json', cohort())
        assert all(sha(ROOT / row['path']) == row['sha256'] for row in source_rows)
        save(out / 'result.json', dict(status='ORIGINAL_GO_RM_REGISTRATION_BASELINE_EXECUTED', whole_plan_complete=False, go_full_sdk_complete=False))
    except BaseException as error:
        save(out / 'failure.json', dict(type=type(error).__name__, message=str(error)))
        if migrated:
            try: sql('diagnostic-global-count', 'SELECT COUNT(*) FROM tc_store.seata_rs_tc_global_v1')
            except BaseException: pass
        raise
    finally:
        if actor is not None: stop('go-actor', actor, actor_stdout, actor_stderr)
        if bridge is not None: stop('bridge', bridge, bridge_stdout, bridge_stderr, True)
        if tc is not None: stop('tc', tc, tc_stdout, tc_stderr, True)
        for name in ['actor', 'bridge']:
            if (work / name).exists(): shutil.copytree(work / name, out / name)
        if created:
            value = json.loads(command('mysql-inspect', ['docker', 'inspect', db]).stdout)[0]
            assert value['Image'] == MYSQL and value['Config']['Labels']['seata.go-rust-rm-registration'] == token
            command('mysql-stop', ['docker', 'stop', '--time', '5', db], expected=None)
            command('mysql-remove', ['docker', 'rm', db])
            missing = command('mysql-absence', ['docker', 'inspect', db], expected=None)
            save(out / 'cleanup.json', dict(owner=token, removed=missing.returncode != 0 and b'no such object' in missing.stderr.lower()))
        if (out / 'result.json').exists(): verify(out)
        save(out / 'catalog.json', [dict(path=path.relative_to(out).as_posix(), sha256=sha(path)) for path in sorted(out.rglob('*')) if path.is_file() and path.name != 'catalog.json'])
    print('GO_RUST_RM_REGISTRATION_PASS ' + str(out), flush=True)


if __name__ == '__main__':
    main()
