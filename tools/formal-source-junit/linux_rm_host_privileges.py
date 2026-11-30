"""Compose existing deployment grants with real Linux callback permission loss."""
import json
import os

import rm_host_least_privilege as shared


def configure(command, sql, sql_base, out, work, container, source_root=None):
    # 旧宽权限身份的无害写探针应成功；同一探针在新授权下必须真实拒绝。
    command("least-broad-binding-write", ["docker", "exec", "-e", "MYSQL_PWD=" + shared.PASSWORD, container,
        "mysql", "--ssl-mode=VERIFY_IDENTITY", "--ssl-ca=/seata-tls/ca.pem", "--ssl-cert=/seata-tls/client.pem",
        "--ssl-key=/seata-tls/client.key.pem", "-h127.0.0.1", "-uhost_tls_one", "admission", "-e",
        "UPDATE admission.seata_rs_at_resource_binding SET jdbc_profile=jdbc_profile WHERE slot=1"])
    env = os.environ | dict(TEMP="D:/Temp", TMP="D:/Temp", DOCKER_CONFIG="D:/Temp/seata-docker-config")
    shared.configure(command, sql_base, out, work, env, container, source_root=source_root)


def revoke(sql, direction):
    sql(direction + "-permission-clear-errors", "TRUNCATE TABLE performance_schema.events_statements_history_long")
    sql(direction + "-permission-revoke", "REVOKE DELETE ON admission.undo_log FROM 'host_tls_two'@'%'")
    sql(direction + "-permission-revoked-grants", "SHOW GRANTS FOR 'host_tls_two'@'%'")


def verify_denied(sql, save, evidence, direction, state, live, fetch, wait, phase, control_query, original, address):
    prefix = 'seata_mysql_control_total{operation="' + direction + '",outcome="before_commit_error"} '
    def failures():
        return sum(int(line[len(prefix):]) for line in fetch(address).splitlines() if line.startswith(prefix))
    before = failures()
    wait(lambda: failures() > before, state["Name"].lstrip("/"), 45)
    errors = sql(direction + "-permission-errors", "SELECT CAST(JSON_ARRAY(e.MYSQL_ERRNO,e.RETURNED_SQLSTATE,e.ROWS_AFFECTED,h.account,e.THREAD_ID) AS CHAR) FROM performance_schema.events_statements_history_long e JOIN host_tls_sessions h ON h.thread_id=e.THREAD_ID WHERE e.MYSQL_ERRNO=1142 AND h.account='host_tls_two'")
    errors = [json.loads(row) for row in errors.splitlines()]
    assert errors and all(row[:4] == [1142, "42000", 0, "host_tls_two"] for row in errors)
    control = sql(direction + "-permission-control", control_query).split("\t")
    assert control[1:4] == ["0", "0", "1"] and control[4].lower() == phase["checksum"]
    undo = sql(direction + "-permission-undo", f"SELECT HEX(rollback_info) FROM undo_log WHERE xid=X'{phase['xid'].encode().hex()}' AND branch_id={phase['branch_id']} AND log_status=0")
    assert bytes.fromhex(undo) == original
    assert sql(direction + "-permission-business", "SELECT v FROM rm_host_records WHERE id=1") == "11"
    assert fetch(address, "/readyz", 503) == "not ready\n" and fetch(address, "/livez") == "live\n"
    current = live(state["Name"].lstrip("/"))
    assert current["State"]["Pid"] == state["State"]["Pid"]
    metrics = fetch(address)
    assert f'seata_rm_journal_branches{{phase="{direction}",state="pending"}} 1\n' in metrics
    (evidence / "permission-denied.metrics").write_text(metrics)
    save(evidence / "permission-denied.json", dict(pid=current["State"]["Pid"], errors=errors, control=control,
         ready="not ready\n", live="live\n", business_value=11, original_undo_preserved=True,
         callback_failures_before=before, callback_failures_after=failures()))
    sql(direction + "-permission-restore", "GRANT DELETE ON admission.undo_log TO 'host_tls_two'@'%'")
    sql(direction + "-permission-restored-grants", "SHOW GRANTS FOR 'host_tls_two'@'%'")
