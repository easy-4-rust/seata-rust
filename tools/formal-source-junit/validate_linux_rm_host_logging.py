"""Verify actual host JSON records, final sync report and bounded metrics."""
import hashlib
import json
from pathlib import Path
import re
import sys

import validate_linux_rm_host_privileges as privileges
import validate_linux_rm_host_recovery as base


def verify(out):
    result = privileges.verify(out)
    assert base.load(out / "result.json")["structured_logs"] is True
    sizes = {}
    for direction in ["commit", "rollback"]:
        folder = out / direction
        phase = base.load(folder / "phase-held.json")
        runtime = next(Path(m["Source"]) for m in base.load(folder / "two-running.json")["Mounts"] if m["Destination"] == "/journal")
        for generation in ["one", "two"]:
            settings = base.load(folder / (generation + "-host.json"))["structured_logs"]
            assert settings == dict(path=f"/journal/{generation}-events.jsonl",capacity=256,maximum_record_bytes=8192,
                maximum_file_bytes=8388608,records_per_sync=16,sync_interval_ms=100,shutdown_timeout_ms=5000)
            assert (out / f"{direction}-{generation}-log-permissions.stdout").read_text().strip() == "600 65532 65532"
            assert base.sha(folder / (generation + "-events.jsonl")) == base.sha(runtime / (generation + "-events.jsonl"))
        raw = (folder / "two-events.jsonl").read_bytes()
        assert raw and raw.endswith(b"\n") and len(raw) <= 8388608
        for secret in [b"seata-mysql-fixture-only",b"rm-host-recovery-test-token",b"jdbc:mysql:",b"BEGIN PRIVATE KEY",b"rollback_info",b"UPDATE rm_host_records"]:
            assert secret not in raw
        records = [json.loads(line) for line in raw.splitlines()]
        for record in records:
            assert set(record) == {"fields","level","target","timestamp_unix_millis"}
            assert record["target"] in ["seata_rm::rpc","seata_rm::callback","seata_rm::callback_write","seata_db_mysql::control","seata_db_mysql::undo"]
            assert record["level"] in ["INFO","WARN"] and isinstance(record["timestamp_unix_millis"],int)
            fields = record["fields"]
            if "xid" in fields:
                assert fields["xid"] == phase["xid"]
            if "branch_id" in fields:
                assert int(fields["branch_id"]) == phase["branch_id"]
            for key in ["resource_sha256","resource_digest"]:
                if key in fields:
                    assert fields[key] == hashlib.sha256(phase["resource"].encode()).hexdigest()
        fields = [r["fields"] for r in records]
        assert any(f["message"] == "mysql_undo_checksum_rejected" for f in fields)
        assert any(f["message"] == "mysql_control_outcome" and f["operation"] == direction and f["outcome"] == "before_commit_error" for f in fields)
        assert any(f["message"] == "rm_callback_decision" and f["branch_status"] == ("PhaseTwoCommitted" if direction == "commit" else "PhaseTwoRollbacked") for f in fields)
        stopped = json.loads((out / (direction + "-second-logs.stdout")).read_bytes().splitlines()[-1])
        report = stopped["structured_logs"]
        assert set(report) == {"written_records","synchronized_records","written_bytes","sync_operations"}
        assert report["written_records"] == report["synchronized_records"] == len(records)
        assert report["written_bytes"] == len(raw) and report["sync_operations"] > 0
        previous = 0
        for name in ["rejected.metrics","completed.metrics"]:
            text = (folder / name).read_text()
            selected = [line for line in text.splitlines() if line.startswith("seata_structured_logs_")]
            assert len(selected) == 6
            accepted, = re.findall(r"^seata_structured_logs_accepted_total (\d+)$",text,re.M)
            received, = re.findall(r"^seata_structured_logs_received_total (\d+)$",text,re.M)
            assert previous <= int(accepted) <= len(records) and int(received) <= int(accepted)
            assert int(accepted) > 0
            previous = int(accepted)
            for reason in ["full","closed","oversize","invalid"]:
                assert f'seata_structured_logs_dropped_total{{reason="{reason}"}} 0' in selected
        sizes[direction] = dict(records=len(records),bytes=len(raw),sync_operations=report["sync_operations"])
    result.update(actual_structured_logs=sizes, mode_0600=True, final_records_synchronized=True,
                  structured_log_series=6, sensitive_sentinels_absent=True)
    return result


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve()),indent=2))
