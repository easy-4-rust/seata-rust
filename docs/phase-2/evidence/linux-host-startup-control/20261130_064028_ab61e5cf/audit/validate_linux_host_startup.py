"""Audit real MySQL startup cleanup before the test runtime is released."""
import hashlib
import json
from pathlib import Path
import sys

import validate_linux_rm_host_recovery as base


def verify(out):
    result=base.verify(out)
    assert base.load(out/"result.json")["startup_control_tests"] is True
    folder=out/"startup-tests"
    status=base.load(folder/"passed.json")
    expected=["preclosed","binding_cancel","registration_cancel","connection_failed"]
    assert status["pid"]==1 and status["runtime_still_alive"] is True
    assert [c["mode"] for c in status["cases"]]==expected
    for case in status["cases"]:
        mode=case["mode"]
        assert case==dict(mode=mode,runtime_sessions_after=0,metrics_unbound=True,no_new_registration=True,
            journal_reopened=mode=="registration_cancel",blocked_cancel_wait=mode=="binding_cancel")
        if mode!="registration_cancel":assert not (folder/mode/"branches.log").exists()
        assert not (folder/mode/"reuse/branches.log").exists()
    state=base.load(folder/"running.json")
    assert state["State"]["Running"] and state["State"]["Pid"]>0
    assert state["Image"]==base.load(out/"environment.json")["images"]["ubuntu"]
    counts=(out/"startup-independent-live-sessions.stdout").read_text().splitlines()
    assert counts[0]=="0" and int(counts[1])>=3
    assert (folder/"release").read_text()=="independent live-runtime account check completed\n"
    assert (out/"startup-test-exit.stdout").read_bytes().strip()==b"0"
    assert "1 passed; 0 failed" in (out/"startup-test-logs.stdout").read_text()
    process=(out/"startup-live-process.stdout").read_text()
    assert process.startswith("1 (") and "socket:[" in process
    commands={r["label"]:r for r in base.load(out/"commands.json")}
    assert commands["startup-independent-live-sessions"]["exit_code"]==0
    assert commands["startup-live-process"]["argv"]==["docker","exec",state["Name"].lstrip("/"),"sh","-c","cat /proc/1/stat; ls -l /proc/1/fd"]
    frame=(folder/"registration_cancel/registration.bin").read_bytes()
    head=int.from_bytes(frame[7:9],"big")
    row=dict(frame_hex=frame.hex(),id=int.from_bytes(frame[12:16],"big",signed=True),kind=frame[9],
        payload_type=int.from_bytes(frame[head:head+2],"big"),sha256=hashlib.sha256(frame).hexdigest(),connection=1,sequence=1)
    decoded=base.wire.decode(row)
    assert decoded["code"]==103 and decoded["resource"]=="jdbc:mysql://127.0.0.1:3306/admission"
    assert base.load(folder/"verified.json")==dict(status="passed",cases=4,external_live_runtime=True,
        runtime_user_sessions=0,root_observer_sessions=int(counts[1]),registration_type=103,registration_sha256=row["sha256"])
    for name in ["examples/mysql_rm_host/src/host_startup_control.rs","examples/mysql_rm_host/tests/startup_control.rs"]:
        assert name in base.load(out/"source-inputs.json")
    result.update(actual_startup_cases=4,external_live_runtime=True,runtime_sessions_after=0,
        controlled_registration_type=103,journal_lock_reopened=True)
    return result


if __name__=="__main__":print(json.dumps(verify(Path(sys.argv[1]).resolve()),indent=2))
