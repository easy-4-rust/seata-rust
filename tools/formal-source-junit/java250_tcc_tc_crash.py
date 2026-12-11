"""Run original Java TCC and Spring fence against a verified current GNU TC build."""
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
from go_tcc_schema import schema
from java250_tcc_runtime import prepare
from tc_certificate_auth_audit import source as verify_source



def main():
    version = sys.argv[1] if len(sys.argv) > 1 else '1.99'
    assert version in ['1.99','1.85'] and len(sys.argv)==3
    tool = 'stable' if version == '1.99' else '1.85.0'
    target = ROOT.parent / ('.seata-target-nodebug' if version == '1.99' else '.seata-target-nodebug-185')
    token = time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:8]
    out = ROOT / 'docs/phase-5/evidence' / ('java250-tcc-tc-crash-' + token)
    work = Path('D:/codex-builds') / ('java250-tcc-tc-crash-' + token)
    out.mkdir(); work.mkdir()
    for name in ['data', 'classes', 'tmp', 'java-home', 'actor', 'bridge', 'original-sources', 'runtime', 'bin']:
        (work / name).mkdir()
    env = os.environ | dict(DOCKER_CONFIG='D:/Temp/seata-docker-config', TEMP='D:/Temp', TMP='D:/Temp',
        CARGO_HOME=str(ROOT.parent / '.seata-cargo-cache'), CARGO_TARGET_DIR=str(target),
        CARGO_PROFILE_DEV_DEBUG='0', CARGO_PROFILE_TEST_DEBUG='0', CARGO_INCREMENTAL='0', CARGO_BUILD_JOBS='2')
    for key in ['JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS', 'SEATA_CONFIG_NAME', 'SEATA_ENV']:
        env.pop(key, None)
    actor_directory = work / 'actor'
    actor_stdout = None; actor_stderr = None
    commands = []; created = False; migrated = False; tc = None; bridge = None; actor = None
    tc_created = False; migration_created = False; tc_closed = False; migration_removed = False
    tc_name = 'java250-tcc-tc-crash-host-' + token.replace('_', '-'); migration_name = tc_name + '-migration'
    ubuntu = 'sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
    db = 'java250-tcc-tc-crash-' + token.replace('_', '-'); password = 'tc-store-owned-fixture-only'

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
            "SELECT 'schedule',HEX(xid),kind,state,attempts,next_attempt_ms,last_revision FROM tc_store.seata_rs_tc_retry_v1 ORDER BY xid",
            "SELECT 'business',id,amount FROM business.orders ORDER BY id",
            "SELECT 'business',branch_id,HEX(xid),HEX(context),HEX(rollback_info),log_status FROM business.undo_log ORDER BY branch_id",
            "SELECT 'business','fence',HEX(xid),branch_id,HEX(action_name),status FROM business.tcc_fence_log ORDER BY xid,branch_id",
            "SELECT 'business','action',HEX(xid),branch_id,phase,order_id,amount_delta FROM business.tcc_actions ORDER BY xid,branch_id,phase"]
        raw = sql(label + '-snapshot', 'SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ; START TRANSACTION WITH CONSISTENT SNAPSHOT; ' + '; '.join(statements) + '; COMMIT')
        groups = {key:[] for key in ['globals','branches','locks','claims','receipts','business','schedule']}
        for row in raw.splitlines():
            key, values = row.split(b'\t',1);groups[key.decode()].append(values)
        for key, lines in groups.items(): (out / (label + '-' + key + '.stdout')).write_bytes(b''.join(line+b'\n' for line in lines))

    def await_json(name):
        deadline = time.monotonic() + 55
        path = actor_directory / name
        while True:
            assert actor.poll() is None, 'Java actor exited before ' + name
            if path.exists():
                try:
                    return json.loads(path.read_bytes())
                except (json.JSONDecodeError, PermissionError):
                    pass
            assert time.monotonic() < deadline, 'Java observation deadline: ' + name
            time.sleep(.03)

    def linux_state(label, name):
        state = json.loads(command(label, ['docker', 'inspect', name]).stdout)[0]
        assert state['Image'] == ubuntu and state['Config']['Labels']['seata.java250-tcc-tc-crash.owner'] == token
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

    print('JAVA250_TCC_TC_CRASH ' + str(out), flush=True)
    save(out/'profile.json',dict(rust_version=version,java_version='2.5.0',transaction_mode='tcc',java_tm_merge=True,java_rm_merge=True,transport='explicit opaque mTLS bridge',jdk=str(JAVA),jdk_sha256=sha(JAVA),tc_platform='x86_64-unknown-linux-gnu',sdk_platform='windows',tc_continuously_running=False,same_tc_container_restarted=True,original_rm_process_preserved=True,rm_process_restarted=False))
    try:
        cp,sources=prepare(out,work)
        inputs=[ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__),ROOT/'tools/formal-source-junit/Java250TcTccCrashActor.java',ROOT/'tools/formal-source-junit/JavaTcTccCrashBridge.java',ROOT/'docs/phase-5/java250-tcc-tc-crash-contract.md']
        inputs.extend(ROOT/('tools/formal-source-junit/'+name) for name in ['java250_tcc_runtime.py','java250_rust_tc_rm.py','java250_rust_tc_tm.py','tc250_client_oracle.py','tc250_client_release.py','tc250_runtime.py','java250_xa_runtime.py','go_tcc_schema.py'])
        for name in ['server/seata_server','crates/seata_protocol','crates/seata_transport','third_party/sqlx_mysql']:
            inputs.extend(p for p in (ROOT/name).rglob('*') if p.is_file())
        inputs.extend([ROOT/'tools/formal-source-junit/java250_tcc_dependencies.json',ROOT/'docs/phase-5/tc-legacy-report-contract.md'])
        source_rows=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in sorted(inputs)]
        save(out/'source-inputs.json',source_rows)
        with zipfile.ZipFile(out/'source-inputs.zip','w',zipfile.ZIP_DEFLATED) as snapshot:
            for row in source_rows:snapshot.write(ROOT/row['path'],row['path'])
        command('javac',[JAVAC,'-encoding','UTF-8','-cp',cp,'-d',work/'classes',*sources,ROOT/'tools/formal-source-junit/JavaTcTccCrashBridge.java',ROOT/'tools/formal-source-junit/Java250TcTccCrashActor.java'])
        save(out/'java-classes-before.json',[dict(path=p.relative_to(work/'classes').as_posix(),sha256=sha(p)) for p in sorted((work/'classes').rglob('*')) if p.is_file()])
        command('java-version',[JAVA,'-version'])
        command('pki', ['cargo', '+' + tool, 'test', '--offline', '--locked', '--manifest-path', ROOT / 'Cargo.toml', '-p',
            'seata-transport', '--features', 'tls', '--test', 'tls_transport', 'export_java_tls_material', '--', '--exact', '--ignored'],
            extra=dict(SEATA_TRANSPORT_TLS_MATERIAL=str(work / 'pki')), timeout=300)
        gnu=(ROOT/sys.argv[2]).resolve();assert gnu.is_relative_to(ROOT)
        assert json.loads((gnu/'result.json').read_bytes())['status']=='TC_GNU_LEGACY_REPORT_EXECUTED'
        verified_count=verify_source(gnu)
        gnu_artifact = json.loads((gnu / 'artifacts.json').read_bytes())[version]['host']
        original_elf = Path(gnu_artifact['path']); assert sha(original_elf) == gnu_artifact['sha256']
        elf = work / 'bin/seata-server'; shutil.copyfile(original_elf, elf)
        raw_elf = elf.read_bytes(); assert raw_elf[:6] == b'\x7fELF\x02\x01' and raw_elf[18:20] == b'\x3e\x00'
        assert gnu_artifact['compiler_marker'].startswith('rustc version ' + version + '.0 ')
        save(out / 'tc-artifact.json', dict(path=str(elf), sha256=sha(elf), compiler_marker=gnu_artifact['compiler_marker'],
            build_evidence=gnu.relative_to(ROOT).as_posix(), reused_source_count=verified_count))
        command('rustc', ['rustc', '+' + tool, '-Vv'])
        shutil.copytree(work / 'pki', work / 'runtime/pki')
        dbport = port(); tcport = port(); (work / 'runtime/password').write_bytes(password.encode())
        resource='jdbc:mysql://127.0.0.1:'+str(dbport)+'/business'

        config = dict(schema_version=1, listen='127.0.0.1:' + str(tcport), mysql=dict(host='127.0.0.1', port=dbport,
            database='tc_store', user='root', password_file='password', allow_loopback_plaintext=True, ca_pem_file=None),
            tls=dict(client_ca_der_files=['pki/root.der'], certificate_der_files=['pki/server.der'], private_key_der_file='pki/server.key.der'),
            credentials=[dict(application_id='java-sdk',group='interop',client_id='java-'+role+'-instance',role=role,auth_mode='peer_certificate',peer_certificate_sha256=sha(work/'pki/client.der'),resources=[] if role=='tm' else [dict(branch_type='tcc',resource_id='java-tcc-order-action')]) for role in ['tm','rm']],
            budgets=dict(maximum_connections=16, maximum_requests=128, maximum_pending=8, maximum_frame_bytes=65536,
                io_timeout_ms=15000, shutdown_timeout_ms=5000, database_connections=8),
            retry=dict(base_ms=1000, maximum_ms=5000, maximum_attempts=64, concurrent=2, batch_size=8, interval_ms=20))
        save(work / 'config.json', config); save(out / 'tc-config.json', config)
        command('mysql-create', ['docker', 'create', '--pull=never', '--name', db, '--label', 'seata.java250-tcc-tc-crash=' + token,
            '--mount', f'type=bind,source={work / "data"},target=/var/lib/mysql', '-p', f'127.0.0.1:{dbport}:3306', '-p', f'127.0.0.1:{tcport}:8091',
            '-e', 'MYSQL_ROOT_PASSWORD=' + password, '-e', 'MYSQL_ROOT_HOST=%', '-e', 'MYSQL_DATABASE=tc_store', MYSQL]); created = True
        command('mysql-start', ['docker', 'start', db])
        command('mysql-ready', ['docker', 'exec', db, 'mysqladmin', '-h127.0.0.1', '-uroot', '-p' + password, '--wait=60', 'ping'], timeout=150)
        db_state = json.loads(command('mysql-network', ['docker', 'inspect', db]).stdout)[0]
        assert db_state['Image'] == MYSQL and db_state['Config']['Labels']['seata.java250-tcc-tc-crash'] == token
        private_ip = db_state['NetworkSettings']['Networks']['bridge']['IPAddress']; assert private_ip
        config['listen'] = private_ip + ':8091'; config['mysql']['port'] = 3306
        save(work / 'runtime/config.json', config); save(out / 'tc-config.json', config)
        options = ['--network', 'container:' + db, '--read-only', '--pids-limit', '64', '--memory', '512m',
            '--label', 'seata.java250-tcc-tc-crash.owner=' + token,
            '--mount', f'type=bind,source={work / "bin"},target=/b,readonly',
            '--mount', f'type=bind,source={work / "runtime"},target=/runtime,readonly', '--entrypoint', '/b/seata-server']
        command('tc-migration-create', ['docker', 'create', '--pull=never', '--name', migration_name, *options, ubuntu, 'migrate-fresh', '/runtime/config.json']); migration_created = True
        command('tc-migration-start', ['docker', 'start', migration_name])
        assert command('tc-migration-wait', ['docker', 'wait', migration_name], timeout=90).stdout.strip() == b'0'
        linux_state('tc-migration-state', migration_name)
        command('tc-migration-logs', ['docker', 'logs', migration_name])
        command('tc-migration-remove', ['docker', 'rm', migration_name]); migration_removed = True; migrated = True
        command('tc-create', ['docker', 'create', '--pull=never', '--name', tc_name, *options, ubuntu, 'run', '/runtime/config.json']); tc_created = True
        business_ddl = schema()
        (out / 'business-schema.sql').write_bytes(business_ddl)
        sql('business-setup', business_ddl.decode())
        sql('mysql-enable-query-log', 'SET GLOBAL log_output="TABLE"; SET GLOBAL general_log=ON')

        linux_ready(0)
        actor,actor_stdout,actor_stderr=start('java-actor',[JAVA,'-XX:ActiveProcessorCount=2','-Xmx512m','-Duser.timezone=UTC','-Duser.home='+str(work/'java-home'),'-Djava.io.tmpdir='+str(work/'tmp'),'-cp',cp,'Java250TcTccCrashActor','127.0.0.1',tcport,work/'pki',work/'actor',resource,password],work)
        for direction in ['commit','rollback']:
            phase=await_json(direction+'-phase-one.json')
            observe(direction+'-prepared')
            (actor_directory/(direction+'-decision-release')).write_bytes(b'actual TCC Try and Fence independently observed\n')
            kind=4 if direction=='commit' else 6
            deadline=time.monotonic()+45
            while not (actor_directory/'wire'/('dropped-'+str(kind)+'.bin')).exists():
                assert actor.poll() is None and time.monotonic()<deadline,'callback response not observed'
                time.sleep(.02)
            observe(direction+'-response-lost')
            before=linux_state(direction+'-pre-kill-state',tc_name)
            assert before['State']['Running'] and before['State']['Pid']>0 and actor.poll() is None
            command(direction+'-tc-sigkill',['docker','kill','--signal','KILL',tc_name])
            assert command(direction+'-tc-kill-wait',['docker','wait',tc_name]).stdout.strip()==b'137'
            stopped=linux_state(direction+'-tc-killed-state',tc_name)
            assert not stopped['State']['Running'] and stopped['State']['ExitCode']==137
            observe(direction+'-tc-stopped')
            await_json(direction+'-decision-returned.json')
            generation=1 if direction=='commit' else 2
            linux_ready(generation)
            after=linux_state(direction+'-post-restart-state',tc_name)
            assert after['Id']==before['Id'] and after['State']['Pid']!=before['State']['Pid'] and actor.poll() is None
            save(out/(direction+'-tc-crash.json'),dict(before=before,stopped=stopped,after=after,java_pid=actor.pid,signal='KILL',exit_code=137,generation=generation))
            (actor_directory/(direction+'-tc-restarted')).write_bytes(b'owned original TC restarted with same store\n')
            # 第二次原响应已在运输端观察，但放行前再次核对持久状态与业务。
            deadline=time.monotonic()+80
            while True:
                records=list((actor_directory/'wire').glob('*-client-*.bin'))
                callbacks=[p for p in records if p.stat().st_size>=18 and int.from_bytes(p.read_bytes()[16:18],'big')==kind]
                if len(callbacks)>=2:break
                assert actor.poll() is None and time.monotonic()<deadline,'TC original callback retry not observed'
                time.sleep(.02)
            observe(direction+'-retry-pending')
            (actor_directory/'wire'/('release-'+str(kind))).write_bytes(b'pending branch and original Fence independently observed\n')
            (actor_directory/(direction+'-retry-response-released')).write_bytes(b'original retry response released after pending observation\n')
            await_json(direction+'-finished.json')
            observe(direction+'-final')
            (actor_directory/(direction+'-observation-release')).write_bytes(b'final snapshot recorded\n')
        assert actor.wait(timeout=15)==0
        stop('java-actor',actor,actor_stdout,actor_stderr);actor=None
        sql('mysql-query-audit', "SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log WHERE command_type IN ('Query','Prepare','Execute') ORDER BY event_time")
        sql('mysql-disable-query-log', 'SET GLOBAL general_log=OFF')
        save(out/'java-classes-after.json',[dict(path=p.relative_to(work/'classes').as_posix(),sha256=sha(p)) for p in sorted((work/'classes').rglob('*')) if p.is_file()])
        assert all(sha(ROOT / row['path']) == row['sha256'] for row in source_rows)
        linux_close(); tc_closed = True
        save(out / 'result.json', dict(status='JAVA250_TCC_TC_CRASH_EXECUTED_AWAITING_AUDIT', whole_plan_complete=False, java_full_sdk_complete=False))
    except BaseException as error:
        save(out / 'failure.json', dict(type=type(error).__name__, message=str(error)))
        if migrated:
            try: observe('failure'); sql('diagnostic-query-log', "SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log WHERE command_type IN ('Query','Prepare','Execute') ORDER BY event_time")
            except BaseException: pass
        raise
    finally:
        source_error = None
        if actor is not None: stop('java-actor', actor, actor_stdout, actor_stderr)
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
            assert value['Image'] == MYSQL and value['Config']['Labels']['seata.java250-tcc-tc-crash'] == token
            command('mysql-stop', ['docker', 'stop', '--time', '5', db], expected=None)
            command('mysql-remove', ['docker', 'rm', db])
            missing = command('mysql-absence', ['docker', 'inspect', db], expected=None)
            save(out / 'cleanup.json', dict(owner=token, removed=missing.returncode != 0 and b'no such object' in missing.stderr.lower(), tc_removed=tc_created, migration_removed=migration_removed))
        save(out / 'catalog.json', [dict(path=path.relative_to(out).as_posix(), sha256=sha(path)) for path in sorted(out.rglob('*')) if path.is_file() and path.name != 'catalog.json'])
        if source_error is not None: raise source_error
    print('JAVA250_TCC_TC_CRASH_EXECUTED ' + str(out), flush=True)


if __name__ == '__main__':
    main()
