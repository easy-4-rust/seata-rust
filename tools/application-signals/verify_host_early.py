"""Verify real pre-poll signals, native compiler identity and the failing old path."""
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
IMAGE = "sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def catalog(folder):
    assert load(folder / "catalog.json") == {str(p.relative_to(folder)).replace("\\", "/"): sha(p)
        for p in folder.rglob("*") if p.is_file() and p.name != "catalog.json"}


def verify(green199, green185, red, windows):
    versions = set()
    for folder in [green199, green185]:
        catalog(folder)
        result = load(folder / "result.json")
        assert result["status"] == "passed"
        version = result["version"]
        versions.add(version)
        artifact = load(folder / "artifact.json")
        assert artifact["version"] == version and artifact["compiler_marker"].startswith("rustc version " + version + ".0 ")
        binary = Path(artifact["path"])
        assert sha(binary) == artifact["sha256"]
        assert {m.decode() for m in re.findall(rb"rustc version[^\x00\n]*", binary.read_bytes())} == {artifact["compiler_marker"]}
        assert sha(folder / "process_control.rs") == sha(ROOT / "examples/mysql_rm_host/src/process_control.rs")
        assert sha(folder / "process_signals.rs") == sha(ROOT / "examples/mysql_rm_host/tests/process_signals.rs")
        assert sha(folder / "runner.py") == sha(ROOT / "tools/application-signals/host_early.py")
        assert len(result["cases"]) == 2 and {c["signal"] for c in result["cases"]} == {"SIGINT", "SIGTERM"}
        for case in result["cases"]:
            signal = case["signal"]
            path = folder / signal
            assert case["first_delivery_before_poll"] and case["first_delivery_ns"] < case["poll_release_ns"]
            assert case["poll_release_ns"] - case["first_delivery_ns"] >= 150_000_000
            assert load(path / "ready.json") == dict(pid=1, first_wait_polled=False)
            assert load(path / "completed.json") == dict(received_before_first_poll=True, cancelled_wait_reused=True)
            assert (path / "again").exists() and (path / "poll").exists()
            assert "1 passed; 0 failed" in (path / "stdout.log").read_text()
            before, final = case["before"], case["final"]
            assert before["Image"] == final["Image"] == IMAGE
            assert before["Id"] == final["Id"]
            assert before["State"]["Running"] and before["State"]["Pid"] > 0
            assert not final["State"]["Running"] and final["State"]["ExitCode"] == case["exit_code"] == 0
            assert not case["expect_red"] and before["HostConfig"]["NetworkMode"] == "none"
    assert versions == {"1.99", "1.85"}
    catalog(red)
    failure = load(red / "result.json")
    assert failure["status"] == "expected_red"
    cases = {c["signal"]: c for c in failure["cases"]}
    assert cases["SIGINT"]["exit_code"] == 101 and cases["SIGTERM"]["exit_code"] == 0
    assert "signal delivered before first poll must be retained" in (red / "SIGINT/stderr.log").read_text()
    assert sha(red / "process_control.rs") != sha(green199 / "process_control.rs")
    for version in ["1.99.0", "1.85.0"]:
        logs = (windows / (version + "-tests.log")).read_text(encoding="utf-8-sig")
        counts = re.findall(r"test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;", logs)
        assert sorted(counts) == sorted([("3", "0"), ("0", "0"), ("5", "0"), ("0", "0")])
        assert "Finished" in (windows / (version + "-clippy.stderr.log")).read_text(encoding="utf-8-sig")
    for version in ["199", "185"]:
        assert "Finished" in (windows / (version + "-linux-clippy.stderr.log")).read_text(encoding="utf-8-sig")
    return dict(status="passed", linux_versions=["1.99", "1.85"], real_signal_cases=4,
                first_poll_and_cancel_reuse=True, old_sigint_failed=True, old_sigterm_control_passed=True,
                windows_host_each_passed=8, linux_strict_clippy_versions=2)


if __name__ == "__main__":
    print(json.dumps(verify(*[Path(arg).resolve() for arg in sys.argv[1:]]), indent=2))
