"""Kill only the original RM during a proven compensation lock wait, then recover on the live TC."""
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
from tc_certificate_auth_audit import source as verify_source

GO = Path('C:/Program Files/Go/bin/go.exe')
ARCHIVE = Path('D:/codex-builds/seata-go-exact-20261112.tar.gz')
ARCHIVE_SHA = 'a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else '1.99'
    assert version in ['1.99', '1.85'] and len(sys.argv) == 4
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
    eof_proof = (ROOT / sys.argv[3]).resolve(); assert eof_proof.is_relative_to(ROOT)
    assert json.loads((eof_proof / 'result.json').read_bytes())['status'] == 'GETTY_EOF_RECONNECT_CANDIDATE_TDD_VERIFIED'
    eof_manifest_path = candidate / 'eof_reconnect_manifest.json'
    eof_manifest = json.loads(eof_manifest_path.read_bytes())
    eof_patch = candidate / eof_manifest['patch']
    assert eof_manifest['patch_sha256'] == sha(eof_patch)
    assert eof_manifest['requires'] == {manifest['patch']: manifest['patch_sha256']}
    assert json.loads((eof_proof / 'candidate-manifest.json').read_bytes()) == eof_manifest
    patched_files = {item['path']: item for item in manifest['files'] + eof_manifest['files']}
    assert len(patched_files) == 2
    tool = 'stable' if version == '1.99' else '1.85.0'
    target = ROOT.parent / ('.seata-target-nodebug' if version == '1.99' else '.seata-target-nodebug-185')
    token = time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:8]
    out = ROOT / 'docs/phase-5/evidence' / ('go-at-rm-inflight-rollback-' + token)
    work = Path('D:/codex-builds') / ('go-at-rm-inflight-rollback-' + token)
    out.mkdir(); work.mkdir()
    for name in ['data', 'classes', 'tmp', 'java-home', 'actor', 'bridge', 'source', 'runtime', 'bin']:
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
    actor_label = 'go-actor'; actor_directory = work / 'actor'; process_rows = []
    actor_stdout = None; actor_stderr = None
    blocker = None; blocker_connection = None; blocker_stdout = None; blocker_stderr = None; blocker_errors = []
    commands = []; created = False; migrated = False; tc = None; bridge = None; actor = None
    tc_created = False; migration_created = False; tc_closed = False; migration_removed = False
    tc_name = 'go-at-rm-inflight-host-' + token.replace('_', '-'); migration_name = tc_name + '-migration'
    ubuntu = 'sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
    db = 'go-at-rm-inflight-rollback-' + token.replace('_', '-'); password = 'tc-store-owned-fixture-only'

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
        statements = [
            "SELECT 'globals',g.transaction_id,g.status,r.revision,HEX(g.xid),HEX(payload),HEX(checksum) FROM tc_store.seata_rs_tc_global_v1 g JOIN tc_store.seata_rs_tc_revision_v1 r ON r.xid=g.xid ORDER BY g.transaction_id",
            "SELECT 'branches',branch_id,HEX(xid),HEX(payload),HEX(checksum) FROM tc_store.seata_rs_tc_branch_v1 ORDER BY branch_id",
            "SELECT 'locks',HEX(row_key),HEX(resource_id),HEX(table_name),HEX(primary_key),HEX(owner_xid) FROM tc_store.seata_rs_tc_row_lock_v1 ORDER BY row_key",
            "SELECT 'claims',HEX(row_key),branch_id,HEX(owner_xid) FROM tc_store.seata_rs_tc_lock_claim_v1 ORDER BY row_key,branch_id",
            "SELECT 'receipts',HEX(operation_id),HEX(xid),HEX(digest),revision FROM tc_store.seata_rs_tc_receipt_v1 ORDER BY operation_id",
            "SELECT 'business',id,amount FROM business.orders ORDER BY id",
            "SELECT 'business',branch_id,HEX(xid),HEX(context),HEX(rollback_info),log_status FROM business.undo_log ORDER BY branch_id"]
        raw = sql(label + '-snapshot', 'SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ; START TRANSACTION WITH CONSISTENT SNAPSHOT; ' + '; '.join(statements) + '; COMMIT')
        groups = {key:[] for key in ['globals','branches','locks','claims','receipts','business']}
        for row in raw.splitlines():
            key, values = row.split(b'\t',1);groups[key.decode()].append(values)
        for key, lines in groups.items(): (out / (label + '-' + key + '.stdout')).write_bytes(b''.join(line+b'\n' for line in lines))

    def release_blocker(strict=True):
        nonlocal blocker
        if blocker is None: return
        error = None
        try:
            if blocker.poll() is None and blocker_connection is not None:
                owner = json.loads(command('blocker-release-owner', ['docker','inspect',db]).stdout)[0]
                assert owner['Image'] == MYSQL and owner['Config']['Labels']['seata.go-at-rm-inflight-rollback'] == token
                info = sql('blocker-release-check', 'SELECT HEX(INFO) FROM information_schema.PROCESSLIST WHERE ID=' + str(blocker_connection)).strip()
                assert bytes.fromhex(info.decode()).decode() == blocker_statement
                sql('blocker-release', 'KILL CONNECTION ' + str(blocker_connection))
            if blocker.poll() is None and blocker_connection is not None: blocker.wait(timeout=10)
        except BaseException as caught: error = caught
        finally:
            stop('mysql-blocker', blocker, blocker_stdout, blocker_stderr); blocker = None
        if error is not None:
            if strict: raise error
            blocker_errors.append(str(error))

    def await_json(name):
        deadline = time.monotonic() + 55
        path = actor_directory / name
        while True:
            assert actor.poll() is None, 'Go actor exited before ' + name
            if path.exists():
                try:
                    return json.loads(path.read_bytes())
                except (json.JSONDecodeError, PermissionError):
                    pass
            assert time.monotonic() < deadline, 'Go observation deadline: ' + name
            time.sleep(.03)

    def linux_state(label, name):
        state = json.loads(command(label, ['docker', 'inspect', name]).stdout)[0]
        assert state['Image'] == ubuntu and state['Config']['Labels']['seata.go-at-rm-inflight.owner'] == token
        return state

    def linux_ready(generation):
        command('tc-start-' + str(generation), ['docker', 'start', tc_name])
        deadline = time.monotonic() + 20
        while True:
            state = linux_state('tc-state-' + str(generation) + '-' + str(len(commands)), tc_name)
            assert state['State']['Running']
            logs = command('tc-ready-' + str(generation) + '-' + str(len(commands)), ['docker', 'logs', tc_name])
            events = [json.loads(line) for line in logs.stdout.splitlines() if line.startswith(b'{')]
            ready = [row for row in events if row['event'] == 'ready']
            if len(ready) == generation + 1:
                assert ready[-1]['pid'] == 1 and ready[-1]['address'] == config['listen']
                save(out / ('tc-generation-' + str(generation) + '.json'), dict(container=state, events=events, pid_in_container=1))
                return
            assert time.monotonic() < deadline; time.sleep(.05)

    def linux_close(require_clean=True):
        state = linux_state('tc-final-inspect', tc_name)
        if state['State']['Running']: command('tc-stop', ['docker', 'stop', '--time', '8', tc_name])
        final = linux_state('tc-final-state', tc_name)
        logs = command('tc-final-logs', ['docker', 'logs', tc_name])
        (out / 'tc.stdout').write_bytes(logs.stdout); (out / 'tc.stderr').write_bytes(logs.stderr)
        save(out / 'tc-exit.json', dict(container=tc_name, exit_code=final['State']['ExitCode']))
        if require_clean: assert final['State']['ExitCode'] == 0

    def cohort():
        rows = []
        with tarfile.open(ARCHIVE, 'r:gz') as archive:
            for member in archive:
                if not member.isfile(): continue
                relative = '/'.join(member.name.split('/')[1:]); path = work / 'source' / relative
                assert path.resolve().is_relative_to((work / 'source').resolve())
                raw = archive.extractfile(member).read()
                if relative in patched_files:
                    item = patched_files[relative]
                    assert __import__('hashlib').sha256(raw).hexdigest() == item['parent_sha256']
                    assert sha(path) == item['patched_sha256']
                else: assert path.read_bytes() == raw
                rows.append(dict(path=relative, sha256=sha(path)))
        assert len(rows) == 845
        originals = {row['path'] for row in rows}
        actual = {path.relative_to(work / 'source').as_posix() for path in (work / 'source').rglob('*') if path.is_file()}
        assert actual == originals | {'tools/rust-tc-rm-inflight-actor/main.go'}
        assert (work / 'source/tools/rust-tc-rm-inflight-actor/main.go').read_bytes() == (ROOT / 'tools/formal-source-junit/GoTcRmPendingUndoActor.go').read_bytes()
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

    print('GO_AT_RM_INFLIGHT_ROLLBACK ' + str(out), flush=True)
    save(out / 'profile.json', dict(rust_version=version, go_pin='82570d905919c1c66bb025a3a5979f25390de498',
        original_go_unmodified=False, compatibility_patches=[manifest['patch'], eof_manifest['patch']],
        eof_reconnect_candidate=True, eof_tdd_evidence=eof_proof.relative_to(ROOT).as_posix(),
        heartbeat_candidate=True, tdd_evidence=proof.relative_to(ROOT).as_posix(), transport='explicit opaque mTLS bridge',
        registration_barrier='release only after independently observed original TM response',
        baseline_only=False, expected_rm_identified=True, original_rm_actual_mysql=True,
        rm_report_success_config=False, undo_serializer='json', at_pool_max_open=1, tm_end_retry_count=1, tc_platform='x86_64-unknown-linux-gnu', fault='Windows SDK killed inside compensation UPDATE fixture trigger while awaiting owned MySQL named lock; TC stays running',
        same_tc_container_restarted=False, tc_continuously_running=True, original_rm_process_preserved=False, rm_process_restarted=True, sdk_platform='windows'))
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
        command('eof-patch-check', ['git', '-c', 'core.autocrlf=false', 'apply', '--check', eof_patch], cwd=work / 'source')
        command('eof-patch-apply', ['git', '-c', 'core.autocrlf=false', 'apply', eof_patch], cwd=work / 'source')
        owned = work / 'source/tools/rust-tc-rm-inflight-actor/main.go'; owned.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / 'tools/formal-source-junit/GoTcRmPendingUndoActor.go', owned)
        save(out / 'go-source-before.json', cohort())
        inputs = [ROOT / 'Cargo.toml', ROOT / 'Cargo.lock', Path(__file__), ROOT / 'tools/formal-source-junit/GoTcRmPendingUndoActor.go',
            ROOT / 'tools/formal-source-junit/JavaTcTlsFaultBridge.java', ROOT / 'tools/formal-source-junit/JavaTcTlsFaultBridgeHost.java',
            ROOT / 'tools/formal-source-junit/java250_rust_tc_tm.py', ROOT / 'docs/phase-5/go-at-rm-inflight-rollback-contract.md']
        inputs.extend(ROOT / ('tools/formal-source-junit/' + name) for name in [
            'java250_rm_wire_verify.py', 'java250_tm_wire_verify.py', 'tc250_runtime.py'])
        for name in ['server/seata_server', 'crates/seata_protocol', 'crates/seata_transport', 'third_party/sqlx_mysql']:
            inputs.extend(path for path in (ROOT / name).rglob('*') if path.is_file())
        inputs.extend([patch, manifest_path, proof / 'result.json', proof / 'patch-manifest.json',
            ROOT / 'docs/phase-5/go-heartbeat-future-contract.md',
            ROOT / 'tools/formal-source-junit/go_heartbeat_future_candidate.py',
            ROOT / 'tools/formal-source-junit/GoHeartbeatFutureExport_test.go',
            ROOT / 'tools/formal-source-junit/GoHeartbeatFutureRegression_test.go'])
        inputs.extend([eof_patch, eof_manifest_path, eof_proof / 'result.json', eof_proof / 'candidate-manifest.json',
            ROOT / 'docs/phase-5/go-eof-reconnect-contract.md', ROOT / 'tools/formal-source-junit/go_eof_reconnect_candidate.py',
            ROOT / 'tools/formal-source-junit/GoEofReconnectRegression_test.go', ROOT / 'tools/formal-source-junit/GoEofReconnectGuards_test.go'])
        source_rows = [dict(path=path.relative_to(ROOT).as_posix(), sha256=sha(path)) for path in sorted(inputs)]
        save(out / 'source-inputs.json', source_rows)
        with zipfile.ZipFile(out / 'source-inputs.zip', 'w', zipfile.ZIP_DEFLATED) as snapshot:
            for row in source_rows: snapshot.write(ROOT / row['path'], row['path'])
        command('go-version', [GO, 'version'])
        command('go-build', [GO, 'build', '-o', work / 'actor.exe', './tools/rust-tc-rm-inflight-actor'], cwd=work / 'source', timeout=420)
        command('go-build-info', [GO, 'version', '-m', work / 'actor.exe'])
        save(out / 'go-artifact.json', dict(path=str(work / 'actor.exe'), sha256=sha(work / 'actor.exe'), compiler_sha256=sha(GO)))
        command('javac', [JAVAC, '-encoding', 'UTF-8', '-d', work / 'classes', ROOT / 'tools/formal-source-junit/JavaTcTlsFaultBridge.java', ROOT / 'tools/formal-source-junit/JavaTcTlsFaultBridgeHost.java'])
        command('pki', ['cargo', '+' + tool, 'test', '--offline', '--locked', '--manifest-path', ROOT / 'Cargo.toml', '-p',
            'seata-transport', '--features', 'tls', '--test', 'tls_transport', 'export_java_tls_material', '--', '--exact', '--ignored'],
            extra=dict(SEATA_TRANSPORT_TLS_MATERIAL=str(work / 'pki')), timeout=300)
        gnu = ROOT / 'docs/phase-5/evidence/gnu-tc-shared-identity-20261211_104305_775ec636'
        assert verify_source(gnu) == 602
        gnu_artifact = json.loads((gnu / 'artifacts.json').read_bytes())[version]['host']
        original_elf = Path(gnu_artifact['path']); assert sha(original_elf) == gnu_artifact['sha256']
        elf = work / 'bin/seata-server'; shutil.copyfile(original_elf, elf)
        raw_elf = elf.read_bytes(); assert raw_elf[:6] == b'\x7fELF\x02\x01' and raw_elf[18:20] == b'\x3e\x00'
        assert gnu_artifact['compiler_marker'].startswith('rustc version ' + version + '.0 ')
        save(out / 'tc-artifact.json', dict(path=str(elf), sha256=sha(elf), compiler_marker=gnu_artifact['compiler_marker'],
            build_evidence=gnu.relative_to(ROOT).as_posix(), reused_source_count=602))
        command('rustc', ['rustc', '+' + tool, '-Vv'])
        shutil.copytree(work / 'pki', work / 'runtime/pki')
        dbport = port(); tcport = port(); (work / 'runtime/password').write_bytes(password.encode())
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
        command('mysql-create', ['docker', 'create', '--pull=never', '--name', db, '--label', 'seata.go-at-rm-inflight-rollback=' + token,
            '--mount', f'type=bind,source={work / "data"},target=/var/lib/mysql', '-p', f'127.0.0.1:{dbport}:3306', '-p', f'127.0.0.1:{tcport}:8091',
            '-e', 'MYSQL_ROOT_PASSWORD=' + password, '-e', 'MYSQL_ROOT_HOST=%', '-e', 'MYSQL_DATABASE=tc_store', MYSQL]); created = True
        command('mysql-start', ['docker', 'start', db])
        command('mysql-ready', ['docker', 'exec', db, 'mysqladmin', '-h127.0.0.1', '-uroot', '-p' + password, '--wait=60', 'ping'], timeout=150)
        db_state = json.loads(command('mysql-network', ['docker', 'inspect', db]).stdout)[0]
        assert db_state['Image'] == MYSQL and db_state['Config']['Labels']['seata.go-at-rm-inflight-rollback'] == token
        private_ip = db_state['NetworkSettings']['Networks']['bridge']['IPAddress']; assert private_ip
        config['listen'] = private_ip + ':8091'; config['mysql']['port'] = 3306
        save(work / 'runtime/config.json', config); save(out / 'tc-config.json', config)
        options = ['--network', 'container:' + db, '--read-only', '--pids-limit', '64', '--memory', '512m',
            '--label', 'seata.go-at-rm-inflight.owner=' + token,
            '--mount', f'type=bind,source={work / "bin"},target=/b,readonly',
            '--mount', f'type=bind,source={work / "runtime"},target=/runtime,readonly', '--entrypoint', '/b/seata-server']
        command('tc-migration-create', ['docker', 'create', '--pull=never', '--name', migration_name, *options, ubuntu, 'migrate-fresh', '/runtime/config.json']); migration_created = True
        command('tc-migration-start', ['docker', 'start', migration_name])
        assert command('tc-migration-wait', ['docker', 'wait', migration_name], timeout=90).stdout.strip() == b'0'
        linux_state('tc-migration-state', migration_name)
        command('tc-migration-logs', ['docker', 'logs', migration_name])
        command('tc-migration-remove', ['docker', 'rm', migration_name]); migration_removed = True; migrated = True
        command('tc-create', ['docker', 'create', '--pull=never', '--name', tc_name, *options, ubuntu, 'run', '/runtime/config.json']); tc_created = True
        business_ddl = b'CREATE DATABASE business; USE business; CREATE TABLE orders(id BIGINT PRIMARY KEY,amount INT NOT NULL) ENGINE=InnoDB; INSERT INTO orders VALUES(1,100),(2,200);\n' + schema_bytes('script/client/at/db/mysql.sql')
        (out / 'business-schema.sql').write_bytes(business_ddl)
        sql('business-setup', business_ddl.decode())
        sql('mysql-enable-query-log', 'SET GLOBAL log_output="TABLE"; SET GLOBAL general_log=ON')

        linux_ready(0)
        bridge, bridge_stdout, bridge_stderr = start('bridge', [JAVA, '-XX:ActiveProcessorCount=2', '-Xmx256m',
            '-Duser.home=' + str(work / 'java-home'), '-Djava.io.tmpdir=' + str(work / 'tmp'), '-cp', work / 'classes',
            'JavaTcTlsFaultBridgeHost', '127.0.0.1', tcport, work / 'pki', work / 'bridge'], work, True)
        deadline = time.monotonic() + 10
        while not (work / 'bridge/bridge-address.txt').exists():
            assert bridge.poll() is None and time.monotonic() < deadline; time.sleep(.03)
        address = (work / 'bridge/bridge-address.txt').read_text()
        def bind_actor(direction, mode):
            nonlocal actor, actor_stdout, actor_stderr, actor_directory, actor_label
            actor_label = 'go-' + mode + '-' + direction
            actor_directory = work / 'actor' / (direction + '-' + mode); actor_directory.mkdir()
            previous = {p.name for p in (work / 'bridge/wire').glob('*.bin')}
            observation = work / 'actor' / (direction + '-prepare') / (direction + '-phase-one.json')
            actor, actor_stdout, actor_stderr = start(actor_label, [work / 'actor.exe', address, actor_directory, dsn, mode, direction, observation], actor_directory)
            process_rows.append(dict(label=actor_label, direction=direction, mode=mode, pid=actor.pid, executable_sha256=sha(work / 'actor.exe'), runtime_directory=actor_directory.relative_to(work).as_posix()))
            save(out / 'sdk-processes.json', process_rows)
            for kind, marker in [(102, 'registration-verified'), (104, 'rm-observation-ready')]:
                deadline = time.monotonic() + 15
                while True:
                    assert actor.poll() is None, actor_label + ' exited before original registration'
                    observed = []
                    for path in (work / 'bridge/wire').glob('*-server-*.bin'):
                        if path.name in previous: continue
                        raw = path.read_bytes()
                        if len(raw) >= 19 and raw[16:19] == kind.to_bytes(2, 'big') + b'\x01': observed.append(path.name)
                    if observed:
                        assert len(observed) == 1
                        save(out / (actor_label + '-' + str(kind) + '.json'), dict(response_files=observed, sdk_pid=actor.pid))
                        if kind == 104: (actor_directory / 'rm-identified').write_bytes(b'true')
                        (actor_directory / marker).write_bytes(b'independently observed original registration response\n')
                        break
                    assert time.monotonic() < deadline; time.sleep(.03)
            await_json('sdk-profile.json')
        for generation, direction in enumerate(['rollback']):
            bind_actor(direction, 'prepare')
            phase = await_json(direction + '-phase-one.json'); assert phase['resource'] == dsn
            shutil.copyfile(actor_directory / (direction + '-phase-one.json'), work / 'actor' / (direction + '-phase-one.json'))
            if generation == 0: shutil.copyfile(actor_directory / 'sdk-profile.json', work / 'actor/sdk-profile.json')
            observe(direction + '-phase-one')
            owned_lock = 'seata-compensation-' + token
            trigger = "CREATE TRIGGER business.seata_owned_reverse_wait BEFORE UPDATE ON business.orders FOR EACH ROW SET NEW.amount=IF(OLD.id=2 AND OLD.amount=193 AND NEW.amount=200,IF(GET_LOCK('" + owned_lock + "',60)=1,IF(RELEASE_LOCK('" + owned_lock + "')=1,NEW.amount,NULL),NULL),NEW.amount)"
            (out / 'rollback-trigger.sql').write_bytes(trigger.encode())
            sql('rollback-install-trigger', trigger)
            blocker_statement = 'SELECT /* seata-owned-' + token + ' */ SLEEP(60)'
            lock_sql = "SELECT CONNECTION_ID(); SELECT GET_LOCK('" + owned_lock + "',60); SELECT 'LOCK_HELD'; " + blocker_statement + "; SELECT RELEASE_LOCK('" + owned_lock + "')"
            blocker, blocker_stdout, blocker_stderr = start('mysql-blocker', ['docker','exec','-e','MYSQL_PWD='+password,db,'mysql','-uroot','--batch','--raw','--skip-column-names','--unbuffered','-e',lock_sql], work)
            deadline = time.monotonic() + 10
            while True:
                held = (out / 'mysql-blocker.stdout').read_bytes().splitlines()
                if len(held)>=3 and held[2]==b'LOCK_HELD':
                    blocker_connection = int(held[0]);assert held[1]==b'1';break
                assert blocker.poll() is None and time.monotonic()<deadline;time.sleep(.03)
            save(out / 'blocker.json', dict(connection_id=blocker_connection,statement=blocker_statement,owned_lock=owned_lock,cli_pid=blocker.pid))
            (actor_directory / (direction + '-decision-release')).write_bytes(b'owned blocker holds only fixture named lock\n')
            deadline = time.monotonic() + 10
            wait_sql = "SELECT rt.PROCESSLIST_ID,bt.PROCESSLIST_ID,rt.THREAD_ID,HEX(rt.PROCESSLIST_INFO),HEX(l.OBJECT_NAME),l.LOCK_STATUS,l.LOCK_TYPE FROM performance_schema.metadata_locks l JOIN performance_schema.metadata_locks b ON b.OBJECT_TYPE=l.OBJECT_TYPE AND b.OBJECT_SCHEMA<=>l.OBJECT_SCHEMA AND b.OBJECT_NAME=l.OBJECT_NAME AND b.LOCK_STATUS='GRANTED' JOIN performance_schema.threads rt ON rt.THREAD_ID=l.OWNER_THREAD_ID JOIN performance_schema.threads bt ON bt.THREAD_ID=b.OWNER_THREAD_ID WHERE l.OBJECT_TYPE='USER LEVEL LOCK' AND l.LOCK_STATUS='PENDING' AND l.OBJECT_NAME='" + owned_lock + "' AND bt.PROCESSLIST_ID=" + str(blocker_connection)
            while True:
                waits = sql('rollback-wait-check-' + str(len(commands)), wait_sql).splitlines()
                if waits:
                    assert len(waits)==1
                    fields=waits[0].decode().split('\t');waiting_connection=int(fields[0]);waiting_thread=int(fields[2])
                    save(out / 'rollback-wait.json', dict(fields=fields,sdk_pid=actor.pid,blocker_connection=blocker_connection))
                    break
                assert actor.poll() is None and time.monotonic()<deadline;time.sleep(.03)
            sql('rollback-waiting-undo-locks', "SELECT THREAD_ID,ENGINE_TRANSACTION_ID,LOCK_TYPE,LOCK_MODE,LOCK_STATUS,HEX(LOCK_DATA) FROM performance_schema.data_locks WHERE OBJECT_SCHEMA='business' AND OBJECT_NAME='undo_log' AND THREAD_ID=" + str(waiting_thread))
            sql('rollback-waiting-order-locks', "SELECT THREAD_ID,ENGINE_TRANSACTION_ID,LOCK_TYPE,LOCK_MODE,LOCK_STATUS,HEX(LOCK_DATA) FROM performance_schema.data_locks WHERE OBJECT_SCHEMA='business' AND OBJECT_NAME='orders' AND THREAD_ID=" + str(waiting_thread))
            observe(direction + '-waiting')
            before=linux_state('tc-before-sdk-loss',tc_name);assert before['State']['Running']
            prepared_pid=actor.pid
            actor.kill();assert actor.wait(timeout=10)!=0
            stop(actor_label,actor,actor_stdout,actor_stderr);actor=None
            release_blocker()
            deadline=time.monotonic()+12
            while True:
                gone=sql('rollback-old-thread-check-'+str(len(commands)), 'SELECT COUNT(*) FROM information_schema.PROCESSLIST WHERE ID='+str(waiting_connection)).strip()
                if gone==b'0':break
                assert time.monotonic()<deadline;time.sleep(.03)
            observe(direction + '-crashed')
            after=linux_state('tc-after-sdk-loss',tc_name)
            assert after['State']['Running'] and before['Id']==after['Id'] and before['State']['Pid']==after['State']['Pid'] and before['State']['StartedAt']==after['State']['StartedAt']
            save(out / 'rollback-sdk-crash.json',dict(old_sdk_pid=prepared_pid,waiting_connection=waiting_connection,waiting_thread=waiting_thread,tc_before=before,tc_after=after,tc_restarted=False))
            bind_actor(direction, 'recover')
            deadline = time.monotonic() + 45
            while True:
                rows_ = sql(direction + '-recovery-check-' + str(len(commands)), "SELECT status FROM tc_store.seata_rs_tc_global_v1 WHERE xid='" + phase['xid'] + "'; SELECT COUNT(*) FROM business.undo_log WHERE xid='" + phase['xid'] + "'").splitlines()
                if rows_ == [b'9' if direction == 'commit' else b'11', b'0']: break
                assert actor.poll() is None and time.monotonic() < deadline; time.sleep(.1)
            observe(direction + '-recovered')
            sql(direction + '-schedule', 'SELECT HEX(xid),kind,state,attempts,next_attempt_ms,last_revision FROM tc_store.seata_rs_tc_retry_v1 ORDER BY xid')
            (actor_directory / (direction + '-recovery-release')).write_bytes(b'independently observed same-XID recovery\n')
            await_json(direction + '-finished.json')
            shutil.copyfile(actor_directory / (direction + '-finished.json'), work / 'actor' / (direction + '-finished.json'))
            observe(direction + '-final')
            (actor_directory / (direction + '-observation-release')).write_bytes(b'observed final state\n')
            assert actor.wait(timeout=15) == 0, 'restarted original Go RM failed'
            stop(actor_label, actor, actor_stdout, actor_stderr); actor = None
        sql('mysql-query-audit', "SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log WHERE command_type IN ('Query','Prepare','Execute','Quit') ORDER BY event_time")
        sql('mysql-disable-query-log', 'SET GLOBAL general_log=OFF')
        save(out / 'go-source-after.json', cohort())
        assert all(sha(ROOT / row['path']) == row['sha256'] for row in source_rows)
        linux_close(); tc_closed = True
        save(out / 'result.json', dict(status='GO_AT_RM_INFLIGHT_ROLLBACK_EXECUTED_AWAITING_AUDIT', whole_plan_complete=False, go_full_sdk_complete=False))
    except BaseException as error:
        save(out / 'failure.json', dict(type=type(error).__name__, message=str(error)))
        if migrated:
            try: observe('failure'); sql('diagnostic-query-log', "SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log WHERE command_type IN ('Query','Prepare','Execute','Quit') ORDER BY event_time")
            except BaseException: pass
        raise
    finally:
        source_error = None
        if (out / 'go-source-before.json').exists():
            try: save(out / 'go-source-after.json', cohort())
            except BaseException as error: source_error = error
        if actor is not None: stop(actor_label, actor, actor_stdout, actor_stderr)
        if blocker is not None: release_blocker(False)
        if bridge is not None: stop('bridge', bridge, bridge_stdout, bridge_stderr, True)
        if tc is not None: stop('tc', tc, tc_stdout, tc_stderr, True)
        for name in ['actor', 'bridge']:
            if (work / name).exists(): shutil.copytree(work / name, out / name)
        if tc_created:
            if not tc_closed: linux_close(False); tc_closed = True
            state = linux_state('tc-remove-inspect', tc_name)
            command('tc-remove', ['docker', 'rm', tc_name])
            missing_tc = command('tc-absence', ['docker', 'inspect', tc_name], expected=None)
            assert missing_tc.returncode != 0 and b'no such object' in missing_tc.stderr.lower()
        if migration_created and not migration_removed:
            state = linux_state('tc-migration-cleanup-inspect', migration_name)
            if state['State']['Running']: command('tc-migration-stop', ['docker', 'stop', '--time', '5', migration_name], expected=None)
            command('tc-migration-cleanup-remove', ['docker', 'rm', migration_name]); migration_removed = True
        if created:
            value = json.loads(command('mysql-inspect', ['docker', 'inspect', db]).stdout)[0]
            assert value['Image'] == MYSQL and value['Config']['Labels']['seata.go-at-rm-inflight-rollback'] == token
            command('mysql-stop', ['docker', 'stop', '--time', '5', db], expected=None)
            command('mysql-remove', ['docker', 'rm', db])
            missing = command('mysql-absence', ['docker', 'inspect', db], expected=None)
            save(out / 'cleanup.json', dict(owner=token, removed=missing.returncode != 0 and b'no such object' in missing.stderr.lower(), tc_removed=tc_created, migration_removed=migration_removed))
        save(out / 'catalog.json', [dict(path=path.relative_to(out).as_posix(), sha256=sha(path)) for path in sorted(out.rglob('*')) if path.is_file() and path.name != 'catalog.json'])
        if blocker_errors: raise RuntimeError('blocker cleanup: ' + repr(blocker_errors))
        if source_error is not None: raise source_error
    print('GO_AT_RM_INFLIGHT_ROLLBACK_EXECUTED ' + str(out), flush=True)


if __name__ == '__main__':
    main()
