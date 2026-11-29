"""Actual TLS account boundary checks for the separated AT deployment profile."""
import json
import re
import subprocess
from java_writer_jdbc_profile_tc import PASSWORD, need, save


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


def configure(command, sql, out, work, env, container):
    # 新边界测试首先必须能检出当前宽授权配置；实际部署授权随后实施。
    check_boundaries('host_tls_one', out, work, env, container)
