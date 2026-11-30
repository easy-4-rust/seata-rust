"""Audit live normal-host identities, denied writes and original TC recovery."""
import json
from pathlib import Path
import sys

import validate_linux_rm_host_recovery as base
import validate_linux_tc_mtls as mtls


def verify(out):
    result = mtls.verify(out)
    assert base.load(out / "result.json")["isolated_host"] is True
    commands = {row["label"]: row for row in base.load(out / "commands.json")}
    for direction in ["commit", "rollback"]:
        owner = commands[direction + "-provision-journal-owner"]
        token = base.load(out / "tc-runtime.json")["Config"]["Labels"]["seata.linux-host"]
        producer = "linux-rm-producer-" + direction + "-" + token.lower()
        assert owner["exit_code"] == 0 and owner["argv"] == ["docker", "exec", producer, "chown", "65532:65532",
            f"/runtime/{direction}/journal", f"/runtime/{direction}/journal/branches.log"]
        generations = ["one", "probe", "two"] if base.load(out / "result.json").get("log_capacity_probe") else ["one", "two"]
        for generation in generations:
            label = direction + "-" + generation
            state = base.load(out / direction / (generation + "-running.json"))
            config, host = state["Config"], state["HostConfig"]
            assert config["User"] == "65532:65532"
            assert host["ReadonlyRootfs"] and host["Privileged"] is False
            assert host["CapDrop"] == ["ALL"] and not host["CapAdd"]
            assert "no-new-privileges:true" in host["SecurityOpt"] and host["PidsLimit"] == 128
            mounts = {m["Destination"]: m for m in state["Mounts"]}
            assert set(mounts) == {"/runtime", "/journal", "/b"}
            assert mounts["/journal"]["RW"] and not mounts["/runtime"]["RW"] and not mounts["/b"]["RW"]
            source = Path(mounts["/journal"]["Source"])
            assert source.name == "journal" and source.parent.name == direction
            if (out/"sdk-deployment.json").is_file():
                assert source==Path("E:/codex-builds")/("linux-rm-host-"+out.name)/"runtime"/direction/"journal"
            else:
                assert source.drive.upper() == "D:"
            settings = base.load(out / direction / (generation + "-host.json"))
            assert settings["journal"]["path"] == "/journal/branches.log"
            fields = dict(line.split(":", 1) for line in (out / (label + "-isolation-status.stdout")).read_text().splitlines() if ":" in line)
            assert fields["Uid"].split() == fields["Gid"].split() == ["65532"] * 4
            assert all(int(fields[key].strip(), 16) == 0 for key in ["CapEff", "CapPrm", "CapBnd"])
            assert fields["NoNewPrivs"].strip() == "1"
            status_command = commands[label + "-isolation-status"]
            assert status_command["exit_code"] == 0
            assert status_command["argv"] == ["docker", "exec", state["Name"].lstrip("/"), "cat", "/proc/1/status"]
            probe = base.load(out / direction / (generation + "-isolation.json"))
            targets = ["/seata-root-write-probe", f"/runtime/{direction}/{generation}-host.json",
                       settings["database"]["tls"]["client_private_key_pem"], settings["tc_tls"]["private_key_der"]]
            assert probe == dict(uid=65532, gid=65532, no_new_privileges=True, capabilities_zero=True,
                                 denied_paths=targets, journal_writable=True)
            for index, path in enumerate(targets):
                command = commands[label + "-write-denied-" + str(index)]
                assert command["exit_code"] == 0
                assert command["argv"] == ["docker", "exec", state["Name"].lstrip("/"), "sh", "-c",
                    "if ( : >> '" + path + "' ) 2>/dev/null; then exit 1; fi; printf 'denied\\n'"]
                assert (out / (label + "-write-denied-" + str(index) + ".stdout")).read_bytes() == b"denied\n"
            command = commands[label + "-journal-write"]
            assert command["exit_code"] == 0 and command["argv"][:4] == ["docker", "exec", state["Name"].lstrip("/"), "sh"]
            assert "sync /journal/permission-probe" in command["argv"][-1]
            assert (out / (label + "-journal-write.stdout")).read_bytes() == b"writable\n"
        assert base.sha(out / direction / "branches.log") == base.sha(source / "branches.log")
    count = 6 if base.load(out / "result.json").get("log_capacity_probe") else 4
    result.update(isolated_normal_hosts=count, actual_denied_writes=count*4, actual_journal_probes=count,
                  uid=65532, rootfs_readonly=True, config_and_keys_readonly=True)
    return result


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve()), indent=2))
