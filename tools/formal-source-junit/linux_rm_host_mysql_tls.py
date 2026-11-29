"""Actual Linux host TLS refusals and per-session MySQL observations."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import socket
import ssl
import time


class LinuxMySqlTls:
    def __init__(self, root, work, out, command, prior, token, ubuntu):
        self.root, self.work, self.out = root, work, out
        self.command, self.prior = command, prior
        self.token, self.ubuntu = token, ubuntu
        self.material = work / "runtime/mysql-tls"

    def prepare(self):
        env = dict(CARGO_HOME=str(self.root.parent / ".seata-cargo-cache"),
                   CARGO_TARGET_DIR=str(self.root.parent / ".seata-target-nodebug"),
                   TEMP="D:/Temp", TMP="D:/Temp", CARGO_PROFILE_TEST_DEBUG="0", CARGO_INCREMENTAL="0",
                   SEATA_TRANSPORT_TLS_MATERIAL=str(self.material))
        self.command("generate-mysql-pki", ["cargo", "+1.99.0", "test", "--offline", "--locked",
            "-p", "seata-transport", "--features", "tls", "--test", "tls_transport",
            "export_mysql_host_tls_material", "--", "--ignored", "--exact"], extra_env=env)
        for path in self.material.glob("*.der"):
            if ".key." in path.name:
                text = base64.b64encode(path.read_bytes()).decode()
                pem = "-----BEGIN PRIVATE KEY-----\n" + "\n".join(text[i:i + 64] for i in range(0, len(text), 64)) + "\n-----END PRIVATE KEY-----\n"
            else:
                pem = ssl.DER_cert_to_PEM_cert(path.read_bytes())
                dest = self.out / "mysql-certificates" / path.name
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(path.read_bytes())
            path.with_suffix(".pem").write_text(pem, encoding="ascii")
        self.command("mysql-java-truststore", [self.prior.reg.JAVA.with_name("keytool.exe"), "-importcert", "-noprompt",
            "-alias", "mysql-linux-fixture", "-file", self.material / "ca.pem", "-keystore", self.material / "trust.p12",
            "-storetype", "PKCS12", "-storepass", self.prior.PASSWORD])

    def mount(self):
        return ["--mount", f"type=bind,source={self.material},target=/seata-tls,readonly"]

    def server_options(self):
        return ["--ssl-ca=/seata-tls/ca.pem", "--ssl-cert=/seata-tls/server.pem", "--ssl-key=/seata-tls/server.key.pem",
                "--require-secure-transport=ON", "--tls-version=TLSv1.3"]

    def settings(self):
        return dict(mode="verify_identity", ca_pem="/runtime/mysql-tls/ca.pem",
                    client_certificate_pem="/runtime/mysql-tls/client.pem",
                    client_private_key_pem="/runtime/mysql-tls/client.key.pem")

    def configure(self, sql):
        statements = [
            "CREATE TABLE admission.host_tls_sessions(id BIGINT UNSIGNED PRIMARY KEY,account VARCHAR(64),tls VARCHAR(32),cipher VARCHAR(128)) ENGINE=InnoDB",
            "CREATE PROCEDURE admission.host_tls_observe() SQL SECURITY DEFINER INSERT INTO admission.host_tls_sessions SELECT CONNECTION_ID(),SUBSTRING_INDEX(USER(),'@',1),(SELECT VARIABLE_VALUE FROM performance_schema.session_status WHERE VARIABLE_NAME='Ssl_version'),(SELECT VARIABLE_VALUE FROM performance_schema.session_status WHERE VARIABLE_NAME='Ssl_cipher')",
            "SET GLOBAL init_connect='CALL admission.host_tls_observe()'",
        ]
        for user in ["host_tls_one", "host_tls_two"]:
            statements += [f"CREATE USER '{user}'@'%' IDENTIFIED BY '{self.prior.PASSWORD}' REQUIRE X509",
                           f"GRANT ALL PRIVILEGES ON admission.* TO '{user}'@'%'", f"GRANT PROCESS ON *.* TO '{user}'@'%'"
            ]
        sql("mysql-host-accounts", ";".join(statements))
        assert sql("mysql-tls-policy", "SELECT @@require_secure_transport,@@tls_version; SELECT user,ssl_type FROM mysql.user WHERE user IN ('host_tls_one','host_tls_two') ORDER BY user").splitlines() == [
            "1\tTLSv1.3", "host_tls_one\tX509", "host_tls_two\tX509"]
        sql("mysql-tls-observer", "SELECT @@init_connect; SHOW CREATE PROCEDURE admission.host_tls_observe")

    def sessions(self, sql, label, user, present=True):
        query = (f"SELECT id,account,tls,cipher FROM admission.host_tls_sessions WHERE account='{user}' ORDER BY id" if present else
                 f"SELECT PROCESSLIST_ID,PROCESSLIST_USER FROM performance_schema.threads WHERE PROCESSLIST_USER='{user}' ORDER BY PROCESSLIST_ID")
        if not present:
            deadline = time.monotonic() + 10
            attempt = 0
            while sql(label + "-attempt-" + str(attempt), query):
                assert time.monotonic() < deadline, "owned MySQL session did not close"
                attempt += 1
                time.sleep(0.1)
        rows = sql(label, query).splitlines()
        assert bool(rows) == present
        if present:
            for row in rows:
                fields = row.split("\t")
                assert len(fields) == 4 and int(fields[0]) > 0 and fields[1:3] == [user, "TLSv1.3"] and fields[3] not in ["", "NULL"]

    def refusals(self, db, sql, host_binary, host_ip):
        for scenario in ["wrong_root", "wrong_san", "missing_client", "wrong_client", "wrong_password"]:
            folder = self.work / "runtime/refusals" / scenario
            folder.mkdir(parents=True)
            evidence = self.out / "mysql-refusals" / scenario
            evidence.mkdir(parents=True)
            name = "linux-mysql-refusal-" + scenario.replace("_", "-") + "-" + self.token.lower()
            client = json.loads((self.root / "crates/seata_client/tests/data/client_config.json").read_bytes())
            client.update(roles="rm", startup_timeout_ms=5000)
            settings = dict(schema_version=1, database=dict(host="127.0.0.1", port=3306, user="host_tls_one", password_env="SEATA_HOST_PASSWORD", database="admission",
                jdbc_profile=1, maximum_connections=2, acquire_timeout_ms=2000, operation_timeout_ms=5000, no_auto_value_on_zero=False,
                tls=self.settings()), journal=dict(path=f"/runtime/refusals/{scenario}/branches.log", max_branches=128, max_file_bytes=8388608, max_record_bytes=65536, max_leases=16),
                metrics=dict(address="127.0.0.1:0", token_env="SEATA_HOST_TOKEN"))
            tls = settings["database"]["tls"]
            if scenario == "wrong_root":
                tls["ca_pem"] = "/runtime/mysql-tls/other-ca.pem"
            if scenario == "missing_client":
                tls.pop("client_certificate_pem")
                tls.pop("client_private_key_pem")
            if scenario == "wrong_client":
                tls.update(client_certificate_pem="/runtime/mysql-tls/other-client.pem", client_private_key_pem="/runtime/mysql-tls/other-client.key.pem")
            if scenario == "wrong_san":
                sql("wrong-san-install", "SET GLOBAL ssl_cert='/seata-tls/wrong-san.pem'; SET GLOBAL ssl_key='/seata-tls/wrong-san.key.pem'; ALTER INSTANCE RELOAD TLS")
            try:
                with socket.socket() as trap:
                    trap.bind(("127.0.0.1", 0))
                    trap.listen(8)
                    trap.settimeout(0.2)
                    client["network"]["endpoint"] = f"{host_ip}:{trap.getsockname()[1]}"
                    for file, content in [("client.json", client), ("host.json", settings)]:
                        (folder / file).write_text(json.dumps(content), encoding="utf-8")
                        (evidence / file).write_text(json.dumps(content, indent=2), encoding="utf-8")
                    self.command(scenario + "-create", ["docker", "create", "--pull=never", "--name", name, "--label", "seata.linux-host=" + self.token,
                        "--network", "container:" + db, "--mount", f"type=bind,source={host_binary.parent},target=/b,readonly",
                        "--mount", f"type=bind,source={self.work / 'runtime'},target=/runtime", "-e", "SEATA_HOST_TOKEN=" + self.prior.TOKEN,
                        "-e", "SEATA_HOST_PASSWORD=" + ("wrong-host-fixture-password" if scenario == "wrong_password" else self.prior.PASSWORD),
                        "--entrypoint", "/b/" + host_binary.name, self.ubuntu, "--client-config", f"/runtime/refusals/{scenario}/client.json",
                        "--host-config", f"/runtime/refusals/{scenario}/host.json"])
                    try:
                        self.command(scenario + "-start", ["docker", "start", name])
                        assert self.command(scenario + "-wait", ["docker", "wait", name], timeout=20).strip() == b"1"
                        self.command(scenario + "-logs", ["docker", "logs", name])
                        stdout = (self.out / (scenario + "-logs.stdout")).read_bytes()
                        stderr = (self.out / (scenario + "-logs.stderr")).read_bytes()
                        assert stdout == b""
                        error = json.loads(stderr)
                        assert error["stage"] == "database_connect" and error["exit_code"] == 1
                        try:
                            connection, _ = trap.accept()
                            connection.close()
                            raise AssertionError("database refusal contacted TC")
                        except socket.timeout:
                            pass
                        state = json.loads(self.command(scenario + "-inspect", ["docker", "inspect", name]))[0]
                        assert state["State"]["ExitCode"] == 1 and not state["State"]["Running"]
                        (evidence / "verified.json").write_text(json.dumps(dict(status="passed", scenario=scenario, error=error,
                            tc_contacted=False, final=state), indent=2), encoding="utf-8")
                    finally:
                        state = json.loads(self.command(scenario + "-cleanup-inspect", ["docker", "inspect", name]))[0]
                        assert state["Config"]["Labels"]["seata.linux-host"] == self.token
                        self.command(scenario + "-remove", ["docker", "rm", "-f", name])
            finally:
                if scenario == "wrong_san":
                    sql("correct-san-restore", "SET GLOBAL ssl_cert='/seata-tls/server.pem'; SET GLOBAL ssl_key='/seata-tls/server.key.pem'; ALTER INSTANCE RELOAD TLS")
