"""Authenticated normal-host readiness under real, reversible MySQL permission changes."""
import json
import time
from java_writer_jdbc_profile_tc import need, save


def wait_status(host, event, fetch, expected):
    deadline = time.monotonic() + 12
    while True:
        need(host.poll() is None and host.pid == event['pid'], 'Access health replaced host')
        status, body = fetch(event['address'], '/readyz', expected=None)
        if status == expected:
            need(body == ('ready\n' if expected == 200 else 'not ready\n'), 'Readiness body differs')
            return dict(pid=host.pid, status=status, body=body)
        need(time.monotonic() < deadline, 'Actual readiness did not reach ' + str(expected))
        time.sleep(.1)


def matrix(command, sql, label, host, event, fetch, folder):
    snapshot = 'SELECT id,v FROM access_health_records; SELECT AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=\'access_health_records\'; SELECT (SELECT COUNT(*) FROM undo_log),(SELECT COUNT(*) FROM seata_rs_at_branch_v1),(SELECT COUNT(*) FROM seata_rs_at_commit_attempt)'
    before = command(label+'-access-before', sql+[snapshot])
    cases = [
        ('undo_delete', "REVOKE DELETE ON admission.undo_log FROM 'host_tls_one'@'%'", "GRANT DELETE ON admission.undo_log TO 'host_tls_one'@'%'"),
        ('second_table_update', "REVOKE UPDATE(v) ON admission.access_health_records FROM 'host_tls_one'@'%'", "GRANT UPDATE(v) ON admission.access_health_records TO 'host_tls_one'@'%'"),
        ('terminal_update', "REVOKE UPDATE(commit_terminal) ON admission.seata_rs_at_branch_v1 FROM 'host_tls_one'@'%'", "GRANT UPDATE(commit_terminal) ON admission.seata_rs_at_branch_v1 TO 'host_tls_one'@'%'"),
        ('metadata_execute', "REVOKE EXECUTE ON PROCEDURE admission.seata_rs_at_constraint_flags_v1 FROM 'host_tls_one'@'%'", "GRANT EXECUTE ON PROCEDURE admission.seata_rs_at_constraint_flags_v1 TO 'host_tls_one'@'%'"),
        ('second_table_select', "REVOKE SELECT ON admission.access_health_records FROM 'host_tls_one'@'%'", "GRANT SELECT ON admission.access_health_records TO 'host_tls_one'@'%'"),
        ('current_trigger', 'CREATE TRIGGER access_health_trigger BEFORE UPDATE ON access_health_records FOR EACH ROW SET NEW.v=NEW.v', 'DROP TRIGGER access_health_trigger'),
        ('current_inbound_fk', 'CREATE TABLE access_health_child(id BIGINT UNSIGNED PRIMARY KEY,FOREIGN KEY(id) REFERENCES access_health_records(id)) ENGINE=InnoDB', 'DROP TABLE access_health_child'),
    ]
    results = []
    for name, revoke, restore in cases:
        command(label+'-access-'+name+'-deny', sql+[revoke])
        denied = wait_status(host, event, fetch, 503)
        need(fetch(event['address'], '/livez') == 'live\n', 'Access failure changed liveness')
        command(label+'-access-'+name+'-restore', sql+[restore])
        restored = wait_status(host, event, fetch, 200)
        results.append(dict(name=name, denied=denied, restored=restored))
        save(folder/'access-health.json', results)
    need(command(label+'-access-after', sql+[snapshot]) == before, 'Readiness probes changed data, sequence or AT controls')
