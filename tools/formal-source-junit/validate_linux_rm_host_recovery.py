"""Audit actual Linux generations, original TC frames and persistent recovery."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("linux_host_wire", ROOT / "tools/java-go-at-shared-lock/wire.py")
wire = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wire)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(out):
    actual = {str(p.relative_to(out)).replace("\\", "/"): sha(p)
              for p in out.rglob("*") if p.is_file() and p.name != "catalog.json"}
    assert load(out / "catalog.json") == actual
    frozen = load(out / "source-inputs.json")
    required = subprocess.check_output(["git","ls-files","--cached","--others","--exclude-standard","--",
        "Cargo.toml","Cargo.lock","crates","third_party","examples/mysql_rm_host"],cwd=ROOT).decode().splitlines()
    assert set(required).issubset(frozen), "executed product/source inventory is incomplete"
    assert "tools/formal-source-junit/linux_rm_host_recovery.py" in frozen
    for path, expected in frozen.items():
        # 产品源码必须对应当前工作树；控制器则核对本次实际执行并保留的原字节快照。
        # 允许控制器后续修正健康轮询时序，不把已执行的产品测试重标为新控制器运行。
        source = out / "runner.py" if path == "tools/formal-source-junit/linux_rm_host_recovery.py" else ROOT / path
        assert sha(source) == expected
    env = load(out / "environment.json")
    assert any(env["compiler"].startswith("rustc " + version + ".0 ") for version in ["1.99", "1.85"])
    assert env["tc_sha256"] == "aef2e8386c97deb78b45c6ad662ad601447def6f5c23537b7d5b1a314654c5d5"
    assert "os.name = Linux" in (out / "linux-java-runtime.stderr").read_text(encoding="utf-8")
    assert (out / "linux-kernel.stdout").read_text().startswith("Linux ")
    result = load(out / "result.json")
    assert result["status"] == "passed" and result["globals"] == 2
    assert result["versions"] in [["1.99"], ["1.85"]] and result["directions"] == ["commit", "rollback"]
    version = result["versions"][0]
    assert env["compiler"].startswith("rustc " + version + ".0 ")
    assert result["controller_platform"] == result["original_java_parser_platform"] == "Windows"
    artifacts = load(out / "artifacts.json")
    for artifact in artifacts.values():
        assert sha(Path(artifact["path"])) == artifact["sha256"]
        assert artifact["compiler_marker"].startswith("rustc version " + version + ".0 ")
        markers = {m.decode() for m in re.findall(rb"rustc version[^\x00\n]*", Path(artifact["path"]).read_bytes())}
        assert markers == {artifact["compiler_marker"]}
    if version == "1.85":
        component = load(out / "stdlib-component.json")
        assert component["manifest_sha256"] == "009e8b5ff43f12bf644b5e5b9fd89f96453072062a450c623882f64e85405da5"
        assert component["component_sha256"] == "285e105d25ebdf501341238d4c0594ecdda50ec9078f45095f793a736b1f1ac2"
        assert component["compiler_version"].startswith("1.85.0 (4d91de4e4")
        sysroot = Path(component["sysroot"])
        assert sysroot.drive.upper() in {"D:", "E:"}
        assert component["files"] == {str(p.relative_to(sysroot)).replace("\\", "/"): sha(p) for p in sysroot.rglob("*") if p.is_file()}
    rows = [json.loads(line) for line in (out / "build.jsonl").read_text(encoding="utf-8-sig").splitlines() if line.startswith("{")]
    split = next(i for i, r in enumerate(rows) if r.get("reason") == "build-finished")
    db, = [r for r in rows[:split] if r.get("reason") == "compiler-artifact" and r["target"]["name"] == "seata_db_mysql"]
    assert "experimental_changed_commit" not in db["features"]
    assert any(r.get("reason") == "compiler-artifact" and r["target"]["name"] == "seata_db_mysql" and
               "experimental_changed_commit" in r["features"] for r in rows[split:])
    tc = load(out / "tc-runtime.json")
    assert tc["Image"] == env["images"]["jre"]
    assert tc["State"]["Running"] and tc["State"]["Pid"] > 0
    assert tc["Config"]["Entrypoint"] == ["java"]
    assert "/runtime/seata-server.jar" in tc["Config"]["Cmd"]
    runtime, = [m for m in tc["Mounts"] if m["Destination"] == "/runtime"]
    assert sha(Path(runtime["Source"]) / "seata-server.jar") == env["tc_sha256"]
    dependencies = load(out / "dependencies.json")
    for row in dependencies:
        assert sha(Path(row["path"])) == row["sha256"]
    driver, = [r for r in dependencies if Path(r["path"]).name == "mysql-connector-java-8.0.27.jar"]
    assert sha(Path(runtime["Source"]) / "mysql-driver.jar") == driver["sha256"]
    commands = {r["label"]: r for r in load(out / "commands.json")}
    observations = load(out / "observations.json")
    assert len(observations) == 2 and {r["direction"] for r in observations} == {"commit", "rollback"}
    counts = []
    for observation in observations:
        direction = observation["direction"]
        folder = out / direction
        phase = load(folder / "phase-held.json")
        assert phase == observation["phase"]
        xid, branch = phase["xid"], phase["branch_id"]
        original = (folder / "original.undo.json").read_bytes()
        digest = hashlib.sha256(original).hexdigest()
        assert digest == phase["checksum"]
        altered = (folder / "tampered-undo.bin").read_bytes()
        assert altered == original + b" " and json.loads(altered) == json.loads(original)
        assert load(folder / "tampered.json")["sha256"] == hashlib.sha256(altered).hexdigest()
        assert load(folder / "restored.json")["sha256"] == digest
        assert observation["held"] == ["0", "0", "0", "1", digest.upper()]
        assert observation["rejected"][1:] == observation["held"][1:]
        expected = ["1", "0", "1", "1"] if direction == "commit" else ["2", "1", "0", "1"]
        assert observation["final"] == expected + [digest.upper()]
        assert (out / (direction + "-held-business.stdout")).read_text().strip() == "11"
        assert (out / (direction + "-rejected-business.stdout")).read_text().strip() == "11"
        assert (out / (direction + "-final-business.stdout")).read_text().strip() == ("11" if direction == "commit" else "10")
        assert observation["final_counts"] == "0\t0\t0\t0"
        tc_rows = [line.split("\t") for line in (out / (direction + "-held-tc.stdout")).read_text().splitlines()]
        assert tc_rows == [[xid, str(branch), phase["resource"], "2"], [xid, str(branch), "rm_host_records", "1"]]
        assert load(folder / "pending-reopened.json") == dict(xid=xid, branch_id=branch, state="Pending", pending=1)
        assert load(folder / "completed-reopened.json") == dict(xid=xid, branch_id=branch, state="Completed", pending=0, completed=1)
        pending = (folder / "pending-journal.bin").read_bytes()
        completed = (folder / "branches.log").read_bytes()
        assert pending.startswith(b"SRMJNL01") and len(pending) > 8
        assert completed.startswith(pending) and len(completed) > len(pending)
        first = load(folder / "one-running.json")
        second = load(folder / "two-running.json")
        assert first == observation["first"] and second == observation["second"]
        assert first["State"]["Pid"] != second["State"]["Pid"]
        for generation, state in [("one", first), ("two", second)]:
            assert state["State"]["Running"] and state["State"]["Pid"] > 0
            assert state["Image"] == env["images"]["ubuntu"]
            assert state["Config"]["Entrypoint"] == ["/b/" + Path(artifacts["seata-mysql-rm-host"]["path"]).name]
            assert not any("stdin-shutdown" in arg for arg in state["Config"]["Cmd"])
            mounts = {m["Destination"]: m for m in state["Mounts"]}
            runtime_source=mounts["/runtime"]["Source"].replace("\\", "/").upper()
            if (out/"sdk-deployment.json").is_file():
                assert runtime_source==("E:/codex-builds/linux-rm-host-"+out.name+"/runtime").upper()
            else:
                assert runtime_source in {
                    (drive + ":/codex-builds/linux-rm-host-" + out.name + "/runtime").upper()
                    for drive in ["D", "E"]
                }
            assert mounts["/runtime"]["RW"] == (not result.get("isolated_host", False)) and not mounts["/b"]["RW"]
            started = load(folder / (generation + "-started.json"))
            assert started["pid"] == 1 and started["event"] == "started"
            sockets = (out / (direction + "-" + generation + "-linux-sockets.stdout")).read_text()
            expected_comm=Path(artifacts["seata-mysql-rm-host"]["path"]).name[:15]
            process_stat=re.match(r"^1 \(([^)]+)\) [A-Z] ",sockets.splitlines()[0])
            assert "socket:[" in sockets and process_stat and process_stat[1]==expected_comm
        killed = load(folder / "killed.json")
        assert killed["kernel_pid"] == first["State"]["Pid"]
        assert killed["state"]["Id"] == first["Id"]
        assert killed["state"]["State"]["ExitCode"] == 137 and not killed["state"]["State"]["OOMKilled"]
        assert not killed["state"]["State"]["Running"]
        assert commands[direction + "-sigkill"]["argv"] == ["docker", "kill", "--signal", "SIGKILL", first["Name"].lstrip("/")]
        assert commands[direction + "-sigkill"]["exit_code"] == 0
        stopped = load(folder / "stopped.json")
        assert stopped["Id"] == second["Id"] and stopped["State"]["ExitCode"] == 0
        assert not stopped["State"]["Running"] and stopped["RestartCount"] == 0
        assert commands[direction + "-sigterm"]["argv"] == ["docker", "kill", "--signal", "SIGTERM", second["Name"].lstrip("/")]
        assert commands[direction + "-sigterm"]["exit_code"] == 0
        assert (out / (direction + "-listener-closed.stdout")).read_text().strip() == "closed"
        stopped_event = json.loads((out / (direction + "-second-logs.stdout")).read_bytes().splitlines()[-1])
        if result.get("structured_logs"):
            report = stopped_event.pop("structured_logs")
            assert report["written_records"] == report["synchronized_records"] and report["sync_operations"] > 0
        assert stopped_event == dict(schema_version=1, event="stopped", clean=True)
        assert "1 passed; 0 failed" in (out / (direction + "-producer-logs.stdout")).read_text()
        for name in ["end-started.json", "end-result.json"]:
            end = load(folder / name)
            assert end["xid"] == xid and end["attempts"] == 1
        events = load(folder / "proxy-events.json")
        frames = [wire.decode(r) for r in events if r["event"] == "wire"]
        begin = [f for f in frames if f["code"] == 1]
        ends = [f for f in frames if f["code"] in [7, 9]]
        registered = [f for f in frames if f["code"] == 11]
        assert len(begin) == len(ends) == len(registered) == 1
        assert ends[0]["code"] == (7 if direction == "commit" else 9) and ends[0]["xid"] == xid
        assert registered[0]["xid"] == xid and registered[0]["resource"] == phase["resource"]
        assert registered[0]["lock_key"] == phase["lock"] == "rm_host_records:1"
        ack, = [f for f in frames if f["code"] == 12 and f["connection"] == registered[0]["connection"] and f["id"] == registered[0]["id"]]
        assert ack["result"] == 1 and ack["branch_id"] == branch
        rm = [f for f in frames if f["code"] == 103]
        registrations = 4 if result.get("log_capacity_probe") or result.get("startup_io_probe") else 3
        assert len(rm) == registrations and len({f["connection"] for f in rm}) == registrations
        for request in rm:
            response, = [f for f in frames if f["code"] == 104 and (f["connection"], f["id"]) == (request["connection"], request["id"])]
            assert response["identified"] and request["resource"] == phase["resource"]
        callbacks = [f for f in frames if f["code"] in [3, 5]]
        assert callbacks and all(f["xid"] == xid and f["branch_id"] == branch and f["resource"] == phase["resource"] and
                                  f["code"] == (3 if direction == "commit" else 5) for f in callbacks)
        assert any(f["connection"] == rm[1]["connection"] and f["sequence"] < killed["proxy_sequence"] for f in callbacks)
        replies = [f for f in frames if f["code"] == (4 if direction == "commit" else 6) and f["connection"] == rm[-1]["connection"]]
        failure, success = (6, 5) if direction == "commit" else (9, 8)
        failed = [f for f in replies if f["status"] == failure]
        succeeded = [f for f in replies if f["status"] == success]
        assert failed and succeeded and failed[0]["sequence"] < succeeded[0]["sequence"]
        assert all(f["xid"] == xid and f["branch_id"] == branch for f in replies)
        assert all(sum((c["connection"], c["id"]) == (f["connection"], f["id"]) for c in callbacks) == 1 for f in replies)
        report, = [f for f in frames if f["code"] == 13]
        assert report["xid"] == xid and report["branch_id"] == branch and report["status"] == 2
        counts.append(dict(direction=direction, callback_failures=len(failed), callback_successes=len(succeeded)))
    oracle = load(out / "java-oracle.json")
    assert len(oracle["cases"]) == 2
    assert {c["xid"] for c in oracle["cases"]} == {r["phase"]["xid"] for r in observations}
    def normalize(value):
        if isinstance(value, dict):
            return {key: normalize(item) for key, item in value.items() if key != "@class"}
        if isinstance(value, list):
            if len(value) == 2 and isinstance(value[0], str) and value[0].startswith("java.util.") and isinstance(value[1], list):
                return normalize(value[1])
            return [normalize(item) for item in value]
        return value
    for case in oracle["cases"]:
        assert case["logs"] == 1
        path = out / case["path"]
        assert normalize(load(path)) == normalize(load(path.with_name(path.name + ".java.json")))
    assert len(load(out / "cleanup.json")["removed"]) == (15 if result.get("tc_mtls") else 8) + (2 if result.get("log_capacity_probe") or result.get("startup_io_probe") else 0) + (1 if result.get("startup_control_tests") else 0)
    return dict(status="passed", linux_rust=version, original_tc_globals=2,
                directions=counts, sigkill_exits=2, clean_sigterm_exits=2,
                original_java_undo_cases=2, catalog_sha256=sha(out / "catalog.json"))


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve()), indent=2))
