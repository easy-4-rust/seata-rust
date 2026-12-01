"""Own original Java RM + actual business MySQL against the native Rust TC host."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import time
import uuid
import zipfile
from java250_rust_tc_tm import ROOT, JAVA, JAVAC, LIB, ARCHIVE, sha, save, port
from tc250_client_oracle import verify as client_dependencies
from tc250_runtime import MYSQL, DRIVER, DRIVER_SHA, schema_bytes
from java250_rm_wire_verify import verify

CAFFEINE = Path('D:/codex-builds/java250-rm-dependencies-20261201/caffeine-2.9.3.jar')
CAFFEINE_SHA = '1e0a7bbef1dd791653143f3f05d0e489934bf5481e58a87c9e619cd46b68729b'


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else '1.99'
    assert version in ['1.99', '1.85']
    tool = 'stable' if version == '1.99' else '1.85.0'
    target = ROOT.parent / ('.seata-target-nodebug' if version == '1.99' else '.seata-target-nodebug-185')
    token = time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:8]
    out = ROOT / 'docs/phase-5/evidence' / ('java250-rust-rm-' + token)
    work = Path('D:/codex-builds') / ('java250-rust-rm-' + token)
    out.mkdir(); work.mkdir()
    for name in ['data', 'classes', 'tmp', 'java-home', 'actor', 'original-sources']:
        (work / name).mkdir()
    env = os.environ | dict(DOCKER_CONFIG='D:/Temp/seata-docker-config', TEMP='D:/Temp', TMP='D:/Temp',
        CARGO_HOME=str(ROOT.parent / '.seata-cargo-cache'), CARGO_TARGET_DIR=str(target),
        CARGO_PROFILE_DEV_DEBUG='0', CARGO_PROFILE_TEST_DEBUG='0', CARGO_INCREMENTAL='0', CARGO_BUILD_JOBS='2')
    for key in ['JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS', 'SEATA_CONFIG_NAME', 'SEATA_ENV']:
        env.pop(key, None)
    commands = []; created = False; migrated = False; tc = None; actor = None
    db = 'java250-rust-rm-' + token.replace('_', '-')
    password = 'tc-store-owned-fixture-only'

    def command(label, argv, expected=0, extra=None, timeout=120):
        result = subprocess.run(list(map(str, argv)), cwd=work, env=env | (extra or {}), capture_output=True,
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
            assert actor.poll() is None, 'Java actor exited before ' + name
            if path.exists():
                try:
                    return json.loads(path.read_bytes())
                except json.JSONDecodeError:
                    pass
            assert time.monotonic() < deadline, 'Java observation deadline: ' + name
            time.sleep(.03)

    print('JAVA250_RUST_RM ' + str(out), flush=True)
    save(out / 'profile.json', dict(rust_version=version, java_version='2.5.0', transport='explicit opaque mTLS bridge',
         java_tm_merge=True, java_rm_merge=True, original_rm_actual_mysql=True, jdk=str(JAVA), jdk_sha256=sha(JAVA)))
    try:
        jars, dependency_report = client_dependencies()
        save(out / 'original-client-dependencies.json', dependency_report)
        assert sha(DRIVER) == DRIVER_SHA
        assert sha(CAFFEINE) == CAFFEINE_SHA
        shutil.copyfile(CAFFEINE.with_name('caffeine.json'), out / 'caffeine.json')
        assert sha(ARCHIVE) == '65a6495a6f17aae8f7219dcc96ffd3303d9df33aec2fe55cc33d3e9656a15aa1'
        cp = ';'.join(map(str, [work / 'classes', *jars, DRIVER, CAFFEINE, LIB / '*']))
        original_rows = []; sources = []
        with tarfile.open(ARCHIVE, 'r:gz') as archive, zipfile.ZipFile(out / 'original-module-sources.zip', 'w', zipfile.ZIP_DEFLATED) as snapshot:
            for member in archive.getmembers():
                if not member.isfile():
                    continue
                name = member.name.removeprefix('apache-seata-2.5.0-incubating-src/')
                if name == 'tm/src/main/java/org/apache/seata/tm/DefaultTransactionManager.java':
                    relative = 'DefaultTransactionManager.java'; destination = work / 'original-sources' / relative
                elif name.startswith('sqlparser/seata-sqlparser-druid/src/main/java/'):
                    relative = name.split('/src/main/java/', 1)[1]; destination = work / 'original-sources' / relative
                elif name.startswith('sqlparser/seata-sqlparser-druid/src/main/resources/'):
                    relative = name.split('/src/main/resources/', 1)[1]; destination = work / 'classes' / relative
                else:
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True); raw = archive.extractfile(member).read()
                destination.write_bytes(raw); snapshot.writestr(name, raw)
                original_rows.append(dict(original=name, path=str(destination), sha256=sha(destination)))
                if destination.suffix == '.java':
                    sources.append(destination)
        save(out / 'original-module-sources.json', original_rows)
        inputs = [ROOT / 'Cargo.toml', ROOT / 'Cargo.lock', Path(__file__), ROOT / 'tools/formal-source-junit/Java250TcRmActor.java',
            ROOT / 'tools/formal-source-junit/JavaTcTlsBridge.java', ROOT / 'tools/formal-source-junit/java250_rust_tc_tm.py',
            ROOT / 'tools/formal-source-junit/tc250_client_oracle.py', ROOT / 'tools/formal-source-junit/tc250_client_release.py',
            ROOT / 'tools/formal-source-junit/java250_rm_wire_verify.py', ROOT / 'tools/formal-source-junit/java250_tm_wire_verify.py',
            ROOT / 'docs/phase-5/java250-rm-interop-contract.md']
        for name in ['server/seata_server', 'crates/seata_protocol', 'crates/seata_transport', 'third_party/sqlx_mysql']:
            inputs.extend(path for path in (ROOT / name).rglob('*') if path.is_file())
        source_rows = [dict(path=p.relative_to(ROOT).as_posix(), sha256=sha(p)) for p in sorted(inputs)]
        save(out / 'source-inputs.json', source_rows)
        with zipfile.ZipFile(out / 'source-inputs.zip', 'w', zipfile.ZIP_DEFLATED) as snapshot:
            for row in source_rows:
                snapshot.write(ROOT / row['path'], row['path'])
        save(out / 'java-dependencies.json', [dict(path=str(p), sha256=sha(p)) for p in [*sorted(LIB.glob('*.jar')), *jars, DRIVER, CAFFEINE]])
        command('javac', [JAVAC, '-encoding', 'UTF-8', '-cp', cp, '-d', work / 'classes', *sources,
            ROOT / 'tools/formal-source-junit/JavaTcTlsBridge.java', ROOT / 'tools/formal-source-junit/Java250TcRmActor.java'])
        command('java-version', [JAVA, '-version'])
        command('pki', ['cargo', '+' + tool, 'test', '--offline', '--locked', '--manifest-path', ROOT / 'Cargo.toml', '-p',
            'seata-transport', '--features', 'tls', '--test', 'tls_transport', 'export_java_tls_material', '--', '--exact', '--ignored'],
            extra=dict(SEATA_TRANSPORT_TLS_MATERIAL=str(work / 'pki')), timeout=300)
        dbport = port(); tcport = port(); resource = 'jdbc:mysql://127.0.0.1:' + str(dbport) + '/business'
        (work / 'password').write_bytes(password.encode())
        config = dict(schema_version=1, listen='127.0.0.1:' + str(tcport), mysql=dict(host='127.0.0.1', port=dbport,
            database='tc_store', user='root', password_file='password', allow_loopback_plaintext=True, ca_pem_file=None),
            tls=dict(client_ca_der_files=['pki/root.der'], certificate_der_files=['pki/server.der'], private_key_der_file='pki/server.key.der'),
            credentials=[dict(application_id='java-sdk', group='interop', client_id='java-' + role + '-instance', role=role,
                auth_mode='peer_certificate', peer_certificate_sha256=sha(work / 'pki/client.der'),
                resources=[] if role == 'tm' else [dict(branch_type='at', resource_id=resource)]) for role in ['tm', 'rm']],
            budgets=dict(maximum_connections=16, maximum_requests=128, maximum_pending=8, maximum_frame_bytes=65536,
                io_timeout_ms=5000, shutdown_timeout_ms=5000, database_connections=8),
            retry=dict(base_ms=20, maximum_ms=1000, maximum_attempts=20, concurrent=2, batch_size=8, interval_ms=20))
        save(work / 'config.json', config); save(out / 'tc-config.json', config)
        command('mysql-create', ['docker', 'create', '--pull=never', '--name', db, '--label', 'seata.java-rust-rm=' + token,
            '--mount', f'type=bind,source={work / "data"},target=/var/lib/mysql', '-p', f'127.0.0.1:{dbport}:3306',
            '-e', 'MYSQL_ROOT_PASSWORD=' + password, '-e', 'MYSQL_ROOT_HOST=%', '-e', 'MYSQL_DATABASE=tc_store', MYSQL]); created = True
        command('mysql-start', ['docker', 'start', db])
        command('mysql-ready', ['docker', 'exec', db, 'mysqladmin', '-h127.0.0.1', '-uroot', '-p' + password, '--wait=60', 'ping'], timeout=150)
        business_ddl = b'CREATE DATABASE business; USE business; CREATE TABLE orders(id BIGINT PRIMARY KEY,amount INT NOT NULL) ENGINE=InnoDB; INSERT INTO orders VALUES(1,100),(2,200);\n' + schema_bytes('script/client/at/db/mysql.sql')
        (out / 'business-schema.sql').write_bytes(business_ddl)
        sql('business-migrate', business_ddl.decode())
        command('tc-build', ['cargo', '+' + tool, 'build', '--offline', '--locked', '--manifest-path', ROOT / 'Cargo.toml',
            '-p', 'seata-server', '--features', 'tls', '--bin', 'seata-server', '--message-format=json'], timeout=300)
        command('rustc', ['rustc', '+' + tool, '-Vv'])
        owned = work / 'seata-server.exe'; shutil.copyfile(target / 'debug/seata-server.exe', owned)
        save(out / 'tc-artifact.json', dict(path=str(owned), sha256=sha(owned), source_commit=command('git-head', ['git', '-C', ROOT, 'rev-parse', 'HEAD']).stdout.decode().strip()))
        command('tc-migrate', [owned, 'migrate-fresh', work / 'config.json'])
        migrated = True
        tc_stdout = (out / 'tc.stdout').open('wb'); tc_stderr = (out / 'tc.stderr').open('wb')
        tc = subprocess.Popen([str(owned), 'run', str(work / 'config.json'), '--stdin-shutdown'], cwd=work, env=env,
            stdin=subprocess.PIPE, stdout=tc_stdout, stderr=tc_stderr, creationflags=subprocess.CREATE_NO_WINDOW)
        deadline = time.monotonic() + 15
        while True:
            assert tc.poll() is None
            lines = (out / 'tc.stdout').read_bytes().splitlines()
            if lines and json.loads(lines[0]).get('event') == 'ready':
                assert json.loads(lines[0])['pid'] == tc.pid
                break
            assert time.monotonic() < deadline; time.sleep(.05)
        actor_stdout = (out / 'java-actor.stdout').open('wb'); actor_stderr = (out / 'java-actor.stderr').open('wb')
        arguments = list(map(str, [JAVA, '-XX:ActiveProcessorCount=2', '-Xmx512m', '-Duser.timezone=UTC',
            '-Duser.home=' + str(work / 'java-home'), '-Djava.io.tmpdir=' + str(work / 'tmp'), '-cp', cp,
            'Java250TcRmActor', '127.0.0.1', tcport, work / 'pki', work / 'actor', resource, password]))
        save(out / 'java-actor-command.json', dict(argv=arguments))
        actor = subprocess.Popen(arguments, cwd=work, env=env, stdout=actor_stdout, stderr=actor_stderr, creationflags=subprocess.CREATE_NO_WINDOW)
        for direction in ['commit', 'rollback']:
            phase = await_json(direction + '-phase-one.json'); assert phase['resource'] == resource
            observe(direction + '-phase-one')
            (work / 'actor' / (direction + '-decision-release')).write_bytes(b'observed\n')
            await_json(direction + '-finished.json'); observe(direction + '-final')
            (work / 'actor' / (direction + '-observation-release')).write_bytes(b'observed\n')
        assert actor.wait(timeout=15) == 0
        actor_stdout.close(); actor_stderr.close()
        shutil.copytree(work / 'actor', out / 'actor')
        verify(out)
        assert all(sha(ROOT / row['path']) == row['sha256'] for row in source_rows)
        save(out / 'result.json', dict(status='JAVA250_ORIGINAL_RM_MYSQL_EXECUTED', whole_plan_complete=False,
             java_full_sdk_complete=False, go_sdk_complete=False))
    except BaseException as error:
        save(out / 'failure.json', dict(type=type(error).__name__, message=str(error)))
        if migrated:
            try: observe('failure')
            except BaseException as diagnostic: save(out / 'diagnostic-failure.json', dict(type=type(diagnostic).__name__, message=str(diagnostic)))
        raise
    finally:
        if actor is not None:
            if actor.poll() is None:
                actor.kill(); actor.wait(timeout=10)
            actor_stdout.close(); actor_stderr.close()
            save(out / 'actor-exit.json', dict(pid=actor.pid, exit_code=actor.returncode))
        if (work / 'actor').exists() and not (out / 'actor').exists():
            shutil.copytree(work / 'actor', out / 'actor')
        if tc is not None:
            if tc.poll() is None:
                try: tc.communicate(input=b'shutdown\n', timeout=10)
                except subprocess.TimeoutExpired: tc.kill(); tc.wait(timeout=10)
            tc_stdout.close(); tc_stderr.close()
            save(out / 'tc-exit.json', dict(pid=tc.pid, exit_code=tc.returncode))
        if created:
            value = json.loads(command('mysql-inspect', ['docker', 'inspect', db]).stdout)[0]
            assert value['Image'] == MYSQL and value['Config']['Labels']['seata.java-rust-rm'] == token
            command('mysql-stop', ['docker', 'stop', '--time', '5', db], expected=None)
            command('mysql-remove', ['docker', 'rm', db])
            missing = command('mysql-absence', ['docker', 'inspect', db], expected=None)
            save(out / 'cleanup.json', dict(owner=token, removed=missing.returncode != 0 and b'no such object' in missing.stderr.lower()))
        save(out / 'catalog.json', [dict(path=p.relative_to(out).as_posix(), sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name != 'catalog.json'])
    print('JAVA250_RUST_RM_PASS ' + str(out), flush=True)


if __name__ == '__main__':
    main()
