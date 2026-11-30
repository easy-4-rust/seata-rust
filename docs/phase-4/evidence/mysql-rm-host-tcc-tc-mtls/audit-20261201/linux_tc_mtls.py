"""Owned Linux TLS termination, raw native frames and real peer refusals."""
from __future__ import annotations

import json
from pathlib import Path
import time


class LinuxTcMtls:
    def __init__(self, root, work, out, command, prior, token, ubuntu, artifact):
        self.root, self.work, self.out, self.command = root, work, out, command
        self.prior, self.token, self.ubuntu = prior, token, ubuntu
        self.binary = Path(artifact["path"])
        self.material = work / "runtime/tc-tls"
        self.other = work / "runtime/tc-other"

    def prepare(self):
        for label, target, test in [("renewal", self.material, "export_renewal_tls_material"), ("other", self.other, "export_java_tls_material")]:
            self.command("generate-tc-" + label, ["cargo", "+1.99.0", "test", "--offline", "--locked", "-p", "seata-transport", "--features", "tls",
                "--test", "tls_transport", test, "--", "--exact", "--ignored"], extra_env=dict(
                CARGO_HOME=str(self.root.parent / ".seata-cargo-cache"), CARGO_TARGET_DIR=str(self.root.parent / ".seata-target-nodebug"),
                CARGO_PROFILE_TEST_DEBUG="0", CARGO_INCREMENTAL="0", SEATA_TRANSPORT_TLS_MATERIAL=str(target)))
        public = self.out / "tc-certificates"
        public.mkdir()
        for source, name in [(self.material / n, n) for n in ["root.der", "server.der", "client.der", "renewed-client.der", "unapproved-client.der", "peer-trust-binding.bin"]] + [
                (self.other / "root.der", "other-root.der"), (self.other / "client.der", "other-client.der")]:
            (public / name).write_bytes(source.read_bytes())

    def settings(self, generation):
        client = "renewed-client" if generation == "two" else "client"
        return dict(server_name="seata.example.test", roots_der=["/runtime/tc-tls/root.der"],
                    certificate_chain_der=[f"/runtime/tc-tls/{client}.der"], private_key_der=f"/runtime/tc-tls/{client}.key.der")

    @staticmethod
    def events(case):
        raw = (case / "tc-tls/native-events.jsonl").read_bytes()
        lines = raw.splitlines()
        if raw and not raw.endswith(b"\n"):
            lines = lines[:-1]
        return [json.loads(line) for line in lines]

    def start(self, case, evidence, db, create, live, wait_json):
        (case / "tc-tls").mkdir()
        name = "linux-tc-mtls-" + case.name + "-" + self.token.lower()
        create(name, self.ubuntu, ["--network", "container:" + db,
            "--mount", f"type=bind,source={self.binary.parent},target=/b,readonly",
            "--mount", f"type=bind,source={self.work / 'runtime'},target=/runtime",
            "-e", "SEATA_TLS_MATERIAL=/runtime/tc-tls", "-e", f"SEATA_TLS_OUT=/runtime/{case.name}/tc-tls",
            "-e", "SEATA_TLS_BACKEND=127.0.0.1:8091", "--entrypoint", "/b/" + self.binary.name],
            ["--exact", "owned_tc_tls_sidecar", "--ignored", "--nocapture"])
        ready = wait_json(case / "tc-tls", "ready.json", name)
        assert ready["pid"] == 1 and ready["backend"] == "127.0.0.1:8091" and ready["client_auth_required"]
        (evidence / "tc-tls-ready.json").write_text(json.dumps(ready, indent=2), encoding="utf-8")
        (evidence / "tc-tls-running.json").write_text(json.dumps(live(name), indent=2), encoding="utf-8")
        return name, ready["address"]

    def stop(self, name, case, evidence):
        (case / "tc-tls/stop").write_text("owned normal EOF and worker drain\n")
        assert self.command(case.name + "-tls-exit", ["docker", "wait", name], timeout=40).strip() == b"0"
        self.command(case.name + "-tls-logs", ["docker", "logs", name])
        events = self.events(case)
        assert events[-1]["event"] == "stopped" and events[-1]["active_handlers"] == 0
        (evidence / "proxy-events.json").write_text(json.dumps(events, indent=2), encoding="utf-8")
        (evidence / "proxy-result.json").write_text(json.dumps(dict(connections=events[-1]["connections"], errors=[],
            field_translation=False, fault_injection=False, platform="Linux", backend="127.0.0.1:8091"), indent=2), encoding="utf-8")

    def refusals(self, case, evidence, db, endpoint, settings, client, host_binary, create):
        for scenario in ["wrong_san", "wrong_root", "wrong_client", "unapproved_client", "anonymous"]:
            folder = case / "tc-refusals" / scenario
            folder.mkdir(parents=True)
            target = evidence / "tc-refusals" / scenario
            target.mkdir(parents=True)
            name = "linux-tc-refusal-" + scenario.replace("_", "-") + "-" + self.token.lower()
            before = max([r["sequence"] for r in self.events(case)], default=0)
            if scenario == "anonymous":
                create(name, self.ubuntu, ["--network", "container:" + db, "--mount", f"type=bind,source={self.binary.parent},target=/b,readonly",
                    "--mount", f"type=bind,source={self.work / 'runtime'},target=/runtime", "-e", "SEATA_TLS_MATERIAL=/runtime/tc-tls",
                    "-e", "SEATA_TLS_ENDPOINT=" + endpoint, "--entrypoint", "/b/" + self.binary.name],
                    ["--exact", "anonymous_tls_probe", "--ignored", "--nocapture"])
                expected = 0
            else:
                document = json.loads(json.dumps(client))
                document.update(transport="mutual_tls", startup_timeout_ms=1200)
                document["network"]["endpoint"] = endpoint
                host = json.loads(json.dumps(settings))
                host["journal"]["path"] = f"/runtime/{case.name}/tc-refusals/{scenario}/branches.log"
                host["tc_tls"] = self.settings("one")
                if scenario == "wrong_san":
                    host["tc_tls"]["server_name"] = "wrong.example.test"
                if scenario == "wrong_root":
                    host["tc_tls"]["roots_der"] = ["/runtime/tc-other/root.der"]
                if scenario == "wrong_client":
                    host["tc_tls"].update(certificate_chain_der=["/runtime/tc-other/client.der"], private_key_der="/runtime/tc-other/client.key.der")
                if scenario == "unapproved_client":
                    host["tc_tls"].update(certificate_chain_der=["/runtime/tc-tls/unapproved-client.der"], private_key_der="/runtime/tc-tls/unapproved-client.key.der")
                for file, data in [("client.json", document), ("host.json", host)]:
                    (folder / file).write_text(json.dumps(data), encoding="utf-8")
                    (target / file).write_text(json.dumps(data, indent=2), encoding="utf-8")
                create(name, self.ubuntu, ["--network", "container:" + db, "--mount", f"type=bind,source={host_binary.parent},target=/b,readonly",
                    "--mount", f"type=bind,source={self.work / 'runtime'},target=/runtime", "-e", "SEATA_HOST_PASSWORD=" + self.prior.PASSWORD,
                    "-e", "SEATA_HOST_TOKEN=" + self.prior.TOKEN, "--entrypoint", "/b/" + host_binary.name],
                    ["--client-config", f"/runtime/{case.name}/tc-refusals/{scenario}/client.json", "--host-config", f"/runtime/{case.name}/tc-refusals/{scenario}/host.json"])
                expected = 1
            assert self.command("tc-" + scenario + "-exit", ["docker", "wait", name], timeout=20).strip() == str(expected).encode()
            self.command("tc-" + scenario + "-logs", ["docker", "logs", name])
            if scenario != "anonymous":
                error = json.loads((self.out / ("tc-" + scenario + "-logs.stderr")).read_bytes())
                assert error["stage"] == "client_start" and error["exit_code"] == 1
                assert (self.out / ("tc-" + scenario + "-logs.stdout")).read_bytes() == b""
            deadline = time.monotonic() + 6
            while True:
                events = [r for r in self.events(case) if r["sequence"] > before]
                if any(r["event"] in ["handshake_rejected", "identity_rejected"] for r in events):
                    break
                assert time.monotonic() < deadline
                time.sleep(0.05)
            assert not [r for r in events if r["event"] in ["connected", "wire"]]
            assert all(r.get("native_bytes_forwarded", 0) == 0 for r in events)
            (target / "verified.json").write_text(json.dumps(dict(status="passed", scenario=scenario, events=events,
                native_bytes_forwarded=0), indent=2), encoding="utf-8")
