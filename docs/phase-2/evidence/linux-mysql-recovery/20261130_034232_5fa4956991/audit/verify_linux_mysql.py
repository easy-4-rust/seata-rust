"""Verify Linux/MySQL proof bytes and independent recovery process identities."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(folder):
    actual = {str(p.relative_to(folder)).replace("\\", "/"): sha(p)
              for p in folder.rglob("*") if p.is_file() and p.name != "catalog.json"}
    assert load(folder / "catalog.json") == actual
    inputs = load(folder / "source-inputs.json")
    inventory = subprocess.check_output(["git", "ls-files", "--", "Cargo.toml", "Cargo.lock",
        "crates", "third_party/sqlx_mysql", "third_party/time"], cwd=ROOT,
        text=True, encoding="utf-8").splitlines()
    inventory.append("crates/seata_db_mysql/tests/live_linux_checksum.rs")
    assert set(inputs) == set(inventory)
    for source, expected in inputs.items():
        assert sha(ROOT / source) == expected
    for path in (folder / "source").rglob("*.rs"):
        assert sha(path) == sha(ROOT / path.relative_to(folder / "source"))
    assert sha(folder / "runner.py") == sha(ROOT / "tools/application-signals/linux_mysql.py")
    env = load(folder / "environment.json")
    assert env["compiler"].startswith("rustc 1.99.0 ")
    assert env["linux"].startswith("Linux ")
    result = load(folder / "verified.json")
    assert result["status"] == "passed" and result["windows_only_recovery_child_excluded"]
    expected = {"live_linux_checksum": 1, "live_undo_store": 12,
                "live_rm_recovery": 10, "seata_db_mysql": 73}
    assert len(result["results"]) == len(expected)
    assert {r["name"] for r in result["results"]} == set(expected)
    emitted = [json.loads(line) for line in (folder / "build.jsonl").read_text(
        encoding="utf-8-sig").splitlines() if line.startswith("{")]
    binaries = {r["target"]["name"]: r["executable"] for r in emitted
                if r.get("reason") == "compiler-artifact" and r.get("executable")}
    owner = load(folder / "mysql-before.json")
    assert owner["Image"] == env["mysql_image"]
    assert owner["State"]["Running"] and owner["State"]["Pid"] > 0
    total = 0
    for row in result["results"]:
        name = row["name"]
        assert Path(row["binary"]) == Path(binaries[name])
        # The executable may later be rebuilt; the recorded image and run state remain frozen.
        assert len(row["binary_sha256"]) == 64
        assert sha(Path(row["binary"])) == row["binary_sha256"]
        assert row["final"]["State"]["ExitCode"] == 0
        assert not row["final"]["State"]["Running"]
        assert row["running"]["Image"] == env["ubuntu_image"]
        assert row["running"]["HostConfig"]["NetworkMode"] == "container:" + owner["Id"]
        mounts = row["running"]["Mounts"]
        runtime = [m for m in mounts if m["Destination"] == "/seata-owned-runtime"]
        assert len(runtime) == 1 and runtime[0]["RW"]
        assert runtime[0]["Source"].replace("\\", "/").upper().startswith("D:/")
        counts = re.findall(r"test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;", (
            folder / (name + ".log")).read_text(encoding="utf-8"))
        assert counts and int(counts[-1][0]) == expected[name]
        assert int(counts[-1][1]) == (7 if name == "seata_db_mysql" else 0)
        total += int(counts[-1][0])
    proof = load(folder / "observations/checksum-observation.json")
    assert proof["parent_pid"] == 1
    original = bytes(proof["original_bytes"])
    modified = bytes(proof["modified_bytes"])
    assert len(original) == len(modified) and original != modified
    assert hashlib.sha256(original).digest() == bytes(proof["stored_sha256"])
    assert hashlib.sha256(modified).digest() != bytes(proof["stored_sha256"])
    assert b"prepared_fixture" in original and b"tampered_fixture" in modified
    json.loads(original)
    json.loads(modified)
    assert proof["modified_callback"] == "PhaseTwoRollbackFailedRetryable"
    assert proof["restored_callback"] == "PhaseTwoRollbacked"
    assert proof["retained_guard"] == {"branch_id": 42, "xid": proof["xid"],
                                       "log_status": 1, "rollback_info": [123, 125]}
    pids = {proof["parent_pid"]}
    resources = set()
    for mode, outcome in [("modified", "UndoChecksumMismatch"), ("restored", "Applied")]:
        child = load(folder / f"observations/child-{mode}.json")
        exited = load(folder / f"observations/child-{mode}-exit.json")
        assert child["pid"] == exited["pid"] and exited["exit_code"] == 0
        assert "1 passed; 0 failed" in exited["stdout"]
        assert child["result"] == outcome and child["mode"] == mode
        assert (child["xid"], child["branch_id"]) == (proof["xid"], proof["branch_id"])
        pids.add(child["pid"])
        resources.add(child["resource_id"])
    assert len(pids) == 3 and all(pid > 0 for pid in pids)
    assert len(resources) == 1
    assert load(folder / "cleanup.json")["owned_mysql_removed"]
    for version in ["1.99.0", "1.85.0"]:
        logs = (folder / f"windows-{version}-tests.log").read_text(encoding="utf-8-sig")
        counts = re.findall(r"test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;", logs)
        assert sorted(counts) == sorted([("73", "7"), ("0", "2"), ("0", "11"), ("0", "12")])
        assert "Finished" in (folder / f"windows-{version}-clippy.stderr.log").read_text(encoding="utf-8-sig")
    return dict(status="passed", linux_passed=total, linux_ignored=7,
                independent_recovery_children=2, windows_only_child_excluded=1,
                windows_each_passed=73, windows_each_ignored=32,
                catalog_sha256=sha(folder / "catalog.json"))


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve()), indent=2))
