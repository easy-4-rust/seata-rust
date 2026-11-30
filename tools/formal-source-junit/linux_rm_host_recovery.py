"""Actual GNU host SIGKILL/restart with original Java TC, rbatis and MySQL."""
from __future__ import annotations

import argparse
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time
import uuid

import native_rm_host_recovery as prior

ROOT = prior.ROOT
MYSQL = prior.IMAGE
UBUNTU = "sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b"
JRE = "sha256:541b08fc7f494edf14e436ff6bfb55767e4a115c87bfc547b8c5de957b58737f"
TOKEN = prior.TOKEN


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-json", type=Path, required=True)
    parser.add_argument("--build-log", type=Path, required=True)
    parser.add_argument("--work-root", type=Path)
    parser.add_argument("--deployment-evidence", type=Path)
    parser.add_argument("--database-tls", action="store_true")
    parser.add_argument("--tc-mtls", action="store_true")
    parser.add_argument("--version", choices=["1.99", "1.85"], default="1.99")
    parser.add_argument("--isolated-host", action="store_true")
    parser.add_argument("--least-privilege", action="store_true")
    parser.add_argument("--structured-logs", action="store_true")
    parser.add_argument("--log-rotation", action="store_true")
    parser.add_argument("--log-capacity-probe", action="store_true")
    parser.add_argument("--expect-capacity-red", action="store_true")
    parser.add_argument("--startup-control-tests", action="store_true")
    parser.add_argument("--startup-io-probe", action="store_true")
    parser.add_argument("--expect-startup-io-red", action="store_true")
    args = parser.parse_args()
    if args.deployment_evidence:
        assert args.least_privilege and not any([args.structured_logs,args.startup_control_tests,args.startup_io_probe]), "SDK runtime requires the isolated TLS/grants profile"
    assert not args.isolated_host or (args.tc_mtls and args.database_tls), "isolation requires both TLS profiles"
    assert not args.least_privilege or args.isolated_host, "separated grants require the isolated TLS profile"
    assert not args.structured_logs or args.least_privilege, "logging profile requires separated privileges"
    assert not args.log_rotation or (args.structured_logs and not args.log_capacity_probe), "rotation requires normal structured logs"
    assert not args.log_capacity_probe or args.structured_logs
    assert not args.expect_capacity_red or args.log_capacity_probe
    assert not args.expect_startup_io_red or args.startup_io_probe
    assert not args.startup_io_probe or (not args.tc_mtls and not args.database_tls and not args.log_capacity_probe)
    token = time.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:8]
    group = "linux-tc-mtls" if args.tc_mtls else ("linux-rm-host-database-tls" if args.database_tls else "linux-rm-host-recovery")
    if args.isolated_host:
        group = "linux-rm-host-isolation"
    if args.least_privilege:
        group = "linux-rm-host-privileges"
    if args.structured_logs:
        group = "linux-rm-host-logging"
    if args.log_rotation:
        group = "linux-host-log-rotation"
    if args.log_capacity_probe:
        group = "linux-host-log-supervision"
    if args.startup_control_tests:
        assert not args.database_tls and not args.tc_mtls
        group = "linux-host-startup-control"
    if args.startup_io_probe:
        group = "linux-host-startup-io"
    out = ROOT / "docs/phase-2/evidence" / group / token
    if args.deployment_evidence:out=ROOT/"docs/phase-2/evidence/sdk-host-runtime"/token
    work_root = args.work_root or Path("E:/codex-builds" if args.deployment_evidence else "D:/codex-builds")
    assert work_root.resolve() in [Path("D:/codex-builds").resolve(), Path("E:/codex-builds").resolve()]
    work = work_root / ("linux-rm-host-" + token)
    out.mkdir(parents=True)
    sdk_bundle=None
    if args.deployment_evidence:
        from sdk_host_bundle import SdkHostBundle
        sdk_bundle=SdkHostBundle(args.deployment_evidence,args.version,out)
    for name in ["data", "runtime", "runtime/tmp", "runtime/logs"]:
        (work / name).mkdir(parents=True, exist_ok=True)
    print(out, flush=True)
    commands = []
    owned = []
    def command(label, argv, data=None, timeout=180, check=True, extra_env=None):
        value = subprocess.run(list(map(str, argv)), cwd=ROOT, input=data,
                               capture_output=True, timeout=timeout, env=os.environ | dict(
                                   TEMP="D:/Temp", TMP="D:/Temp", PYTHONDONTWRITEBYTECODE="1",
                                   DOCKER_CONFIG="D:/Temp/seata-docker-config") | (extra_env or {}))
        (out / (label + ".stdout")).write_bytes(value.stdout)
        (out / (label + ".stderr")).write_bytes(value.stderr)
        commands.append(dict(label=label, argv=list(map(str, argv)), exit_code=value.returncode))
        save(out / "commands.json", commands)
        if check:
            assert value.returncode == 0, (label, value.stderr[-2000:], value.stdout[-1000:])
        return value.stdout
    def inspect(name):
        return json.loads(command("inspect-" + str(len(commands)), ["docker", "inspect", name]))[0]
    def create(name, image, extra, entry):
        command("create-" + name, ["docker", "create", "--pull=never", "--name", name,
                "--label", "seata.linux-host=" + token, *extra, image, *entry])
        owned.append(name)
        assert inspect(name)["Image"] == image
        command("start-" + name, ["docker", "start", name])
    def live(name):
        value = inspect(name)
        assert value["Config"]["Labels"]["seata.linux-host"] == token
        assert value["State"]["Running"] and value["State"]["Pid"] > 0
        return value
    def wait(predicate, owner, seconds=60):
        end = time.monotonic() + seconds
        while True:
            value = predicate()
            if value:
                return value
            if owner:
                live(owner)
            assert time.monotonic() < end, "owned run deadline expired"
            time.sleep(0.15)
    def wait_json(folder, name, owner):
        def read():
            if not (folder / name).exists():
                return None
            try:
                return json.loads((folder / name).read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return None
        return wait(read, owner)
    assert command("java-pin", ["git", "-C", prior.reg.ORACLE, "rev-parse", "HEAD"]).decode().strip() == prior.reg.PIN
    jar = prior.reg.ORACLE / "server/target/seata-server.jar"
    assert sha(jar) == prior.reg.JAR_SHA
    dependencies = json.loads((prior.BASE / "dependencies.json").read_bytes())
    for row in dependencies:
        assert sha(Path(row["path"])) == row["sha256"]
    driver = next(Path(r["path"]) for r in dependencies if Path(r["path"]).name == "mysql-connector-java-8.0.27.jar")
    shutil.copyfile(jar, work / "runtime/seata-server.jar")
    shutil.copyfile(driver, work / "runtime/mysql-driver.jar")
    save(out / "dependencies.json", dependencies)
    shutil.copyfile(args.build_json, out / "build.jsonl")
    shutil.copyfile(args.build_log, out / "build.log")
    shutil.copyfile(__file__, out / "runner.py")
    rows = [json.loads(line) for line in args.build_json.read_text(encoding="utf-8-sig").splitlines() if line.startswith("{")]
    artifacts = {}
    for name in ["seata-mysql-rm-host", "live_rm_host_recovery", *(["live_tc_tls_sidecar"] if args.tc_mtls else []),
                 *(["startup_control"] if args.startup_control_tests else [])]:
        matches = [r for r in rows if r.get("executable") and r["target"]["name"] == name]
        assert matches and len({r["executable"] for r in matches}) == 1
        row = matches[0]
        binary = Path(row["executable"])
        if sdk_bundle and name=="seata-mysql-rm-host":binary=sdk_bundle.host_binary(row)
        raw = binary.read_bytes()
        assert raw[:6] == b"\x7fELF\x02\x01"
        markers = sorted(set(value.decode() for value in re.findall(rb"rustc version[^\x00\n]*", raw)))
        assert len(markers) == 1 and markers[0].startswith("rustc version " + args.version + ".0 ")
        compiled_path = str(binary)
        if not (sdk_bundle and name == "seata-mysql-rm-host"):
            # 运行只绑定启动前保存的原字节，后续 Cargo 构建不能替换已登记的宿主。
            directory = work / "artifacts"
            directory.mkdir(exist_ok=True)
            binary = directory / name
            binary.write_bytes(raw)
        artifacts[name] = dict(path=str(binary), sha256=hashlib.sha256(raw).hexdigest(),
                               compiler_marker=markers[0], original_compiled_path=compiled_path)
    split = next(i for i, row in enumerate(rows) if row.get("reason") == "build-finished")
    host_db, = [r for r in rows[:split] if r.get("reason") == "compiler-artifact" and r["target"]["name"] == "sqlx_mysql"]
    # The host's seata-db-mysql graph must be built without the writer-only feature.
    db_rows = [r for r in rows[:split] if r.get("reason") == "compiler-artifact" and r["target"]["name"] == "seata_db_mysql"]
    assert len(db_rows) == 1 and "experimental_changed_commit" not in db_rows[0]["features"]
    save(out / "artifacts.json", artifacts)
    files = command("source-inventory", ["git", "ls-files", "--cached", "--others", "--exclude-standard", "--", "Cargo.toml", "Cargo.lock", "crates", "third_party", "examples/mysql_rm_host"]).decode().splitlines()
    files += [str(Path(__file__).relative_to(ROOT)).replace("\\", "/"),
              "tools/formal-source-junit/rm_host_recovery_proxy.py", "tools/java-go-at-shared-lock/proxy.py",
              "tools/java-go-at-shared-lock/wire.py", "tools/formal-source-junit/SqlMatrixUndoOracle.java"]
    if args.database_tls:
        files += ["tools/formal-source-junit/linux_rm_host_mysql_tls.py", "docs/phase-2/linux-rm-host-database-tls-contract.md"]
    if args.tc_mtls:
        files += ["tools/formal-source-junit/linux_tc_mtls.py", "docs/phase-2/linux-tc-mtls-contract.md",
                  "crates/seata_transport/tests/live_tc_tls_sidecar.rs", "crates/seata_transport/tests/support/tc_tls_sidecar.rs"]
    if args.isolated_host:
        files += ["tools/formal-source-junit/linux_rm_host_isolation.py", "docs/phase-2/linux-rm-host-isolation-contract.md"]
    if args.least_privilege:
        files += ["tools/formal-source-junit/linux_rm_host_privileges.py", "tools/formal-source-junit/rm_host_least_privilege.py",
                  "docs/phase-2/linux-rm-host-privileges-contract.md", "docs/phase-1/mysql-rm-host-privileges-contract.md",
                  *["deploy/mysql/" + name for name in ["at_rm_grants.sql.in", "at_writer_grants.sql.in", "at_metadata_grants.sql.in"]]]
    if sdk_bundle:files += ["tools/formal-source-junit/sdk_host_bundle.py","tools/formal-source-junit/validate_host_deployment_sdk.py","tools/export_sdk.py","docs/phase-2/sdk-host-runtime-contract.md"]
    if args.structured_logs:
        files += ["docs/phase-1/mysql-rm-host-logging-contract.md"]
    if args.log_rotation:
        files += ["docs/phase-1/mysql-rm-host-log-rotation-contract.md", "tools/formal-source-junit/linux_host_log_rotation.py"]
    if args.log_capacity_probe:
        files += ["docs/phase-1/mysql-rm-host-log-supervision-contract.md", "tools/formal-source-junit/linux_host_log_capacity.py"]
    if args.startup_control_tests:
        files += ["docs/phase-1/mysql-rm-host-startup-control-contract.md", "tools/formal-source-junit/linux_host_startup_tests.py"]
    if args.startup_io_probe:
        files += ["docs/phase-1/mysql-rm-host-startup-io-contract.md","tools/formal-source-junit/linux_startup_io_probe.py","tools/formal-source-junit/startup_io_proxy.py"]
    frozen = {name: sha(ROOT / name) for name in files}
    save(out / "source-inputs.json", frozen)
    save(out / "environment.json", dict(compiler=command("compiler", ["rustc", "+" + args.version + ".0", "-Vv"]).decode(),
         source_commit=command("commit", ["git", "rev-parse", "HEAD"]).decode().strip(),
         images=dict(mysql=MYSQL, ubuntu=UBUNTU, jre=JRE), tc_sha256=sha(jar)))
    if args.version == "1.85":
        component = ROOT.parent / ".seata-linux-185-inputs/verified-component.json"
        shutil.copyfile(component, out / "stdlib-component.json")
    tc_port = prior.port()
    db = "linux-rm-db-" + token.lower()
    tc = "linux-rm-tc-" + token.lower()
    observations = []
    tls = None
    if args.database_tls:
        from linux_rm_host_mysql_tls import LinuxMySqlTls
        tls = LinuxMySqlTls(ROOT, work, out, command, prior, token, UBUNTU)
        tls.prepare()
    mtls = None
    if args.tc_mtls:
        from linux_tc_mtls import LinuxTcMtls
        mtls = LinuxTcMtls(ROOT, work, out, command, prior, token, UBUNTU, artifacts["live_tc_tls_sidecar"])
        mtls.prepare()
    try:
        create(db, MYSQL, ["--mount", f"type=bind,source={work / 'data'},target=/var/lib/mysql",
               *([] if mtls else ["-p", f"127.0.0.1:{tc_port}:8091"]), "-e", "MYSQL_ROOT_PASSWORD=" + prior.PASSWORD,
               "-e", "MYSQL_ROOT_HOST=%", "-e", "MYSQL_DATABASE=admission", *(tls.mount() if tls else [])], tls.server_options() if tls else [])
        sql_base = ["docker", "exec", "-e", "MYSQL_PWD=" + prior.PASSWORD, db,
                    "mysql", "--default-character-set=utf8mb4", "-h127.0.0.1", "-uroot", "-r", "-N", "-B", "admission", "-e"]
        def sql(label, query):
            return command(label, [*sql_base, query]).decode().strip()
        wait(lambda: command("mysql-probe-" + str(len(commands)), [*sql_base, "SELECT 1"], check=False).strip() == b"1", db, 120)
        ddl = b"".join(command("schema-" + str(i), ["git", "-C", prior.reg.ORACLE, "show", prior.reg.PIN + ":" + path])
                       for i, path in enumerate(["script/server/db/mysql.sql", "script/client/at/db/mysql.sql"]))
        for migration in ["001_seata_rs_at_branch_v1.sql", "002_seata_rs_at_registration_origin.sql", "003_seata_rs_at_commit_decision.sql",
                          "004_seata_rs_at_first_phase_witness.sql", "005_seata_rs_at_resource_binding.sql", "006_seata_rs_at_commit_attempt.sql",
                          "007_seata_rs_at_commit_report_started.sql", "011_seata_rs_at_tinyint_profile_binding.sql",
                          "013_seata_rs_at_undo_checksum.sql", "021_seata_rs_at_jdbc_profile_binding.sql"]:
            ddl += (sdk_bundle.read("crates/seata_db_mysql/migrations/"+migration) if sdk_bundle else (prior.MIGRATIONS / migration).read_bytes()) + b"\n"
        resource = "jdbc:mysql://127.0.0.1:3306/admission"
        ddl += f"INSERT INTO seata_rs_at_resource_binding(slot,resource_id,tinyint1_is_bit,jdbc_profile) VALUES(1,X'{resource.encode().hex()}',1,1);".encode()
        command("apply-schema", ["docker", "exec", "-i", "-e", "MYSQL_PWD=" + prior.PASSWORD, db, "mysql", "-uroot", "admission"], ddl)
        if args.startup_control_tests:
            from linux_host_startup_tests import run as startup_tests
            startup_tests(work,out,artifacts,db,token,UBUNTU,create,command,live,wait_json,sql,prior.PASSWORD)
        if args.startup_io_probe:
            sql("io-account",f"CREATE USER 'startup_io_host'@'%' IDENTIFIED BY '{prior.PASSWORD}'; GRANT ALL PRIVILEGES ON admission.* TO 'startup_io_host'@'%'; GRANT PROCESS ON *.* TO 'startup_io_host'@'%'")
        host_ip = command("docker-host-address", ["docker", "run", "--rm", "--pull=never", UBUNTU, "getent", "ahostsv4", "host.docker.internal"]).decode().split()[0]
        if tls:
            tls.configure(sql)
            tls.refusals(db, sql, Path(artifacts["seata-mysql-rm-host"]["path"]), host_ip)
        if args.least_privilege:
            import linux_rm_host_privileges as privileges
            if sdk_bundle:
                for name in ["crates/seata_db_mysql/migrations/012_seata_rs_at_constraint_flags.sql",*["deploy/mysql/"+name for name in ["at_metadata_grants.sql.in","at_writer_grants.sql.in","at_rm_grants.sql.in"]]]:sdk_bundle.read(name)
            privileges.configure(command, sql, sql_base, out, work, db, source_root=sdk_bundle.root if sdk_bundle else None)
        template = ROOT / "docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml"
        config = re.sub(r"service-port: \d+", "service-port: 8091", template.read_text())
        config = re.sub(r"path: .*?/logs", "path: /runtime/logs", config)
        config = re.sub(r"jdbc:mysql://127\.0\.0\.1:\d+/admission", resource, config)
        if tls:
            config = config.replace("useSSL=false", "useSSL=true&sslMode=VERIFY_IDENTITY&trustCertificateKeyStoreType=PKCS12&trustCertificateKeyStoreUrl=file:/runtime/mysql-tls/trust.p12&trustCertificateKeyStorePassword=" + prior.PASSWORD)
        (work / "runtime/application.yml").write_text(config, encoding="utf-8")
        (out / "application.yml").write_text(config, encoding="utf-8")
        create(tc, JRE, ["--network", "container:" + db, "--mount", f"type=bind,source={work / 'runtime'},target=/runtime", "--entrypoint", "java"],
               ["-XX:ActiveProcessorCount=2", "-Xmx512m", "-Duser.timezone=UTC", "-Djava.io.tmpdir=/runtime/tmp", "-Duser.home=/runtime",
                "-Dspring.config.location=file:/runtime/application.yml", "-Dloader.path=/runtime/mysql-driver.jar",
                "-cp", "/runtime/seata-server.jar", "org.springframework.boot.loader.launch.PropertiesLauncher", "-h", "127.0.0.1"])
        def tc_ready():
            if mtls:
                logs = command("tc-startup-" + str(len(commands)), ["docker", "logs", tc])
                return b"seata server started in" in logs and b"service listen port: 8091" in logs
            try:
                with socket.create_connection(("127.0.0.1", tc_port), timeout=0.3):
                    # Docker's published socket can accept before the original TC is ready.
                    logs = command("tc-startup-" + str(len(commands)), ["docker", "logs", tc])
                    return b"seata server started in" in logs and b"service listen port: 8091" in logs
            except OSError:
                return False
        wait(tc_ready, tc, 90)
        command("linux-java-runtime", ["docker", "exec", tc, "java", "-XshowSettings:properties", "-version"])
        command("linux-kernel", ["docker", "exec", tc, "uname", "-a"])
        save(out / "tc-runtime.json", live(tc))
        for direction in ["commit", "rollback"]:
            case = work / "runtime" / direction
            case.mkdir()
            if args.isolated_host:
                (case / "journal").mkdir()
            evidence = out / direction
            evidence.mkdir()
            relay = None
            if mtls:
                sidecar_name, endpoint = mtls.start(case, evidence, db, create, live, wait_json)
            else:
                proxy_port = prior.port()
                if args.startup_io_probe:
                    from startup_io_proxy import StartupIoProxy
                    relay = StartupIoProxy(evidence,proxy_port,tc_port)
                else:
                    relay = prior.RecoveryWireProxy(evidence, proxy_port, tc_port)
                relay.start()
                endpoint = f"{host_ip}:{proxy_port}"
            producer = "linux-rm-producer-" + direction + "-" + token.lower()
            common = ["--network", "container:" + db, "--mount", f"type=bind,source={work / 'runtime'},target=/runtime"]
            client = json.loads(sdk_bundle.read("crates/seata_client/examples/client_config.json") if sdk_bundle else (ROOT / "crates/seata_client/tests/data/client_config.json").read_bytes())
            client.update(roles="rm", startup_timeout_ms=10000)
            client["identity"].update(application_id="rm-host-rust", transaction_service_group="cross_lock")
            client["network"]["endpoint"] = endpoint
            settings = dict(schema_version=1, database=dict(host="127.0.0.1", port=3306, user="root", password_env="SEATA_HOST_PASSWORD", database="admission",
                jdbc_profile=1, maximum_connections=4, acquire_timeout_ms=3000, operation_timeout_ms=20000, no_auto_value_on_zero=False,
                tls=dict(mode="insecure_loopback")), journal=dict(path=f"/runtime/{direction}/branches.log", max_branches=128, max_file_bytes=8388608,
                max_record_bytes=65536, max_leases=16), metrics=dict(address="127.0.0.1:0", token_env="SEATA_HOST_TOKEN"))
            if sdk_bundle:
                template=json.loads(sdk_bundle.read("examples/mysql_rm_host/host_config.example.json"));template.update(settings);settings=template
            if tls:
                settings["database"].update(user="host_tls_one", tls=tls.settings())
            if args.isolated_host:
                settings["journal"]["path"] = "/journal/branches.log"
            if args.least_privilege:
                settings["at_permissions"] = dict(business_tables=["rm_host_records"], check_timeout_ms=2000)
            if mtls:
                client["transport"] = "mutual_tls"
                settings["tc_tls"] = mtls.settings("one")
            save(case / "client.json", client)
            save(case / "host.json", settings)
            rotation_observers = {}
            try:
                if mtls and direction == "commit":
                    mtls.refusals(case, evidence, db, endpoint, settings, client, Path(artifacts["seata-mysql-rm-host"]["path"]), create)
                binary = Path(artifacts["live_rm_host_recovery"]["path"])
                create(producer, UBUNTU, [*common, "--mount", f"type=bind,source={binary.parent},target=/b,readonly",
                       "-e", "SEATA_HOST_RECOVERY_OUT=/runtime/" + direction, "-e", "SEATA_HOST_RECOVERY_DIRECTION=" + direction,
                       "-e", "SEATA_MYSQL_PORT=3306", "-e", "SEATA_MYSQL_DATABASE=admission", "-e", "SEATA_MYSQL_PASSWORD=" + prior.PASSWORD,
                       "-e", "SEATA_RM_ENDPOINT=" + endpoint,
                       *(["-e", "SEATA_HOST_RECOVERY_JOURNAL=/runtime/" + direction + "/journal/branches.log"] if args.isolated_host else []),
                       *(["-e", "SEATA_HOST_RECOVERY_MYSQL_USER=host_tls_writer"] if args.least_privilege else []),
                       *(["-e", "SEATA_HOST_LOG_CAPACITY_PROBE=1"] if args.log_capacity_probe or args.startup_io_probe else []),
                       *(["-e", "SEATA_HOST_RECOVERY_TLS=/runtime/tc-tls"] if mtls else []),
                       *(["-e", "SEATA_HOST_RECOVERY_MYSQL_TLS=/runtime/mysql-tls", "-e", "SEATA_JAVA_MYSQL_TLS=/runtime/mysql-tls"] if tls else []),
                       "--entrypoint", "/b/" + binary.name],
                       [prior.TEST, "--ignored", "--exact", "--nocapture"])
                phase = wait_json(case, "phase-held.json", producer)
                if args.least_privilege:
                    tls.sessions(sql, direction + "-writer-mysql-sessions", "host_tls_writer")
                assert phase["resource"] == resource and phase["lock"] == "rm_host_records:1"
                original = (case / "original.undo.json").read_bytes()
                where = f"xid=X'{phase['xid'].encode().hex()}' AND branch_id={phase['branch_id']}"
                control_query = "SELECT phase,terminal,commit_terminal,first_phase_committed,HEX(undo_sha256) FROM seata_rs_at_branch_v1 WHERE " + where
                held = sql(direction + "-held-control", control_query).split("\t")
                assert held == ["0", "0", "0", "1", hashlib.sha256(original).hexdigest().upper()]
                assert sql(direction + "-held-business", "SELECT v FROM rm_host_records WHERE id=1") == "11"
                if args.isolated_host:
                    command(direction + "-provision-journal-owner", ["docker", "exec", producer, "chown", "65532:65532",
                        f"/runtime/{direction}/journal", f"/runtime/{direction}/journal/branches.log"])
                sql(direction + "-held-tc", "SELECT xid,branch_id,resource_id,status FROM branch_table WHERE " + where + "; SELECT xid,branch_id,table_name,pk FROM lock_table WHERE " + where)
                def fetch(address, path="/metrics", expected=200):
                    port = int(address.rsplit(":", 1)[1])
                    script = f"exec 3<>/dev/tcp/127.0.0.1/{port}; printf 'GET {path} HTTP/1.1\\r\\nHost: localhost\\r\\nAuthorization: Bearer {TOKEN}\\r\\nConnection: close\\r\\n\\r\\n' >&3; cat <&3"
                    raw = command(direction + "-http-" + str(len(commands)), ["docker", "exec", tc, "bash", "-c", script], timeout=10)
                    class BufferedSocket:
                        def makefile(self, *args, **kwargs):
                            return io.BytesIO(raw)
                    response = http.client.HTTPResponse(BufferedSocket())
                    response.begin()
                    if expected is None:
                        assert response.status in [200,503]
                    else:
                        assert response.status == expected
                    return response.read().decode()
                def start_host(generation):
                    name = "linux-rm-host-" + direction + "-" + generation + "-" + token.lower()
                    binary = Path(artifacts["seata-mysql-rm-host"]["path"])
                    if tls:
                        settings["database"].update(user="host_tls_one" if generation == "one" else "host_tls_two", tls=tls.settings())
                    if mtls:
                        settings["tc_tls"] = mtls.settings(generation)
                    if args.structured_logs:
                        settings["structured_logs"] = dict(path=f"/journal/{generation}-events.jsonl",capacity=256,
                            maximum_record_bytes=8192,maximum_file_bytes=8388608,records_per_sync=16,
                            sync_interval_ms=100,shutdown_timeout_ms=5000)
                        if generation == "probe":
                            settings["structured_logs"]["maximum_file_bytes"] = 1
                        if args.log_rotation:
                            settings["structured_logs"].update(path=f"/journal/{generation}-events",maximum_file_bytes=2048,rotation_files=3)
                    save(case / (generation + "-host.json"), settings)
                    host_options = common
                    if args.isolated_host:
                        from linux_rm_host_isolation import options
                        host_options = ["--network", "container:" + db, *options(work / "runtime", case / "journal")]
                    if args.log_rotation:
                        from linux_host_log_rotation import RotationObserver
                        rotation_observers[generation]=RotationObserver(case/"journal"/(generation+"-events"),evidence/(generation+"-rotation"))
                    create(name, UBUNTU, [*host_options, "--mount", f"type=bind,source={binary.parent},target=/b,readonly",
                           "-e", "SEATA_HOST_PASSWORD=" + prior.PASSWORD, "-e", "SEATA_HOST_TOKEN=" + TOKEN, "--entrypoint", "/b/" + binary.name],
                           ["--client-config", f"/runtime/{direction}/client.json", "--host-config", f"/runtime/{direction}/{generation}-host.json"])
                    def started():
                        lines = command(direction + "-" + generation + "-startup-" + str(len(commands)), ["docker", "logs", name]).splitlines()
                        return json.loads(lines[0]) if lines else None
                    event = wait(started, name, 30)
                    assert event["pid"] == 1 and event["event"] == "started"
                    save(evidence / (generation + "-started.json"), event)
                    assert fetch(event["address"], "/readyz") == "ready\n"
                    snapshot = live(name)
                    save(evidence / (generation + "-running.json"), snapshot)
                    if args.isolated_host:
                        from linux_rm_host_isolation import observe
                        observe(command, save, evidence, direction + "-" + generation, name, direction, settings)
                    command(direction + "-" + generation + "-linux-sockets", ["docker", "exec", name, "sh", "-c", "cat /proc/1/stat; ls -l /proc/1/fd; cat /proc/net/tcp"])
                    if tls:
                        tls.sessions(sql, direction + "-" + generation + "-mysql-sessions", "host_tls_one" if generation == "one" else "host_tls_two")
                    return name, event, snapshot
                one, first, first_state = start_host("one")
                (case / "end.request").write_text("one original global end\n")
                pending = f'seata_rm_journal_branches{{phase="{direction}",state="pending"}} 1\n'
                wait(lambda: pending in fetch(first["address"]), one, 40)
                (evidence / "pending.metrics").write_text(fetch(first["address"]), encoding="utf-8")
                live(one)
                command(direction + "-sigkill", ["docker", "kill", "--signal", "SIGKILL", one])
                assert command(direction + "-first-exit", ["docker", "wait", one]).strip() == b"137"
                killed = inspect(one)
                assert not killed["State"]["Running"] and not killed["State"]["OOMKilled"]
                sequence = max([r["sequence"] for r in mtls.events(case)], default=0) if mtls else len(relay.events)
                save(evidence / "killed.json", dict(state=killed, kernel_pid=first_state["State"]["Pid"], proxy_sequence=sequence))
                if args.log_rotation:
                    rotation_observers.pop("one").stop(killed)
                (case / "host-one-stopped").write_text("observed SIGKILL exit 137\n")
                wait_json(case, "tampered.json", producer)
                if tls:
                    # The killed client's server query can still be waiting on the producer's barrier.
                    tls.sessions(sql, direction + "-one-mysql-closed", "host_tls_one", False)
                if args.log_capacity_probe:
                    from linux_host_log_capacity import run as capacity_probe
                    capacity_probe(command,save,sql,case,evidence,direction,phase,control_query,held,
                        start_host,live,inspect,fetch,wait,wait_json,producer,tls,args.expect_capacity_red)
                if args.startup_io_probe:
                    from linux_startup_io_probe import run as startup_io
                    startup_io(work,case,evidence,direction,phase,held,control_query,settings,client,
                        Path(artifacts["seata-mysql-rm-host"]["path"]),db,tc,producer,token,UBUNTU,
                        relay,create,command,save,sql,live,inspect,wait,wait_json,prior.PASSWORD,TOKEN,args.expect_startup_io_red)
                two, second, second_state = start_host("two")
                assert first_state["State"]["Pid"] != second_state["State"]["Pid"]
                failure = f'seata_mysql_control_total{{operation="{direction}",outcome="before_commit_error"}} '
                wait(lambda: any(line.startswith(failure) and int(line.rsplit(" ", 1)[1]) > 0 for line in fetch(second["address"]).splitlines()), two, 60)
                (evidence / "rejected.metrics").write_text(fetch(second["address"]), encoding="utf-8")
                rejected = sql(direction + "-rejected-control", control_query).split("\t")
                assert rejected[1:] == held[1:]
                assert sql(direction + "-rejected-business", "SELECT v FROM rm_host_records WHERE id=1") == "11"
                if args.least_privilege:
                    privileges.revoke(sql, direction)
                (case / "restore.request").write_text("restore exact original Undo bytes\n")
                if args.least_privilege:
                    wait_json(case, "restored.json", producer)
                    privileges.verify_denied(sql, save, evidence, direction, second_state, live, fetch, wait,
                        phase, control_query, original, second["address"])
                wait_json(case, "finished.json", producer)
                expected = ["1", "0", "1", "1"] if direction == "commit" else ["2", "1", "0", "1"]
                final = wait(lambda: (value if (value := sql(direction + "-terminal-" + str(len(commands)), control_query).split("\t"))[:4] == expected else None), producer)
                assert sql(direction + "-final-business", "SELECT v FROM rm_host_records WHERE id=1") == ("11" if direction == "commit" else "10")
                completed = f'seata_rm_journal_branches{{phase="{direction}",state="completed"}} 1\n'
                wait(lambda: completed in fetch(second["address"]), two)
                if args.least_privilege:
                    wait(lambda: fetch(second["address"], "/readyz", None) == "ready\n",two,30)
                    save(evidence / "permission-restored.json", dict(pid=live(two)["State"]["Pid"], ready="ready\n"))
                (evidence / "completed.metrics").write_text(fetch(second["address"]), encoding="utf-8")
                assert live(two)["State"]["Pid"] == second_state["State"]["Pid"]
                command(direction + "-sigterm", ["docker", "kill", "--signal", "SIGTERM", two])
                assert command(direction + "-second-exit", ["docker", "wait", two]).strip() == b"0"
                stopped = inspect(two)
                save(evidence / "stopped.json", stopped)
                if args.log_rotation:
                    rotation_observers.pop("two").stop(stopped)
                logs = command(direction + "-second-logs", ["docker", "logs", two])
                stopped_event = json.loads(logs.splitlines()[-1])
                if args.structured_logs:
                    report = stopped_event.pop("structured_logs")
                    assert report["written_records"] == report["synchronized_records"] and report["sync_operations"] > 0
                assert stopped_event == dict(schema_version=1, event="stopped", clean=True)
                probe_port = int(second["address"].rsplit(":", 1)[1])
                command(direction + "-listener-closed", ["docker", "exec", tc, "bash", "-c",
                    f"if (echo >/dev/tcp/127.0.0.1/{probe_port}) 2>/dev/null; then exit 1; fi; echo closed"])
                if tls:
                    tls.sessions(sql, direction + "-two-mysql-closed", "host_tls_two", False)
                (case / "host-two-stopped").write_text("observed clean SIGTERM exit\n")
                assert command(direction + "-producer-exit", ["docker", "wait", producer], timeout=40).strip() == b"0"
                command(direction + "-producer-logs", ["docker", "logs", producer])
                counts = sql(direction + "-final-counts", "SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table),(SELECT COUNT(*) FROM undo_log WHERE log_status=0)")
                assert counts == "0\t0\t0\t0"
                if mtls:
                    mtls.stop(sidecar_name, case, evidence)
                if args.isolated_host:
                    shutil.copyfile(case / "journal/branches.log", case / "branches.log")
                if args.structured_logs:
                    for generation in (["one", "probe", "two"] if args.log_capacity_probe else ["one", "two"]):
                        if args.log_rotation:
                            root=f"/runtime/{direction}/journal/{generation}-events"
                            command(direction+"-"+generation+"-rotation-permissions",["docker","exec",tc,"sh","-c",
                                "stat -c '%n %a %u %g' "+root+" "+root+"/segment-*.jsonl"])
                        else:
                            shutil.copyfile(case / "journal" / (generation + "-events.jsonl"), evidence / (generation + "-events.jsonl"))
                            command(direction + "-" + generation + "-log-permissions", ["docker", "exec", tc,
                                "stat", "-c", "%a %u %g", f"/runtime/{direction}/journal/{generation}-events.jsonl"])
                for path in case.iterdir():
                    if path.is_file():
                        shutil.copyfile(path, evidence / path.name)
                observations.append(dict(direction=direction, phase=phase, held=held, rejected=rejected, final=final,
                                         first=first_state, second=second_state, final_counts=counts))
                save(out / "observations.json", observations)
                print(direction + " actual Linux host death/restart/Undo restore/SIGTERM passed", flush=True)
            finally:
                for observer in rotation_observers.values():
                    observer.stop()
                if relay:
                    relay.close()
        # Original Java parser operates on the actual Linux-produced bytes using pinned local dependencies.
        jars = [Path(r["path"]) for r in dependencies if not Path(r["path"]).name.startswith(("mockito-", "byte-buddy-", "objenesis-", "lombok-"))]
        classes = work / "classes"
        classes.mkdir()
        cp = os.pathsep.join(map(str, jars))
        command("compile-oracle", [prior.reg.JAVA.with_name("javac.exe"), "-encoding", "UTF-8", "-cp", cp, "-d", classes, ROOT / "tools/formal-source-junit/SqlMatrixUndoOracle.java"])
        command("java-oracle", [prior.reg.JAVA, "-Duser.timezone=UTC", "-Djava.io.tmpdir=D:/Temp", "-cp", str(classes) + os.pathsep + cp, "SqlMatrixUndoOracle", out])
        assert len(json.loads((out / "java-oracle.json").read_bytes())["cases"]) == 2
        assert frozen == {name: sha(ROOT / name) for name in frozen}
        if sdk_bundle:sdk_bundle.finish()
        save(out / "result.json", dict(status="passed", versions=[args.version], directions=["commit", "rollback"], globals=2,
             database_tls=args.database_tls,
             isolated_host=args.isolated_host,
             least_privilege=args.least_privilege,
             structured_logs=args.structured_logs,
             log_rotation=args.log_rotation,
             log_capacity_probe=args.log_capacity_probe, expect_capacity_red=args.expect_capacity_red,
             startup_control_tests=args.startup_control_tests,
             startup_io_probe=args.startup_io_probe, expect_startup_io_red=args.expect_startup_io_red,
             tc_mtls=args.tc_mtls, frame_recorder_platform="Linux" if mtls else "Windows",
             native_linux_components=["normal-feature RM host", "rbatis producer", "original Java TC", "MySQL"],
             controller_platform="Windows", original_java_parser_platform="Windows", original_tc_sha256=sha(jar)))
    finally:
        cleaned = []
        for name in reversed(owned):
            value = inspect(name)
            assert value["Config"]["Labels"]["seata.linux-host"] == token
            command("final-logs-" + name, ["docker", "logs", name])
            if value["State"]["Running"]:
                command("stop-" + name, ["docker", "stop", "--time", "10", name], timeout=30)
            command("remove-" + name, ["docker", "rm", name])
            cleaned.append(name)
        save(out / "cleanup.json", dict(removed=cleaned, data_retained=str(work / "data")))
        save(out / "catalog.json", {str(p.relative_to(out)).replace("\\", "/"): sha(p)
             for p in sorted(out.rglob("*")) if p.is_file() and p.name != "catalog.json"})


if __name__ == "__main__":
    main()
