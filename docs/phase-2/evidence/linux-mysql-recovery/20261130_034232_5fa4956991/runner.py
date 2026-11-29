"""Execute exact GNU ELF artifacts against an already owned isolated MySQL.

The state JSON comes from the recorded owned-MySQL setup; ownership, immutable
image and D-backed mounts are checked before any test may perform DDL.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
MYSQL = "sha256:a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902"
UBUNTU = "sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b"


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(args, timeout=180):
    return subprocess.run(args, cwd=ROOT, capture_output=True, timeout=timeout)


def checked(args):
    value = command(args)
    value.check_returncode()
    return value.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--build-json", type=Path, required=True)
    parser.add_argument("--build-log", type=Path, required=True)
    args = parser.parse_args()
    state = json.loads(args.state.read_text(encoding="utf-8"))
    work = Path(state["work"])
    assert work.is_absolute() and work.drive.upper() == "D:"
    out = Path(state["evidence"])
    assert out.is_relative_to(ROOT / "docs/phase-2/evidence/linux-mysql-recovery")
    owner = json.loads(checked(["docker", "inspect", state["name"]]))[0]
    assert owner["Config"]["Labels"]["seata.linux-mysql"] == state["token"]
    assert owner["Image"] == state["image"] == MYSQL
    assert owner["State"]["Running"] and owner["State"]["Pid"] > 0
    data_mount = [m for m in owner["Mounts"] if m["Destination"] == "/var/lib/mysql"]
    assert len(data_mount) == 1
    assert data_mount[0]["Source"].replace("\\", "/").lower() == str(work / "data").replace("\\", "/").lower()
    save(out / "mysql-before.json", owner)
    shutil.copyfile(__file__, out / "runner.py")
    shutil.copyfile(args.build_json, out / "build.jsonl")
    shutil.copyfile(args.build_log, out / "build.log")
    inventory = checked(["git", "ls-files", "--", "Cargo.toml", "Cargo.lock", "crates", "third_party/sqlx_mysql", "third_party/time"]).decode().splitlines()
    inventory.append("crates/seata_db_mysql/tests/live_linux_checksum.rs")
    inputs = {p: sha(ROOT / p) for p in sorted(set(inventory))}
    save(out / "source-inputs.json", inputs)
    for path in ["crates/seata_db_mysql/tests/live_linux_checksum.rs",
                 "crates/seata_db_mysql/tests/support/owned_mysql.rs",
                 "crates/seata_db_mysql/tests/support/undo_store_fixture.rs"]:
        target = out / "source" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, target)
    save(out / "environment.json", dict(
        compiler=checked(["rustc", "+stable", "-Vv"]).decode(),
        git_head=checked(["git", "rev-parse", "HEAD"]).decode().strip(),
        linux=checked(["docker", "run", "--rm", "--pull=never", "--network", "none", UBUNTU, "uname", "-a"]).decode().strip(),
        ubuntu_image=UBUNTU, mysql_image=MYSQL))
    rows = [json.loads(line) for line in args.build_json.read_text(encoding="utf-8-sig").splitlines() if line.startswith("{")]
    artifacts = [r for r in rows if r.get("reason") == "compiler-artifact" and r.get("executable")]
    targets = {r["target"]["name"]: r for r in artifacts}
    assert set(targets) == {"seata_db_mysql", "live_undo_store", "live_rm_recovery", "live_linux_checksum"}
    results = []
    try:
        for name in ["live_linux_checksum", "live_undo_store", "live_rm_recovery", "seata_db_mysql"]:
            binary = Path(targets[name]["executable"])
            raw = binary.read_bytes()
            assert raw[:6] == b"\x7fELF\x02\x01" and raw[18:20] == b"\x3e\x00"
            argv = ["--nocapture", "--test-threads=1"]
            if name != "seata_db_mysql":
                argv += ["--ignored"]
            if name == "live_linux_checksum":
                argv += ["--exact", "persisted_checksum_rejects_modified_undo_then_same_branch_completes"]
            if name == "live_rm_recovery":
                # Existing Windows-only child executable fixture remains explicitly uncovered.
                argv += ["--skip", "cancelled_dispatch_retains_pending_and_new_process_recovers_original_identity"]
            container = "seata-linux-db-test-" + state["token"]
            cmd = ["docker", "create", "--pull=never", "--name", container,
                   "--label", "seata.linux-mysql=" + state["token"],
                   "--network", "container:" + state["name"],
                   "--mount", f"type=bind,source={binary.parent},target=/b,readonly",
                   "--mount", f"type=bind,source={work / 'runtime'},target=/seata-owned-runtime",
                   "--workdir", "/seata-owned-runtime",
                   "-e", "SEATA_MYSQL_PORT=3306", "-e", "SEATA_MYSQL_PASSWORD=seata-mysql-fixture-only",
                   "-e", "SEATA_MYSQL_DATABASE=" + state["database"],
                   "-e", "SEATA_UNDO_SCHEMA_PATH=/seata-owned-runtime/original-undo.sql",
                   "-e", "SEATA_UNDO_STORE_OUT=/seata-owned-runtime/out",
                   "--entrypoint", "/b/" + binary.name, UBUNTU, *argv]
            checked(cmd)
            try:
                checked(["docker", "start", container])
                running = json.loads(checked(["docker", "inspect", container]))[0]
                exit_code = int(checked(["docker", "wait", container]).strip())
                logs = checked(["docker", "logs", container]).decode("utf-8")
                final = json.loads(checked(["docker", "inspect", container]))[0]
                (out / (name + ".log")).write_text(logs, encoding="utf-8")
                # Docker logs may write panic diagnostics on stderr, preserve those as well.
                log_result = command(["docker", "logs", container])
                (out / (name + ".stderr.log")).write_bytes(log_result.stderr)
                assert exit_code == final["State"]["ExitCode"] == 0, name
                assert "test result: ok." in logs and "0 failed" in logs, name
                results.append(dict(name=name, command=cmd, running=running, final=final,
                                    binary_sha256=sha(binary), binary=str(binary)))
                print(name, logs.split("test result: ")[-1].strip(), flush=True)
            finally:
                current = json.loads(checked(["docker", "inspect", container]))[0]
                assert current["Config"]["Labels"]["seata.linux-mysql"] == state["token"]
                checked(["docker", "rm", "-f", container])
        shutil.copytree(work / "runtime/out", out / "observations")
        assert inputs == {p: sha(ROOT / p) for p in inputs}
        save(out / "verified.json", dict(status="passed", results=results,
             windows_only_recovery_child_excluded=True,
             scope="Linux/MySQL component peer; not original Java TC or crash-restarted RM host"))
    finally:
        current = json.loads(checked(["docker", "inspect", state["name"]]))[0]
        assert current["Config"]["Labels"]["seata.linux-mysql"] == state["token"]
        assert current["Image"] == MYSQL
        (out / "mysql.log").write_bytes(checked(["docker", "logs", state["name"]]))
        checked(["docker", "stop", "--time", "10", state["name"]])
        checked(["docker", "rm", state["name"]])
        save(out / "cleanup.json", dict(owned_mysql_removed=True, data_retained=str(work / "data")))
    save(out / "catalog.json", {str(p.relative_to(out)).replace("\\", "/"): sha(p)
         for p in sorted(out.rglob("*")) if p.is_file() and p.name != "catalog.json"})


if __name__ == "__main__":
    main()
