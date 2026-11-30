"""Actual TLS account boundary checks for the separated AT deployment profile."""
import json
import re
import subprocess
from java_writer_jdbc_profile_tc import ROOT, MIGRATIONS, PASSWORD, need, save, put


def probes(user, host):
    values = [
        ('permanent_create', 'CREATE TABLE admission.lp_forbidden(id INT)'),
        ('permanent_alter', 'ALTER TABLE admission.rm_host_records ADD COLUMN forbidden INT'),
        ('permanent_drop', 'DROP TABLE admission.lp_ddl_probe'),
        ('account_create', "CREATE USER 'lp_forbidden'@'localhost' ACCOUNT LOCK"),
        ('grant', "GRANT SELECT ON admission.* TO '" + user + "'@'%'"),
        ('global_setting', 'SET GLOBAL max_connections=1000'),
        ('system_accounts', 'SELECT User FROM mysql.user'),
        ('raw_fk_dictionary', 'SELECT COUNT(*) FROM information_schema.INNODB_FOREIGN'),
        ('binding_update', 'UPDATE admission.seata_rs_at_resource_binding SET jdbc_profile=jdbc_profile WHERE slot=1'),
        ('undo_rewrite', 'UPDATE admission.undo_log SET rollback_info=rollback_info WHERE 1=0'),
        ('history_delete', 'DELETE FROM admission.seata_rs_at_branch_v1 WHERE 1=0'),
        ('history_identity', 'UPDATE admission.seata_rs_at_branch_v1 SET resource_id=resource_id WHERE 1=0'),
        ('attempt_delete', 'DELETE FROM admission.seata_rs_at_commit_attempt WHERE 1=0'),
        ('routine_replace', 'ALTER PROCEDURE admission.seata_rs_at_constraint_flags_v1 SQL SECURITY INVOKER'),
    ]
    if host:
        values += [('checksum_rewrite', 'UPDATE admission.seata_rs_at_branch_v1 SET undo_sha256=undo_sha256 WHERE 1=0'),
            ('witness_rewrite', 'UPDATE admission.seata_rs_at_branch_v1 SET first_phase_committed=first_phase_committed WHERE 1=0'),
            ('attempt_read', 'SELECT xid FROM admission.seata_rs_at_commit_attempt LIMIT 0'),
            ('temporary_create', 'CREATE TEMPORARY TABLE admission.lp_temporary(id INT)')]
    return values


def check_boundaries(user, out, work, env, container):
    args = ['docker', 'exec', '-e', 'MYSQL_PWD=' + PASSWORD, container, 'mysql', '--default-character-set=utf8mb4',
        '--ssl-mode=VERIFY_IDENTITY', '--ssl-ca=/seata-tls/ca.pem', '--ssl-cert=/seata-tls/client.pem', '--ssl-key=/seata-tls/client.key.pem',
        '-h127.0.0.1', '-u' + user, '-r', '-N', '-B', 'admission', '-e']
    rows = []
    identity_sql = "SELECT CURRENT_USER(),(SELECT VARIABLE_VALUE FROM performance_schema.session_status WHERE VARIABLE_NAME='Ssl_version'); SELECT jdbc_profile FROM seata_rs_at_resource_binding WHERE slot=1"
    for name, statement in [('identity', identity_sql), *probes(user, user != 'host_tls_writer')]:
        value = subprocess.run(args + [statement], cwd=work, env=env, capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        row = dict(name=name, sql=statement, exit_code=value.returncode, stdout=value.stdout.decode(errors='replace'), stderr=value.stderr.decode(errors='replace'))
        rows.append(row); save(out / 'privileges' / (user + '-probes.json'), rows)
        if name == 'identity':
            need(value.returncode == 0 and value.stdout.decode().splitlines() == [user + '@%\tTLSv1.3', '1'], 'Runtime TLS identity/binding probe differs')
        else:
            need(value.returncode != 0 and re.search(r'ERROR (1044|1142|1143|1227|1370)\b', row['stderr']), 'Runtime account has forbidden privilege: ' + user + '/' + name)


def configure(command, sql, out, work, env, container, source_root=None):
    command('least-accounts', sql + ["CREATE USER 'host_tls_writer'@'%' IDENTIFIED BY '" + PASSWORD + "' REQUIRE X509; CREATE USER 'host_metadata'@'%' ACCOUNT LOCK; CREATE TABLE rm_host_records(id INT PRIMARY KEY,v INT NOT NULL) ENGINE=InnoDB; CREATE TABLE lp_ddl_probe(id INT) ENGINE=InnoDB"])
    migration_root=source_root/'crates/seata_db_mysql/migrations' if source_root else MIGRATIONS
    body = (migration_root / '012_seata_rs_at_constraint_flags.sql').read_text(encoding='utf-8')
    import hashlib
    provenance=[dict(path=str(migration_root/'012_seata_rs_at_constraint_flags.sql'),sha256=hashlib.sha256((migration_root/'012_seata_rs_at_constraint_flags.sql').read_bytes()).hexdigest())]
    old = 'CREATE PROCEDURE seata_rs_at_constraint_flags_v1'
    need(body.count(old) == 1, '012 procedure declaration differs')
    body = body.replace(old, "CREATE DEFINER='host_metadata'@'%' PROCEDURE seata_rs_at_constraint_flags_v1")
    put(out / 'privileges' / 'metadata-procedure.sql', body)
    command('least-metadata-procedure', sql[:2] + ['-i'] + sql[2:-1], data=body.encode())
    # 为独立观察保存原物理连接线程；仅此测量过程以部署账号为定义者。
    observer = "ALTER TABLE host_tls_sessions ADD COLUMN thread_id BIGINT UNSIGNED; DROP PROCEDURE host_tls_observe; CREATE PROCEDURE host_tls_observe() SQL SECURITY DEFINER INSERT INTO host_tls_sessions SELECT CONNECTION_ID(),SUBSTRING_INDEX(USER(),'@',1),(SELECT VARIABLE_VALUE FROM performance_schema.session_status WHERE VARIABLE_NAME='Ssl_version'),(SELECT VARIABLE_VALUE FROM performance_schema.session_status WHERE VARIABLE_NAME='Ssl_cipher'),(SELECT THREAD_ID FROM performance_schema.threads WHERE PROCESSLIST_ID=CONNECTION_ID())"
    command('least-thread-observer', sql + [observer])
    values = dict(SCHEMA='admission', BUSINESS_TABLE='rm_host_records', WRITER_USER='host_tls_writer', METADATA_USER='host_metadata', ACCOUNT_HOST='%')
    for user in ['host_tls_writer', 'host_tls_one', 'host_tls_two']:
        command('least-revoke-' + user, sql + ["REVOKE ALL PRIVILEGES, GRANT OPTION FROM '" + user + "'@'%'"])
    for name, extra in [('at_metadata_grants.sql.in', {}), ('at_writer_grants.sql.in', {}), ('at_rm_grants.sql.in', dict(RM_USER='host_tls_one')), ('at_rm_grants.sql.in', dict(RM_USER='host_tls_two'))]:
        settings = values | extra
        source=(source_root or ROOT) / 'deploy/mysql' / name
        text = re.sub(r'\{\{([A-Z_]+)\}\}', lambda m: settings[m[1]], source.read_text(encoding='utf-8'))
        provenance.append(dict(path=str(source),sha256=hashlib.sha256(source.read_bytes()).hexdigest()))
        save(out/'privileges/template-sources.json',provenance)
        need('{{' not in text and '}}' not in text, 'Unexpanded deployment token')
        label = name.removesuffix('.sql.in') + ('-' + extra['RM_USER'] if extra else '')
        put(out / 'privileges' / (label + '.sql'), text)
        command('least-' + label, sql + [text])
    for user in ['host_tls_writer', 'host_tls_one', 'host_tls_two']:
        # 该额外 EXECUTE 仅为独占测试的 init_connect TLS/线程观察，不属于生产模板。
        command('least-observer-' + user, sql + ["GRANT EXECUTE ON PROCEDURE admission.host_tls_observe TO '" + user + "'@'%'"])
        command('least-grants-' + user, sql + ["SHOW GRANTS FOR '" + user + "'@'%'"])
        check_boundaries(user, out, work, env, container)
    command('least-grants-host_metadata', sql + ["SHOW GRANTS FOR 'host_metadata'@'%'"])
    command('least-procedure-facts', sql + ["SHOW CREATE PROCEDURE seata_rs_at_constraint_flags_v1"])
    command('least-account-facts', sql + ["SELECT User,Host,ssl_type,account_locked FROM mysql.user WHERE User IN ('host_tls_writer','host_tls_one','host_tls_two','host_metadata') ORDER BY User"])
    command('least-statement-history', sql + ["UPDATE performance_schema.setup_consumers SET ENABLED='YES' WHERE NAME='events_statements_history_long'"])
    save(out / 'privileges' / 'profile.json', dict(schema='admission', business=['rm_host_records'], writer='host_tls_writer', hosts=['host_tls_one', 'host_tls_two'], metadata='host_metadata',
        metadata_locked=True, runtime_x509=True, observer_extra_execute='admission.host_tls_observe', permanent_ddl=False, runtime_process=False, runtime_trigger=False, runtime_references=False))


def revoke(command, sql, label):
    command(label + '-permission-clear-errors', sql + ['TRUNCATE TABLE performance_schema.events_statements_history_long'])
    command(label + '-permission-revoke', sql + ["REVOKE DELETE ON admission.undo_log FROM 'host_tls_two'@'%'"])
    command(label + '-permission-revoked-grants', sql + ["SHOW GRANTS FOR 'host_tls_two'@'%'"])


def wait_denied(command, sql, label, host, second, fetch, folder, original, undo_query, control_query, digest, direction, access_health=False):
    import time
    deadline = time.monotonic() + 45; attempts = 0
    query = "SELECT CAST(JSON_ARRAY(e.MYSQL_ERRNO,e.RETURNED_SQLSTATE,e.ROWS_AFFECTED,h.account,e.THREAD_ID) AS CHAR) FROM performance_schema.events_statements_history_long e JOIN host_tls_sessions h ON h.thread_id=e.THREAD_ID WHERE e.MYSQL_ERRNO=1142 AND h.account='host_tls_two'"
    while True:
        need(host.poll() is None and host.pid == second['pid'], 'Permission fault replaced host')
        attempts += 1; raw = command(label + '-permission-errors-' + str(attempts), sql + [query])
        errors = [json.loads(line) for line in raw.splitlines()]
        if errors: break
        need(time.monotonic() < deadline, 'No actual runtime MySQL privilege error observed')
        time.sleep(.2)
    need(all(e[:4] == [1142, '42000', 0, 'host_tls_two'] for e in errors), 'Runtime denial code/account differs')
    need(bytes.fromhex(command(label + '-permission-undo', sql + [undo_query]).decode().strip()) == original, 'Permission failure changed restored Undo')
    control = command(label + '-permission-control', sql + [control_query]).decode().strip().split('\t')
    need(control[1:4] == ['0', '0', '1'] and control[4].lower() == digest, 'Permission failure advanced control state')
    need(command(label + '-permission-business', sql + ['SELECT v FROM rm_host_records WHERE id=1']).strip() == b'11', 'Denied control transaction partially committed compensation')
    readiness = None
    if access_health:
        from rm_host_access_health import wait_status
        readiness = wait_status(host, second, fetch, 503)
        # 健康 Prepare 同样产生 1142；单凭错误表不能证明回调运行。
        # 原字节已恢复后再观察正式回调失败计数增长，排除健康采样计数。
        prefix = 'seata_mysql_control_total{operation="'+direction+'",outcome="before_commit_error"} '
        def failures():
            return sum(int(line[len(prefix):]) for line in fetch(second['address']).splitlines() if line.startswith(prefix))
        baseline = failures(); deadline = time.monotonic()+45
        while failures() <= baseline:
            need(host.poll() is None and time.monotonic()<deadline, 'Restored-byte callback did not fail while permission was revoked')
            time.sleep(.1)
        save(folder/'permission-callback-progress.json', dict(before=baseline, after=failures(), original_bytes_restored=True, missing_permission='undo_log DELETE'))
    ready = readiness['body'] if readiness else fetch(second['address'], '/readyz'); live = fetch(second['address'], '/livez'); metrics = fetch(second['address'])
    need(ready == ('not ready\n' if access_health else 'ready\n') and live == 'live\n' and 'seata_rm_journal_branches{phase="' + direction + '",state="pending"} 1\n' in metrics, 'Permission failure corrupted readiness/Pending')
    save(folder / 'permission-denied.json', dict(pid=host.pid, errors=errors, control=control, ready=ready, live=live, business_value=11, original_undo_preserved=True))
    put(folder / 'permission-denied.metrics', metrics)
    command(label + '-permission-restore', sql + ["GRANT DELETE ON admission.undo_log TO 'host_tls_two'@'%'"])
    command(label + '-permission-restored-grants', sql + ["SHOW GRANTS FOR 'host_tls_two'@'%'"])
    if access_health:save(folder/'permission-readiness-restored.json', wait_status(host, second, fetch, 200))
