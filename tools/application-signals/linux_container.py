"""Cross-build with an existing GNU target, then exercise real Linux processes.

No toolchain, target, image or OS package is installed by this runner.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
TARGET = "x86_64-unknown-linux-gnu"
TEST = "real_os_signal_drains_native_tm_scope"
LABEL = "seata.linux-validation"


def save(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def invoke(command, *, env=None, timeout=180):
    return subprocess.run(command, cwd=ROOT, env=env, check=True, capture_output=True,
                          text=True, encoding="utf-8", timeout=timeout).stdout


def inspect(name: str) -> dict:
    return json.loads(invoke(["docker", "inspect", name]))[0]


def assert_live(name: str, token: str, image: str) -> dict:
    value = inspect(name)
    assert value["Config"]["Labels"][LABEL] == token
    assert value["Image"] == image
    assert value["State"]["Running"] and value["State"]["Pid"] > 0
    return value


def wait_file(name: str, token: str, image: str, path: Path) -> dict:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass
        assert_live(name, token, image)
        time.sleep(0.05)
    raise TimeoutError(f"{name}: missing {path.name}")


def build(args, folder: Path, env: dict, extra: list[str]) -> list[dict]:
    command = ["cargo", f"+{args.toolchain}", "test", "--offline", "--locked",
               "--target", TARGET, "--no-run", "--message-format=json", *extra]
    with (folder / "build.jsonl").open("wb") as out, (folder / "build.log").open("wb") as err:
        subprocess.run(command, cwd=ROOT, env=env, stdout=out, stderr=err,
                       check=True, timeout=600)
    rows = [json.loads(line) for line in (folder / "build.jsonl").read_text(encoding="utf-8").splitlines()]
    result = []
    for row in rows:
        if row.get("reason") != "compiler-artifact" or not row.get("executable"):
            continue
        source = Path(row["executable"])
        header = source.read_bytes()[:20]
        assert header[:6] == b"\x7fELF\x02\x01" and header[18:20] == b"\x3e\x00"
        result.append(dict(name=row["target"]["name"], executable=str(source),
                           manifest_dir=str(Path(row["manifest_path"]).parent),
                           sha256=sha(source), features=row["features"]))
    assert result, "no Linux test ELF produced"
    save(folder / "build-command.json", command)
    save(folder / "artifacts.json", result)
    return result


def run_signal(binary: dict, event: str, args, folder: Path, token: str) -> dict:
    folder.mkdir()
    name = f"seata-linux-{token}-{event}"
    source = Path(binary["executable"])
    command = ["docker", "create", "--pull=never", "--name", name,
               "--label", f"{LABEL}={token}", "--network", "none",
               "--mount", f"type=bind,source={source.parent},target=/bin-tests,readonly",
               "--mount", f"type=bind,source={folder},target=/out",
               "--env", "SEATA_SIGNAL_OUT=/out", "--env", f"SEATA_EXPECTED_SIGNAL={event}",
               "--entrypoint", f"/bin-tests/{source.name}", args.image,
               "--exact", TEST, "--ignored", "--nocapture"]
    invoke(command)
    try:
        invoke(["docker", "start", name])
        ready = wait_file(name, token, args.image, folder / "ready.json")
        assert ready == {"pid": 1, "active": 1, "commit_received": True}
        assert not (folder / "received.json").exists()
        signal = {"interrupt": "SIGINT", "terminate": "SIGTERM"}[event]
        observations = []
        for delivery in range(2):
            state = assert_live(name, token, args.image)
            assert not (folder / "completed.json").exists()
            observations.append(dict(delivery=delivery + 1, state=state,
                                     monotonic_ns=time.monotonic_ns()))
            invoke(["docker", "kill", "--signal", signal, name])
            if delivery == 0:
                received = wait_file(name, token, args.image, folder / "received.json")
                assert received == {"signal_matched": True, "admission_closed": True,
                                    "active": 1, "owner_open": True}
        assert_live(name, token, args.image)
        assert not (folder / "completed.json").exists()
        (folder / "release").write_text("release original Commit response\n", encoding="utf-8")
        assert invoke(["docker", "wait", name], timeout=35).strip() == "0"
        completed = json.loads((folder / "completed.json").read_text(encoding="utf-8"))
        assert completed == {"commit_requests": 1, "active": 0, "owner_closed": True,
                             "peer_eof": True, "repeated_signal": True}
        state = inspect(name)
        assert not state["State"]["Running"] and state["State"]["ExitCode"] == 0
        logs = invoke(["docker", "logs", name])
        assert "1 passed; 0 failed" in logs
        (folder / "stdout.log").write_text(logs, encoding="utf-8")
        result = dict(event=event, signal=signal, deliveries=observations, ready=ready,
                      received=received, completed=completed, final_state=state,
                      command=command, binary=binary)
        save(folder / "verified.json", result)
        return result
    finally:
        # Names alone do not authorize cleanup: recheck this run's ownership label.
        state = inspect(name)
        if state["Config"]["Labels"].get(LABEL) == token:
            invoke(["docker", "rm", "-f", name])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--toolchain", default="stable")
    parser.add_argument("--zig", type=Path, required=True)
    parser.add_argument("--image", required=True, help="existing immutable sha256 image ID")
    args = parser.parse_args()
    assert len(args.image) == 71 and args.image.startswith("sha256:")
    assert args.zig.is_file()
    token = uuid.uuid4().hex[:10]
    folder = ROOT / "docs/phase-2/evidence/linux-runtime" / time.strftime("%Y%m%d_%H%M%S_")
    folder = folder.with_name(folder.name + token)
    folder.mkdir(parents=True)
    print(folder, flush=True)
    paths = ["Cargo.toml", "Cargo.lock", "crates/seata_protocol", "crates/seata_transport",
             "crates/seata_tm", "third_party/time", "tests/fixtures/protocol"]
    assert not invoke(["git", "status", "--porcelain", "--", *paths]).strip()
    files = invoke(["git", "ls-files", "--", *paths]).splitlines()
    inputs = {path: sha(ROOT / path) for path in files}
    save(folder / "source-inputs.json", inputs)
    shutil.copyfile(__file__, folder / "runner.py")
    for path in ["crates/seata_tm/tests/application_signals.rs",
                 "crates/seata_tm/src/api/application_signals.rs",
                 "crates/seata_tm/src/model/shutdown_signal_kind.rs"]:
        dest = folder / "source" / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, dest)
    compiler = invoke(["rustc", f"+{args.toolchain}", "-Vv"])
    installed = invoke(["rustup", "target", "list", "--installed", "--toolchain", args.toolchain])
    assert TARGET in installed.splitlines()
    assert json.loads(invoke(["docker", "image", "inspect", args.image]))[0]["Id"] == args.image
    save(folder / "environment.json", dict(compiler=compiler, installed_targets=installed,
         git_head=invoke(["git", "rev-parse", "HEAD"]).strip(), zig_sha256=sha(args.zig),
         zig_version=invoke([str(args.zig), "version"]).strip(),
         image=json.loads(invoke(["docker", "image", "inspect", args.image]))[0],
         linux_kernel=invoke(["docker", "run", "--rm", "--pull=never", "--network", "none",
                              args.image, "uname", "-a"]).strip()))
    helper = Path("D:/Temp") / f"seata-linux-{token}"
    helper.mkdir()
    cc = helper / "cc.py"
    cc.write_text("import subprocess,sys\na=[];skip=False\nfor v in sys.argv[1:]:\n"
                  " if skip:skip=False;continue\n"
                  " if v in ['--target','-target']:skip=True;continue\n"
                  " if v.startswith('--target='):continue\n a.append(v)\n"
                  f"raise SystemExit(subprocess.call([{str(args.zig)!r},'cc','-target',"
                  "'x86_64-linux-gnu.2.31',*a]))\n", encoding="utf-8")
    wrapper = helper / "cc.cmd"
    wrapper.write_text(f'@echo off\n"{sys.executable}" -B "{cc}" %*\n', encoding="utf-8")
    ar = helper / "ar.cmd"
    ar.write_text(f'@echo off\n"{args.zig}" ar %*\n', encoding="utf-8")
    env = dict(os.environ)
    env.update(CARGO_HOME=str(ROOT.parent / ".seata-cargo-cache"),
               CARGO_TARGET_DIR=str(ROOT.parent / ".seata-linux-runtime-target"),
               CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=str(wrapper),
               CC_x86_64_unknown_linux_gnu=str(wrapper), AR_x86_64_unknown_linux_gnu=str(ar),
               ZIG_GLOBAL_CACHE_DIR=str(ROOT.parent / ".seata-node-linux/zig-global"),
               ZIG_LOCAL_CACHE_DIR=str(ROOT.parent / ".seata-node-linux/zig-local"),
               TEMP="D:/Temp", TMP="D:/Temp", CARGO_PROFILE_DEV_DEBUG="0",
               CARGO_PROFILE_TEST_DEBUG="0", CARGO_INCREMENTAL="0", CARGO_BUILD_JOBS="2")
    for path in [cc, wrapper, ar]:
        shutil.copyfile(path, folder / path.name)
    signals = folder / "signal-build"
    signals.mkdir()
    binaries = build(args, signals, env, ["-p", "seata-tm", "--features", "application_signals",
                                        "--test", "application_signals"])
    assert len(binaries) == 1 and binaries[0]["name"] == "application_signals"
    results = [run_signal(binaries[0], event, args, folder / event, token)
               for event in ["interrupt", "terminate"]]
    print("SIGINT and SIGTERM: repeated delivery, original Commit and drain passed", flush=True)
    libs = folder / "library-build"
    libs.mkdir()
    binaries = build(args, libs, env, ["-p", "seata-protocol", "-p", "seata-transport",
                                     "-p", "seata-tm", "--features", "application_signals,tls", "--tests"])
    suites = []
    for binary in binaries:
        path = Path(binary["executable"])
        command = ["docker", "run", "--rm", "--pull=never", "--network", "none",
                   "--mount", f"type=bind,source={path.parent},target=/bin-tests,readonly",
                   "--mount", f"type=bind,source={ROOT},target=/source,readonly",
                   "--workdir", "/tmp", "--entrypoint", "/bin/sh", args.image,
                   "-c", 'ln -s -- "$1" "$2" && shift 2 && exec "$@"', "suite",
                   "/source/" + str(Path(binary["manifest_dir"]).relative_to(ROOT)).replace("\\", "/"),
                   binary["manifest_dir"], f"/bin-tests/{path.name}", "--test-threads=2"]
        logs = invoke(command, timeout=300)
        assert "test result: ok." in logs and "0 failed" in logs
        (folder / f'{binary["name"]}.log').write_text(logs, encoding="utf-8")
        suites.append(dict(binary=binary, command=command, result=logs.split("test result: ")[-1].strip()))
        print(binary["name"], suites[-1]["result"], flush=True)
    assert {"seata_tm", "seata_protocol", "seata_transport"}.issubset({b["name"] for b in binaries})
    assert inputs == {path: sha(ROOT / path) for path in files}, "sources changed during run"
    save(folder / "verified.json", dict(status="passed", signals=results, suites=suites,
         scope="Rust GNU cross-build; Ubuntu container Linux runtime; component peers, not original Java TC"))
    catalog = {str(p.relative_to(folder)).replace("\\", "/"): sha(p)
               for p in sorted(folder.rglob("*")) if p.is_file()}
    save(folder / "catalog.json", catalog)


if __name__ == "__main__":
    main()
