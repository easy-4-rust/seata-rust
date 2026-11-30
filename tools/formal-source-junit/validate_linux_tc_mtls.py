"""Audit Linux mTLS termination, zero-forward refusals and certificate renewal."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys

import validate_linux_rm_host_database_tls as database
import validate_linux_rm_host_recovery as base


def verify(out):
    summary = base.load(out / "result.json")
    result = database.verify(out) if summary["database_tls"] else base.verify(out)
    assert summary["tc_mtls"] and summary["frame_recorder_platform"] == "Linux"
    commands = base.load(out / "commands.json")
    db_create, = [r for r in commands if r["argv"][:2] == ["docker", "create"] and "MYSQL_DATABASE=admission" in r["argv"]]
    assert "-p" not in db_create["argv"] and "--publish" not in db_create["argv"]
    artifacts = base.load(out / "artifacts.json")
    assert "live_tc_tls_sidecar" in artifacts
    public = out / "tc-certificates"
    pins = {base.sha(public / "client.der"), base.sha(public / "renewed-client.der")}
    assert len(pins) == 2
    unapproved = base.sha(public / "unapproved-client.der")
    assert unapproved not in pins
    total_accepted = total_rejected = 0
    for direction in ["commit", "rollback"]:
        folder = out / direction
        ready = base.load(folder / "tc-tls-ready.json")
        assert ready["pid"] == 1 and ready["backend"] == "127.0.0.1:8091"
        assert ready["tls"] == "TLS1.3" and ready["client_auth_required"]
        assert set(ready["client_pins"]) == pins
        assert ready["root_sha256"] == base.sha(public / "root.der")
        assert ready["server_sha256"] == base.sha(public / "server.der")
        state = base.load(folder / "tc-tls-running.json")
        assert state["Image"] == base.load(out / "environment.json")["images"]["ubuntu"]
        assert state["State"]["Running"] and state["State"]["Pid"] > 0
        assert state["Config"]["Entrypoint"] == ["/b/" + Path(artifacts["live_tc_tls_sidecar"]["path"]).name]
        runtime, = [m for m in state["Mounts"] if m["Destination"] == "/runtime"]
        material = Path(runtime["Source"]) / "tc-tls"
        for name in ["root.der", "server.der", "client.der", "renewed-client.der", "unapproved-client.der", "peer-trust-binding.bin"]:
            assert base.sha(material / name) == base.sha(public / name)
        assert base.load(folder / "producer-tls.json")["peer_trust_binding"] == (public / "peer-trust-binding.bin").read_bytes().hex()
        for generation, leaf in [("one", "client"), ("two", "renewed-client")]:
            config = base.load(folder / (generation + "-host.json"))
            assert config["tc_tls"] == dict(server_name="seata.example.test", roots_der=["/runtime/tc-tls/root.der"],
                certificate_chain_der=[f"/runtime/tc-tls/{leaf}.der"], private_key_der=f"/runtime/tc-tls/{leaf}.key.der")
        client = base.load(folder / "client.json")
        assert client["transport"] == "mutual_tls" and client["network"]["endpoint"] == ready["address"]
        events = base.load(folder / "proxy-events.json")
        assert [e["sequence"] for e in events] == list(range(1, len(events) + 1))
        assert events[-1]["event"] == "stopped" and events[-1]["active_handlers"] == 0
        connected = {r["connection"]: r for r in events if r["event"] == "connected"}
        closed = {r["connection"]: r for r in events if r["event"] == "closed"}
        rejected = [r for r in events if r["event"] in ["handshake_rejected", "identity_rejected"]]
        assert set(connected) == set(closed)
        assert not (set(connected) & {r["connection"] for r in rejected})
        for connection, handshake in connected.items():
            assert handshake["tls"] == "TLS1.3" and handshake["cipher"].startswith("TLS13_")
            assert handshake["peer_sha256"] in pins
            native = [r for r in events if r["event"] == "wire" and r["connection"] == connection]
            assert native and all(handshake["sequence"] < r["sequence"] < closed[connection]["sequence"] for r in native)
            for wire_direction, counter in [("sdk-to-tc", "upstream_bytes"), ("tc-to-sdk", "downstream_bytes")]:
                assert closed[connection][counter] == sum(len(bytes.fromhex(r["frame_hex"])) for r in native if r["direction"] == wire_direction)
                assert closed[connection][counter] > 0
        frames = [base.wire.decode(r) for r in events if r["event"] == "wire"]
        rm = [r for r in frames if r["code"] == 103]
        expected_pins = [base.sha(public / "client.der"), base.sha(public / "client.der")]
        if summary.get("log_capacity_probe"):
            expected_pins.append(base.sha(public / "client.der"))
        expected_pins.append(base.sha(public / "renewed-client.der"))
        assert len(rm) == len(expected_pins)
        assert [connected[r["connection"]]["peer_sha256"] for r in rm] == expected_pins
        assert all(r["native_bytes_forwarded"] == 0 for r in rejected)
        proxy = base.load(folder / "proxy-result.json")
        assert proxy["platform"] == "Linux" and proxy["backend"] == "127.0.0.1:8091"
        total_accepted += len(connected)
        total_rejected += len(rejected)
    for scenario in ["wrong_san", "wrong_root", "wrong_client", "unapproved_client", "anonymous"]:
        refusal = base.load(out / "commit/tc-refusals" / scenario / "verified.json")
        assert refusal["status"] == "passed" and refusal["native_bytes_forwarded"] == 0
        assert refusal["scenario"] == scenario and refusal["events"]
        original_events = base.load(out / "commit/proxy-events.json")
        assert all(event in original_events for event in refusal["events"])
        assert all(r["event"] in ["handshake_rejected", "identity_rejected"] and r["native_bytes_forwarded"] == 0 for r in refusal["events"])
        if scenario == "unapproved_client":
            assert any(r["event"] == "identity_rejected" and r["peer_sha256"] == unapproved for r in refusal["events"])
        if scenario == "anonymous":
            assert any(r.get("reason") == "missing_client_cert" for r in refusal["events"])
        if scenario != "anonymous":
            error = base.load(out / ("tc-" + scenario + "-logs.stderr"))
            assert error["stage"] == "client_start" and error["exit_code"] == 1
            assert not any(error[key] for key in ["client_cleanup_failed", "database_cleanup_failed", "metrics_cleanup_failed"])
    windows_counts = {}
    for version in ["1.99.0", "1.85.0"]:
        logs = (out / f"windows-{version}-tests.log").read_text(encoding="utf-8-sig")
        counts = sorted(re.findall(r"test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;", logs))
        # 保留旧整合测试包，同时识别已拆分的当前宿主测试；不能把旧数量写成新运行结果。
        current = [("3", "0"), ("0", "0"), ("6", "0"), ("1", "1"),
                   ("0", "0"), ("0", "1"), ("0", "0")]
        assert counts in [[("0", "2"), ("9", "3")], sorted(current), sorted(current+[("1", "0")])]
        assert "test result: FAILED" not in logs
        windows_counts[version] = dict(passed=sum(int(p) for p, _ in counts),
                                      ignored=sum(int(i) for _, i in counts))
        assert "Finished" in (out / f"windows-{version}-clippy.stderr.log").read_text(encoding="utf-8-sig")
    assert not [p for p in out.rglob("*") if p.is_file() and (".key." in p.name or p.suffix in [".p12", ".pem"])]
    result.update(tc_mtls="Linux TLS1.3 required client identity", certificate_renewal=True,
                  authenticated_sessions=total_accepted, rejected_connections=total_rejected,
                  tc_real_refusal_scenarios=5, windows_tests=windows_counts)
    return result


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve()), indent=2))
