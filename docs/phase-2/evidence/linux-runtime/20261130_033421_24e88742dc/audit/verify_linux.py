"""Independently check the frozen Linux component/signal evidence packet."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def read(folder: Path, name: str):
    return json.loads((folder / name).read_text(encoding="utf-8"))


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(folder: Path) -> dict:
    catalog = read(folder, "catalog.json")
    actual = {str(p.relative_to(folder)).replace("\\", "/"): digest(p)
              for p in folder.rglob("*") if p.is_file() and p.name != "catalog.json"}
    assert catalog == actual, "catalog missing, additional or altered files"
    paths = ["Cargo.toml", "Cargo.lock", "crates/seata_protocol", "crates/seata_transport",
             "crates/seata_tm", "third_party/time", "tests/fixtures/protocol"]
    inventory = subprocess.check_output(["git", "ls-files", "--", *paths], cwd=ROOT,
                                        text=True, encoding="utf-8").splitlines()
    assert read(folder, "source-inputs.json") == {p: digest(ROOT / p) for p in inventory}
    for source in (folder / "source").rglob("*.rs"):
        assert digest(source) == digest(ROOT / source.relative_to(folder / "source"))
    env = read(folder, "environment.json")
    assert digest(folder / "runner.py") == digest(ROOT / "tools/application-signals/linux_container.py")
    assert "x86_64-unknown-linux-gnu" in env["installed_targets"].splitlines()
    assert "host: x86_64-pc-windows-msvc" in env["compiler"]
    assert env["linux_kernel"].startswith("Linux ") and "x86_64" in env["linux_kernel"]
    image = env["image"]["Id"]
    result = read(folder, "verified.json")
    assert result["status"] == "passed"
    assert len(result["signals"]) == 2
    assert {r["event"] for r in result["signals"]} == {"interrupt", "terminate"}
    artifact = read(folder, "signal-build/artifacts.json")
    assert len(artifact) == 1 and artifact[0]["name"] == "application_signals"
    for case in result["signals"]:
        event = case["event"]
        assert case == read(folder / event, "verified.json")
        assert case["binary"] == artifact[0]
        assert case["signal"] == {"interrupt": "SIGINT", "terminate": "SIGTERM"}[event]
        assert case["ready"] == read(folder / event, "ready.json") == {
            "pid": 1, "active": 1, "commit_received": True}
        assert case["received"] == read(folder / event, "received.json") == {
            "signal_matched": True, "admission_closed": True, "active": 1, "owner_open": True}
        assert case["completed"] == read(folder / event, "completed.json") == {
            "commit_requests": 1, "active": 0, "owner_closed": True,
            "peer_eof": True, "repeated_signal": True}
        assert len(case["deliveries"]) == 2
        pids = set()
        for index, delivery in enumerate(case["deliveries"], 1):
            state = delivery["state"]
            assert delivery["delivery"] == index
            assert state["Image"] == image
            assert state["State"]["Running"] and state["State"]["Pid"] > 0
            assert state["Config"]["Entrypoint"] == ["/bin-tests/" + Path(artifact[0]["executable"]).name]
            assert state["HostConfig"]["NetworkMode"] == "none"
            assert len(state["Mounts"]) == 2
            pids.add(state["State"]["Pid"])
        assert len(pids) == 1
        assert case["deliveries"][0]["monotonic_ns"] < case["deliveries"][1]["monotonic_ns"]
        assert case["final_state"]["State"]["ExitCode"] == 0
        assert not case["final_state"]["State"]["Running"]
        assert "1 passed; 0 failed" in (folder / event / "stdout.log").read_text(encoding="utf-8")
    binaries = read(folder, "library-build/artifacts.json")
    build_rows = [json.loads(line) for line in (folder / "library-build/build.jsonl").read_text(
        encoding="utf-8").splitlines()]
    emitted = [row for row in build_rows if row.get("reason") == "compiler-artifact"
               and row.get("executable")]
    assert {(r["target"]["name"], r["executable"]) for r in emitted} == {
        (r["name"], r["executable"]) for r in binaries}
    build_command = read(folder, "library-build/build-command.json")
    assert "--tests" in build_command and "application_signals,tls" in build_command
    assert len(result["suites"]) == len(binaries)
    assert {r["binary"]["name"] for r in result["suites"]} == {r["name"] for r in binaries}
    assert len(binaries) == len({r["name"] for r in binaries})
    assert {"seata_protocol", "seata_transport", "seata_tm", "tls_transport",
            "stop_attestation_tls", "stop_attestation_exchange", "scoped_execution",
            "v1_frames", "payload_golden", "application_signals"}.issubset({r["name"] for r in binaries})
    passed = ignored = 0
    for suite in result["suites"]:
        binary = suite["binary"]
        assert binary in binaries
        logs = (folder / (binary["name"] + ".log")).read_text(encoding="utf-8")
        counts = re.findall(r"test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;", logs)
        # Child-process tests also emit libtest summaries; count only the final parent.
        assert counts
        passed += int(counts[-1][0])
        ignored += int(counts[-1][1])
        assert suite["result"] == logs.split("test result: ")[-1].strip()
        assert image in suite["command"] and "--network" in suite["command"]
    return dict(status="passed", suites=len(binaries), component_passed=passed,
                component_ignored=ignored, externally_signalled_passed=2,
                compiler=env["compiler"].splitlines()[0], image=image,
                catalog_sha256=digest(folder / "catalog.json"))


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve()), ensure_ascii=False, indent=2))
