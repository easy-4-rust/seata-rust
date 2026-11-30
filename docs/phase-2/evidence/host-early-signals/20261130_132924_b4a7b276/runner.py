"""Deliver real signals after ProcessControl construction but before first poll."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
IMAGE = "sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b"
TEST = "signal_before_first_wait_is_retained_and_wait_cancellation_is_safe"


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def run(argv):
    return subprocess.run(argv, cwd=ROOT, check=True, capture_output=True, timeout=30).stdout


def inspect(name):
    return json.loads(run(["docker", "inspect", name]))[0]


def main():
    os.environ.update(TEMP="D:/Temp", TMP="D:/Temp", DOCKER_CONFIG="D:/Temp/seata-docker-config")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-json", type=Path, required=True)
    parser.add_argument("--version", choices=["1.99", "1.85"], required=True)
    parser.add_argument("--expect-red", action="store_true")
    args = parser.parse_args()
    token = time.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:8]
    out = ROOT / "docs/phase-2/evidence/host-early-signals" / token
    out.mkdir(parents=True)
    print(out, flush=True)
    shutil.copyfile(__file__, out / "runner.py")
    shutil.copyfile(args.build_json, out / "build.jsonl")
    rows = [json.loads(line) for line in args.build_json.read_text(encoding="utf-8-sig").splitlines() if line.startswith("{")]
    artifact, = [r for r in rows if r.get("executable") and r["target"]["name"] == "process_signals"]
    binary = Path(artifact["executable"])
    raw = binary.read_bytes()
    assert raw[:6] == b"\x7fELF\x02\x01"
    markers = sorted(set(m.decode() for m in re.findall(rb"rustc version[^\x00\n]*", raw)))
    assert len(markers) == 1 and markers[0].startswith("rustc version " + args.version + ".0 ")
    # 后续 Cargo 重编译不能覆盖本次已测 ELF，运行只读挂载这份独立保留副本。
    retained = Path("E:/codex-builds") / ("host-early-signal-binary-" + token)
    retained.mkdir()
    original = binary
    binary = retained / "process_signals"
    shutil.copyfile(original, binary)
    save(out / "artifact.json", dict(path=str(binary), source_binary=str(original), sha256=hashlib.sha256(raw).hexdigest(), version=args.version, compiler_marker=markers[0]))
    for source in ["examples/mysql_rm_host/src/process_control.rs", "examples/mysql_rm_host/tests/process_signals.rs"]:
        dest = out / Path(source).name
        dest.write_bytes((ROOT / source).read_bytes())
    results = []
    for signal in ["SIGINT", "SIGTERM"]:
        folder = out / signal
        folder.mkdir()
        name = "seata-host-early-" + token.lower() + "-" + signal.lower()
        cmd = ["docker", "create", "--pull=never", "--name", name, "--label", "seata.early-signal=" + token,
               "--network", "none", "--mount", f"type=bind,source={binary.parent},target=/b,readonly",
               "--mount", f"type=bind,source={folder},target=/out", "-e", "SEATA_PROCESS_SIGNAL_OUT=/out",
               "--entrypoint", "/b/" + binary.name, IMAGE, "--exact", TEST, "--ignored", "--nocapture"]
        run(cmd)
        try:
            run(["docker", "start", name])
            def wait_file(leaf):
                end = time.monotonic() + 15
                while not (folder / leaf).exists():
                    assert inspect(name)["State"]["Running"], leaf
                    assert time.monotonic() < end, leaf
                    time.sleep(0.05)
            wait_file("ready.json")
            ready = json.loads((folder / "ready.json").read_text())
            assert ready == dict(pid=1, first_wait_polled=False)
            before = inspect(name)
            assert before["Image"] == IMAGE and before["State"]["Running"] and before["State"]["Pid"] > 0
            assert not (folder / "poll").exists() and not (folder / "again").exists()
            run(["docker", "kill", "--signal", signal, name])
            first_delivery_ns = time.monotonic_ns()
            time.sleep(0.2)
            (folder / "poll").write_text("first wait may now be polled\n")
            poll_release_ns = time.monotonic_ns()
            if args.expect_red and signal == "SIGINT":
                code = int(run(["docker", "wait", name]).strip())
                assert code == 101
                result = subprocess.run(["docker", "logs", name], capture_output=True, check=True)
                assert b"signal delivered before first poll must be retained" in result.stderr
            else:
                wait_file("again")
                middle = inspect(name)
                assert middle["State"]["Running"] and middle["State"]["Pid"] == before["State"]["Pid"]
                run(["docker", "kill", "--signal", signal, name])
                code = int(run(["docker", "wait", name]).strip())
                assert code == 0
                assert json.loads((folder / "completed.json").read_text()) == dict(received_before_first_poll=True, cancelled_wait_reused=True)
                result = subprocess.run(["docker", "logs", name], capture_output=True, check=True)
                assert b"1 passed; 0 failed" in result.stdout
            (folder / "stdout.log").write_bytes(result.stdout)
            (folder / "stderr.log").write_bytes(result.stderr)
            final = inspect(name)
            assert not final["State"]["Running"]
            results.append(dict(signal=signal, before=before, final=final, exit_code=code, command=cmd,
                                first_delivery_before_poll=True, first_delivery_ns=first_delivery_ns, poll_release_ns=poll_release_ns,
                                expect_red=args.expect_red and signal == "SIGINT"))
            print(signal, code, flush=True)
        finally:
            state = inspect(name)
            assert state["Config"]["Labels"]["seata.early-signal"] == token
            run(["docker", "rm", "-f", name])
    save(out / "result.json", dict(status="expected_red" if args.expect_red else "passed", version=args.version, cases=results))
    save(out / "catalog.json", {str(p.relative_to(out)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
         for p in sorted(out.rglob("*")) if p.is_file()})


if __name__ == "__main__":
    main()
