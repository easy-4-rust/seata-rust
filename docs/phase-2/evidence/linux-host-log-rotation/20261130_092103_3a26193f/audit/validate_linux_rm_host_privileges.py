"""Audit separated grants, real TLS users and revoked callback atomicity on Linux."""
import json
import http.client
import io
from pathlib import Path
import re
import sys

import rm_host_least_privilege as shared
import validate_rm_host_privileges as grant_audit
import validate_linux_rm_host_recovery as base
import validate_linux_rm_host_isolation as isolation


def verify(out):
    result = isolation.verify(out)
    assert base.load(out / "result.json")["least_privilege"] is True
    commands = {row["label"]: row for row in base.load(out / "commands.json")}
    assert commands["least-broad-binding-write"]["exit_code"] == 0
    assert commands["least-broad-binding-write"]["argv"][-1] == "UPDATE admission.seata_rs_at_resource_binding SET jdbc_profile=jdbc_profile WHERE slot=1"
    frozen = base.load(out / "source-inputs.json")
    for file in ["at_rm_grants.sql.in", "at_writer_grants.sql.in", "at_metadata_grants.sql.in"]:
        assert "deploy/mysql/" + file in frozen
    denied_count = 0
    for user in ["host_tls_writer", "host_tls_one", "host_tls_two", "host_metadata"]:
        grants = grant_audit.grants((out / ("least-grants-" + user + ".stdout")).read_text().splitlines())
        assert grants == grant_audit.expected(user)
        if user == "host_metadata":
            continue
        probes = base.load(out / "privileges" / (user + "-probes.json"))
        assert probes[0]["name"] == "identity" and probes[0]["exit_code"] == 0
        assert probes[0]["stdout"].splitlines() == [user + "@%\tTLSv1.3", "1"]
        expected = shared.probes(user, user != "host_tls_writer")
        assert [(p["name"], p["sql"]) for p in probes[1:]] == expected
        for p in probes[1:]:
            assert p["exit_code"] != 0 and re.search(r"ERROR (1044|1142|1143|1227|1370)\b", p["stderr"])
            denied_count += 1
    assert denied_count == 50
    accounts = (out / "least-account-facts.stdout").read_text().splitlines()
    assert accounts == ["host_metadata\t%\t\tY", "host_tls_one\t%\tX509\tN", "host_tls_two\t%\tX509\tN", "host_tls_writer\t%\tX509\tN"]
    assert "DEFINER=`host_metadata`@`%`" in (out / "least-procedure-facts.stdout").read_text()
    normal = grant_audit.expected("host_tls_two")
    for direction in ["commit", "rollback"]:
        folder = out / direction
        producer = base.load(folder / "producer-privileges.json")
        assert producer == dict(affected=[1, 1, 1], read_own_rows=[dict(id=1,v=10),dict(id=2,v=21)],
            independent_before_rollback=[1,10],final_rows=[1,10],hidden_trigger_rejected=True,
            trigger_effects=0,cross_schema_inbound_fk_rejected=True,child_rows_preserved=1)
        writer = (out / (direction + "-writer-mysql-sessions.stdout")).read_text().splitlines()
        assert writer and all(len(r.split("\t")) == 4 and int(r.split("\t")[0]) > 0 and
            r.split("\t")[1:3] == ["host_tls_writer", "TLSv1.3"] and r.split("\t")[3] not in ["", "NULL"] for r in writer)
        state = base.load(folder / "two-running.json")
        phase = base.load(folder / "phase-held.json")
        denied = base.load(folder / "permission-denied.json")
        assert denied["pid"] == state["State"]["Pid"]
        assert denied["ready"] == "not ready\n" and denied["live"] == "live\n"
        assert denied["business_value"] == 11 and denied["original_undo_preserved"] is True
        assert denied["callback_failures_after"] > denied["callback_failures_before"]
        errors = [json.loads(row) for row in (out / (direction + "-permission-errors.stdout")).read_text().splitlines()]
        assert errors == denied["errors"] and errors
        assert all(e[:4] == [1142,"42000",0,"host_tls_two"] and isinstance(e[4],int) for e in errors)
        control = (out / (direction + "-permission-control.stdout")).read_text().strip().split("\t")
        assert control == denied["control"] and control[1:4] == ["0","0","1"] and control[4].lower() == phase["checksum"]
        assert bytes.fromhex((out / (direction + "-permission-undo.stdout")).read_text().strip()) == (folder / "original.undo.json").read_bytes()
        assert (out / (direction + "-permission-business.stdout")).read_bytes().strip() == b"11"
        revoked = grant_audit.grants((out / (direction + "-permission-revoked-grants.stdout")).read_text().splitlines())
        expected = {scope:set(permissions) for scope,permissions in normal.items()}
        expected['`admission`.`undo_log`'].remove('DELETE')
        assert revoked == expected
        restored = grant_audit.grants((out / (direction + "-permission-restored-grants.stdout")).read_text().splitlines())
        assert restored == normal
        assert base.load(folder / "permission-restored.json") == dict(pid=state["State"]["Pid"],ready="ready\n")
        # 从真实 HTTP 字节独立复核第二宿主的降级、存活和恢复，不只相信摘要 JSON。
        port = base.load(folder / "two-started.json")["address"].rsplit(":",1)[1]
        responses = []
        for label, command in commands.items():
            if not label.startswith(direction + "-http-"):
                continue
            script = command["argv"][-1]
            if "/dev/tcp/127.0.0.1/" + port + ";" not in script:
                continue
            raw = (out / (label + ".stdout")).read_bytes()
            class BufferedSocket:
                def makefile(self, *args, **kwargs):
                    return io.BytesIO(raw)
            response = http.client.HTTPResponse(BufferedSocket())
            response.begin()
            body = response.read()
            path = "/readyz" if "GET /readyz HTTP" in script else "/livez" if "GET /livez HTTP" in script else "/metrics"
            responses.append((path,response.status,body))
        assert ("/readyz",503,b"not ready\n") in responses
        degraded = responses.index(("/readyz",503,b"not ready\n"))
        assert ("/readyz",200,b"ready\n") in responses[degraded+1:] and ("/livez",200,b"live\n") in responses[degraded+1:]
        settings = base.load(folder / "two-host.json")
        assert settings["at_permissions"] == dict(business_tables=["rm_host_records"],check_timeout_ms=2000)
    result.update(separated_runtime_users=3, actual_database_denials=50, revoked_callback_directions=2,
                  actual_permission_errno=1142, same_pid_readiness_recovered=True)
    return result


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve()),indent=2))
