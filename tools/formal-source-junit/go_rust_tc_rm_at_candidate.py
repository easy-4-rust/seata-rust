"""Own the isolated Getty heartbeat candidate AT cohort; original SDK results remain separate."""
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
from tc250_runtime import MYSQL, schema_bytes
from go_rm_at_wire_verify import verify

GO = Path('C:/Program Files/Go/bin/go.exe')
ARCHIVE = Path('D:/codex-builds/seata-go-exact-20261112.tar.gz')
ARCHIVE_SHA = 'a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else '1.99'
    assert version in ['1.99', '1.85'] and len(sys.argv) == 3
    proof = (ROOT / sys.argv[2]).resolve(); assert proof.is_relative_to(ROOT)
    proof_result = json.loads((proof / 'result.json').read_bytes())
    assert proof_result['status'] == 'GETTY_HEARTBEAT_FUTURE_CANDIDATE_TDD_VERIFIED'
    candidate = ROOT / 'compatibility/seata-go/82570d905919c1c66bb025a3a5979f25390de498'
    patch = candidate / '0007-getty-heartbeat-future-ownership.patch'
    manifest_path = candidate / 'heartbeat_future_manifest.json'
    manifest = json.loads(manifest_path.read_bytes()); assert manifest['patch_sha256'] == sha(patch)
    assert len(manifest['files']) == 1 and manifest['requires'] == {}
    patched_file = manifest['files'][0]
    assert json.loads((proof / 'patch-manifest.json').read_bytes()) == manifest
    tool = 'stable' if version == '1.99' else '1.85.0'
    target = ROOT.parent / ('.seata-target-nodebug' if version == '1.99' else '.seata-target-nodebug-185')
    token = time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:8]
    out = ROOT / 'docs/phase-5/evidence' / ('go-rust-rm-at-candidate-' + token)
    work = Path('D:/codex-builds') / ('go-rust-rm-at-candidate-' + token)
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
    db = 'go-rust-rm-at-candidate-' + token.replace('_', '-'); password = 'tc-store-owned-fixture-only'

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

    def observe(label):
        sql(label + '-globals', 'SELECT g.transaction_id,g.status,r.revision,HEX(g.xid),HEX(payload),HEX(checksum) '
            'FROM tc_store.seata_rs_tc_global_v1 g JOIN tc_store.seata_rs_tc_revision_v1 r ON r.xid=g.xid ORDER BY g.transaction_id')
        sql(label + '-branches', 'SELECT branch_id,HEX(xid),HEX(payload),HEX(checksum) FROM tc_store.seata_rs_tc_branch_v1 ORDER BY branch_id')
        sql(label + '-locks', 'SELECT HEX(row_key),HEX(resource_id),HEX(table_name),HEX(primary_key),HEX(owner_xid) FROM tc_store.seata_rs_tc_row_lock_v1 ORDER BY row_key')
        sql(label + '-claims', 'SELECT HEX(row_key),branch_id,HEX(owner_xid) FROM tc_store.seata_rs_tc_lock_claim_v1 ORDER BY row_key,branch_id')
        sql(label + '-receipts', 'SELECT HEX(operation_id),HEX(xid),HEX(digest),revision FROM tc_store.seata_rs_tc_receipt_v1 ORDER BY operation_id')
        sql(label + '-business', 'SELECT id,amount FROM business.orders ORDER BY id; SELECT branch_id,HEX(xid),HEX(context),HEX(rollback_info),log_status FROM business.undo_log ORDER BY branch_id')

    def await_json(name):
        deadline = time.monotonic() + 55
        path = work / 'actor' / name
        while True:
            assert actor.poll() is None, 'Go actor exited before ' + name
            if path.exists():
                try:
                    return json.loads(path.read_bytes())
                except json.JSONDecodeError:
                    pass
            assert time.monotonic() < deadline, 'Go observation deadline: ' + name
            time.sleep(.03)

    def cohort():
        rows = []
        with tarfile.open(ARCHIVE, 'r:gz') as archive:
            for member in archive:
                if not member.isfile(): continue
                relative = '/'.join(member.name.split('/')[1:]); path = work / 'source' / relative
                assert path.resolve().is_relative_to((work / 'source').resolve())
                raw = archive.extractfile(member).read()
                if relative == patched_file['path']:
                    assert __import__('hashlib').sha256(raw).hexdigest() == patched_file['parent_sha256']
                    assert sha(path) == patched_file['patched_sha256']
                else: assert path.read_bytes() == raw
                rows.append(dict(path=relative, sha256=sha(path)))
        assert len(rows) == 845
        originals = {row['path'] for row in rows}
        actual = {path.relative_to(work / 'source').as_posix() for path in (work / 'source').rglob('*') if path.is_file()}
        assert actual == originals | {'tools/rust-tc-rm-at-actor/main.go'}
        assert (work / 'source/tools/rust-tc-rm-at-actor/main.go').read_bytes() == (ROOT / 'tools/formal-source-junit/GoTcRmAtActor.go').read_bytes()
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

    print('GO_RUST_RM_AT_CANDIDATE ' + str(out), flush=True)
    save(out / 'profile.json', dict(rust_version=version, go_pin='82570d905919c1c66bb025a3a5979f25390de498',
        original_go_unmodified=False, compatibility_patches=[manifest['patch']],
        heartbeat_candidate=True, tdd_evidence=proof.relative_to(ROOT).as_posix(), transport='explicit opaque mTLS bridge',
        registration_barrier='release only after independently observed original TM response',
        baseline_only=False, expected_rm_identified=True, original_rm_actual_mysql=True,
        rm_report_success_config=False, undo_serializer='json', at_pool_max_open=1, tm_end_retry_count=1))
    try:
        assert sha(ARCHIVE) == ARCHIVE_SHA
        shutil.copyfile(ARCHIVE, out / 'original-go.tar.gz')
        with tarfile.open(ARCHIVE, 'r:gz') as archive:
            for member in archive:
                if not member.isfile(): continue
                path = work / 'source' / '/'.join(member.name.split('/')[1:])
                assert path.resolve().is_relative_to((work / 'source').resolve())
                path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(archive.extractfile(member).read())
        command('heartbeat-patch-check', ['git', '-c', 'core.autocrlf=false', 'apply', '--check', patch], cwd=work / 'source')
        command('heartbeat-patch-apply', ['git', '-c', 'core.autocrlf=false', 'apply', patch], cwd=work / 'source')
        owned = work / 'source/tools/rust-tc-rm-at-actor/main.go'; owned.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / 'tools/formal-source-junit/GoTcRmAtActor.go', owned)
        save(out / 'go-source-before.json', cohort())
        inputs = [ROOT / 'Cargo.toml', ROOT / 'Cargo.lock', Path(__file__), ROOT / 'tools/formal-source-junit/GoTcRmAtActor.go',
            ROOT / 'tools/formal-source-junit/JavaTcTlsBridge.java', ROOT / 'tools/formal-source-junit/JavaTcTlsBridgeHost.java',
            ROOT / 'tools/formal-source-junit/java250_rust_tc_tm.py', ROOT / 'docs/phase-5/go-rm-at-interop-contract.md']
        inputs.extend(ROOT / ('tools/formal-source-junit/' + name) for name in [
            'go_rm_at_wire_verify.py', 'go_rm_at_verifier_controls.py',
            'java250_rm_wire_verify.py', 'java250_tm_wire_verify.py', 'tc250_runtime.py'])
        for name in ['server/seata_server', 'crates/seata_protocol', 'crates/seata_transport', 'third_party/sqlx_mysql']:
            inputs.extend(path for path in (ROOT / name).rglob('*') if path.is_file())
        inputs.extend([patch, manifest_path, proof / 'result.json', proof / 'patch-manifest.json',
            ROOT / 'docs/phase-5/go-heartbeat-future-contract.md',
            ROOT / 'tools/formal-source-junit/go_heartbeat_future_candidate.py',
            ROOT / 'tools/formal-source-junit/GoHeartbeatFutureExport_test.go',
            ROOT / 'tools/formal-source-junit/GoHeartbeatFutureRegression_test.go'])
        source_rows = [dict(path=path.relative_to(ROOT).as_posix(), sha256=sha(path)) for path in sorted(inputs)]
        save(out / 'source-inputs.json', source_rows)
        with zipfile.ZipFile(out / 'source-inputs.zip', 'w', zipfile.ZIP_DEFLATED) as snapshot:
            for row in source_rows: snapshot.write(ROOT / row['path'], row['path'])
        command('go-version', [GO, 'version'])
        command('go-build', [GO, 'build', '-o', work / 'actor.exe', './tools/rust-tc-rm-at-actor'], cwd=work / 'source', timeout=420)
        command('go-build-info', [GO, 'version', '-m', work / 'actor.exe'])
        save(out / 'go-artifact.json', dict(path=str(work / 'actor.exe'), sha256=sha(work / 'actor.exe'), compiler_sha256=sha(GO)))
        command('javac', [JAVAC, '-encoding', 'UTF-8', '-d', work / 'classes', ROOT / 'tools/formal-source-junit/JavaTcTlsBridge.java', ROOT / 'tools/formal-source-junit/JavaTcTlsBridgeHost.java'])
        command('pki', ['cargo', '+' + tool, 'test', '--offline', '--locked', '--manifest-path', ROOT / 'Cargo.toml', '-p',
            'seata-transport', '--features', 'tls', '--test', 'tls_transport', 'export_java_tls_material', '--', '--exact', '--ignored'],
            extra=dict(SEATA_TRANSPORT_TLS_MATERIAL=str(work / 'pki')), timeout=300)
        dbport = port(); tcport = port(); (work / 'password').write_bytes(password.encode())
        dsn = 'root:' + password + '@tcp(127.0.0.1:' + str(dbport) + ')/business'
        save(work / 'actor/dsn.json', dict(resource=dsn))
        config = dict(schema_version=1, listen='127.0.0.1:' + str(tcport), mysql=dict(host='127.0.0.1', port=dbport,
            database='tc_store', user='root', password_file='password', allow_loopback_plaintext=True, ca_pem_file=None),
            tls=dict(client_ca_der_files=['pki/root.der'], certificate_der_files=['pki/server.der'], private_key_der_file='pki/server.key.der'),
            credentials=[dict(application_id='go-sdk', group='go_interop', client_id='go-shared-instance', role='rm', allow_tm=True,
                auth_mode='peer_certificate', peer_certificate_sha256=sha(work / 'pki/client.der'),
                resources=[dict(branch_type='at', resource_id=dsn)])],
            budgets=dict(maximum_connections=16, maximum_requests=128, maximum_pending=8, maximum_frame_bytes=65536,
                io_timeout_ms=5000, shutdown_timeout_ms=5000, database_connections=8),
            retry=dict(base_ms=20, maximum_ms=1000, maximum_attempts=20, concurrent=2, batch_size=8, interval_ms=20))
        save(work / 'config.json', config); save(out / 'tc-config.json', config)
        command('mysql-create', ['docker', 'create', '--pull=never', '--name', db, '--label', 'seata.go-rust-rm-at-candidate=' + token,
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
        business_ddl = b'CREATE DATABASE business; USE business; CREATE TABLE orders(id BIGINT PRIMARY KEY,amount INT NOT NULL) ENGINE=InnoDB; INSERT INTO orders VALUES(1,100),(2,200);\n' + schema_bytes('script/client/at/db/mysql.sql')
        (out / 'business-schema.sql').write_bytes(business_ddl)
        sql('business-setup', business_ddl.decode())
        sql('mysql-enable-query-log', 'SET GLOBAL log_output="TABLE"; SET GLOBAL general_log=ON')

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
                assert len(observed_rm) == 1 and observed_rm[0].read_bytes()[18] == 1
                (work / 'actor/rm-identified').write_bytes(b'true')
                (work / 'actor/rm-observation-ready').write_bytes(b'independently observed original true response\n')
                save(out / 'rm-registration-observation.json', dict(response_files=[path.name for path in observed_rm], identified=True))
                break
            assert time.monotonic() < deadline; time.sleep(.03)
        for direction in ['commit', 'rollback']:
            phase = await_json(direction + '-phase-one.json')
            assert phase['resource'] == dsn
            observe(direction + '-phase-one')
            (work / 'actor' / (direction + '-decision-release')).write_bytes(b'independently observed phase one\n')
            await_json(direction + '-finished.json')
            observe(direction + '-final')
            (work / 'actor' / (direction + '-observation-release')).write_bytes(b'independently observed final state\n')
        assert actor.wait(timeout=15) == 0, 'original Go AT actor failed'
        stop('go-actor', actor, actor_stdout, actor_stderr)
        sql('mysql-query-audit', "SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log WHERE command_type IN ('Query','Prepare','Execute') ORDER BY event_time")
        sql('mysql-disable-query-log', 'SET GLOBAL general_log=OFF')
        save(out / 'go-source-after.json', cohort())
        assert all(sha(ROOT / row['path']) == row['sha256'] for row in source_rows)
        save(out / 'result.json', dict(status='GO_HEARTBEAT_CANDIDATE_MYSQL_AT_EXECUTED_AWAITING_AUDIT', whole_plan_complete=False, go_full_sdk_complete=False))
    except BaseException as error:
        save(out / 'failure.json', dict(type=type(error).__name__, message=str(error)))
        if migrated:
            try: observe('failure'); sql('diagnostic-query-log', "SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log WHERE command_type IN ('Query','Prepare','Execute') ORDER BY event_time")
            except BaseException: pass
        raise
    finally:
        if (out / 'go-source-before.json').exists():
            save(out / 'go-source-after.json', cohort())
        if actor is not None: stop('go-actor', actor, actor_stdout, actor_stderr)
        if bridge is not None: stop('bridge', bridge, bridge_stdout, bridge_stderr, True)
        if tc is not None: stop('tc', tc, tc_stdout, tc_stderr, True)
        for name in ['actor', 'bridge']:
            if (work / name).exists(): shutil.copytree(work / name, out / name)
        if created:
            value = json.loads(command('mysql-inspect', ['docker', 'inspect', db]).stdout)[0]
            assert value['Image'] == MYSQL and value['Config']['Labels']['seata.go-rust-rm-at-candidate'] == token
            command('mysql-stop', ['docker', 'stop', '--time', '5', db], expected=None)
            command('mysql-remove', ['docker', 'rm', db])
            missing = command('mysql-absence', ['docker', 'inspect', db], expected=None)
            save(out / 'cleanup.json', dict(owner=token, removed=missing.returncode != 0 and b'no such object' in missing.stderr.lower()))
        try:
            if (out / 'result.json').exists():
                try: verify(out)
                except BaseException as error:
                    save(out / 'verification-failure.json', dict(type=type(error).__name__, message=str(error)))
                    raise
        finally:
            save(out / 'catalog.json', [dict(path=path.relative_to(out).as_posix(), sha256=sha(path)) for path in sorted(out.rglob('*')) if path.is_file() and path.name != 'catalog.json'])
    print('GO_RUST_RM_AT_CANDIDATE_EXECUTED ' + str(out), flush=True)


if __name__ == '__main__':
    main()
