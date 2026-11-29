"""Extend the original Linux recovery audit with actual MySQL TLS boundaries."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import validate_linux_rm_host_recovery as base


def verify(out):
    result = base.verify(out)
    summary = base.load(out / "result.json")
    assert summary["database_tls"] is True
    commands_list = base.load(out / "commands.json")
    commands = {r["label"]: r for r in commands_list}
    create_db, = [r for r in commands_list if r["argv"][:2] == ["docker", "create"] and
                   "--require-secure-transport=ON" in r["argv"]]
    assert "--tls-version=TLSv1.3" in create_db["argv"]
    assert "--ssl-ca=/seata-tls/ca.pem" in create_db["argv"]
    assert "--ssl-cert=/seata-tls/server.pem" in create_db["argv"]
    assert "--ssl-key=/seata-tls/server.key.pem" in create_db["argv"]
    assert (out / "mysql-tls-policy.stdout").read_text().splitlines() == [
        "1\tTLSv1.3", "host_tls_one\tX509", "host_tls_two\tX509"]
    procedure = (out / "mysql-tls-observer.stdout").read_text()
    assert "CONNECTION_ID()" in procedure.upper() and "performance_schema.session_status" in procedure
    assert "Ssl_version" in procedure and "Ssl_cipher" in procedure and "DEFINER" in procedure.upper()
    jdbc = (out / "application.yml").read_text()
    assert "sslMode=VERIFY_IDENTITY" in jdbc and "useSSL=false" not in jdbc
    assert "trustCertificateKeyStoreUrl=file:/runtime/mysql-tls/trust.p12" in jdbc
    tc = base.load(out / "tc-runtime.json")
    runtime, = [m for m in tc["Mounts"] if m["Destination"] == "/runtime"]
    assert base.sha(Path(runtime["Source"]) / "application.yml") == base.sha(out / "application.yml")
    material = Path(runtime["Source"]) / "mysql-tls"
    certificates = list((out / "mysql-certificates").glob("*.der"))
    assert len(certificates) == 8
    for certificate in certificates:
        assert ".key." not in certificate.name
        assert base.sha(certificate) == base.sha(material / certificate.name)
    assert base.sha(out / "mysql-certificates/ca.der") != base.sha(out / "mysql-certificates/other-ca.der")
    assert not [p for p in out.rglob("*") if p.is_file() and (".key." in p.name or p.suffix in [".p12", ".pem"])]
    scenarios = ["wrong_root", "wrong_san", "missing_client", "wrong_client", "wrong_password"]
    expected_error = dict(client_cleanup_failed=False, database_cleanup_failed=False, event="error", exit_code=1,
                          metrics_cleanup_failed=False, schema_version=1, stage="database_connect")
    for scenario in scenarios:
        folder = out / "mysql-refusals" / scenario
        refusal = base.load(folder / "verified.json")
        assert refusal["status"] == "passed" and refusal["scenario"] == scenario and refusal["tc_contacted"] is False
        assert refusal["error"] == expected_error
        assert (out / (scenario + "-logs.stdout")).read_bytes() == b""
        assert base.load(out / (scenario + "-logs.stderr")) == expected_error
        state = refusal["final"]
        settings = base.load(folder / "host.json")
        assert settings["database"]["user"] == "host_tls_one"
        expected_tls = dict(mode="verify_identity", ca_pem="/runtime/mysql-tls/ca.pem",
            client_certificate_pem="/runtime/mysql-tls/client.pem", client_private_key_pem="/runtime/mysql-tls/client.key.pem")
        if scenario == "wrong_root":
            expected_tls["ca_pem"] = "/runtime/mysql-tls/other-ca.pem"
        if scenario == "missing_client":
            expected_tls.pop("client_certificate_pem")
            expected_tls.pop("client_private_key_pem")
        if scenario == "wrong_client":
            expected_tls.update(client_certificate_pem="/runtime/mysql-tls/other-client.pem", client_private_key_pem="/runtime/mysql-tls/other-client.key.pem")
        assert settings["database"]["tls"] == expected_tls
        environment = dict(value.split("=", 1) for value in state["Config"]["Env"])
        assert environment["SEATA_HOST_PASSWORD"] == ("wrong-host-fixture-password" if scenario == "wrong_password" else "seata-mysql-fixture-only")
        assert state["State"]["ExitCode"] == 1 and not state["State"]["Running"]
        assert state["Image"] == base.load(out / "environment.json")["images"]["ubuntu"]
        assert state["Config"]["Entrypoint"] == ["/b/" + Path(base.load(out / "artifacts.json")["seata-mysql-rm-host"]["path"]).name]
        assert commands[scenario + "-remove"]["exit_code"] == 0
    known = {"host_tls_one": set(), "host_tls_two": set()}
    for direction in ["commit", "rollback"]:
        for generation, user in [("one", "host_tls_one"), ("two", "host_tls_two")]:
            config = base.load(out / direction / (generation + "-host.json"))
            assert config == base.load(Path(runtime["Source"]) / direction / (generation + "-host.json"))
            assert config["database"]["host"] == "127.0.0.1" and config["database"]["port"] == 3306
            assert config["database"]["user"] == user
            assert config["database"]["tls"] == dict(mode="verify_identity", ca_pem="/runtime/mysql-tls/ca.pem",
                client_certificate_pem="/runtime/mysql-tls/client.pem", client_private_key_pem="/runtime/mysql-tls/client.key.pem")
            rows = [line.split("\t") for line in (out / f"{direction}-{generation}-mysql-sessions.stdout").read_text().splitlines()]
            assert rows
            ids = set()
            for fields in rows:
                assert len(fields) == 4 and fields[1:3] == [user, "TLSv1.3"] and fields[3] not in ["", "NULL"]
                ids.add(int(fields[0]))
            assert all(i > 0 for i in ids) and ids - known[user], "only historical sessions observed"
            known[user] = ids
            assert (out / f"{direction}-{generation}-mysql-closed.stdout").read_bytes() == b""
            assert commands[f"{direction}-{generation}-mysql-closed"]["exit_code"] == 0
    assert not (known["host_tls_one"] & known["host_tls_two"])
    result.update(database_tls="TLSv1.3/VERIFY_IDENTITY", runtime_host_accounts=2,
                  real_refusals=5, observed_host_sessions={k: len(v) for k, v in known.items()},
                  private_material_only_in_D=True)
    return result


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve()), indent=2))
