"""Normal-host OS isolation and live filesystem permission probes."""
from pathlib import Path


def options(runtime: Path, journal: Path):
    return ["--user", "65532:65532", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
            "--read-only", "--pids-limit", "128", "--mount", f"type=bind,source={runtime},target=/runtime,readonly",
            "--mount", f"type=bind,source={journal},target=/journal"]


def observe(command, save, evidence, label, name, direction, settings):
    status = command(label + "-isolation-status", ["docker", "exec", name, "cat", "/proc/1/status"]).decode()
    fields = dict(line.split(":", 1) for line in status.splitlines() if ":" in line)
    assert fields["Uid"].split() == fields["Gid"].split() == ["65532"] * 4
    assert all(int(fields[key].strip(), 16) == 0 for key in ["CapEff", "CapPrm", "CapBnd"])
    assert fields["NoNewPrivs"].strip() == "1"
    targets = ["/seata-root-write-probe", f"/runtime/{direction}/" + label.rsplit("-", 1)[-1] + "-host.json",
               settings["database"]["tls"]["client_private_key_pem"], settings["tc_tls"]["private_key_der"]]
    # 只尝试追加打开，不输出或读取私钥内容；失败必须来自真实只读挂载。
    for index, path in enumerate(targets):
        assert "'" not in path
        output = command(label + "-write-denied-" + str(index), ["docker", "exec", name, "sh", "-c",
            "if ( : >> '" + path + "' ) 2>/dev/null; then exit 1; fi; printf 'denied\\n'"])
        assert output.strip() == b"denied"
    output = command(label + "-journal-write", ["docker", "exec", name, "sh", "-c",
        "printf 'journal probe\\n' > /journal/permission-probe && sync /journal/permission-probe && rm /journal/permission-probe && printf 'writable\\n'"])
    assert output.strip() == b"writable"
    save(evidence / (label.rsplit("-", 1)[-1] + "-isolation.json"),
         dict(uid=65532, gid=65532, no_new_privileges=True, capabilities_zero=True,
              denied_paths=targets, journal_writable=True))
