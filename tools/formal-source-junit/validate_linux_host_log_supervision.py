"""Verify automatic normal-process failure and the retained old-code RED."""
import json
from pathlib import Path
import re
import sys

import validate_linux_rm_host_logging as logging
import validate_linux_rm_host_recovery as base


def records(out, red):
    commands = base.load(out/"commands.json")
    by_label = {r["label"]:r for r in commands}
    pids=[]
    for direction in ["commit","rollback"]:
        folder=out/direction
        phase=base.load(folder/"phase-held.json")
        state=base.load(folder/"probe-running.json");pids.append(state["State"]["Pid"])
        stopped=base.load(folder/"probe-stopped.json")
        assert state["State"]["Running"] and state["State"]["Pid"]>0
        assert stopped["Id"]==state["Id"] and stopped["State"]["ExitCode"]==1 and not stopped["State"]["Running"]
        assert not stopped["State"]["OOMKilled"] and stopped["RestartCount"]==0
        name=state["Name"].lstrip("/")
        signals=[r for r in commands if r["argv"][:2] in [["docker","kill"],["docker","stop"]] and r["argv"][-1]==name]
        assert len(signals)==(1 if red else 0)
        if red:
            assert signals[0]["argv"]==["docker","kill","--signal","SIGTERM",name] and signals[0]["exit_code"]==0
            alive=base.load(folder/"probe-red-alive.json")
            assert all(alive[key]["State"]["Running"] and alive[key]["State"]["Pid"]==state["State"]["Pid"] for key in ["first","second"])
            metrics=(folder/"probe-red.metrics").read_text()
            assert any(int(v)>0 for v in re.findall(r'^seata_structured_logs_dropped_total\{reason="closed"\} (\d+)$',metrics,re.M))
        else:
            assert not (folder/"probe-red-alive.json").exists()
        settings=base.load(folder/"probe-host.json")
        assert settings["structured_logs"]["maximum_file_bytes"]==1 and settings["structured_logs"]["path"]=="/journal/probe-events.jsonl"
        assert settings["database"]["user"]=="host_tls_two"
        assert (folder/"probe-events.jsonl").read_bytes()==b""
        assert (out/(direction+"-probe-log-permissions.stdout")).read_text().strip()=="600 65532 65532"
        assert base.load(folder/"log-probe-barrier.json")==dict(xid=phase["xid"],branch_id=phase["branch_id"],locked=True)
        assert base.load(folder/"log-probe-released.json")==dict(xid=phase["xid"],branch_id=phase["branch_id"],released=True)
        before=(folder/"probe-before.metrics").read_text()
        assert f'seata_rm_journal_branches{{phase="{direction}",state="pending"}} 1\n' in before
        assert 'seata_structured_logs_accepted_total 0\n' in before
        error=json.loads((out/(direction+"-probe-logs.stderr")).read_bytes())
        assert error==dict(schema_version=1,event="error",stage="structured_log_shutdown" if red else "structured_log_worker",
            exit_code=1,client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False,structured_logs_cleanup_failed=True)
        assert [json.loads(l)["event"] for l in (out/(direction+"-probe-logs.stdout")).read_bytes().splitlines()]==["started"]
        control=(out/(direction+"-probe-control.stdout")).read_text().strip().split("\t")
        assert control[1:4]==["0","0","1"] and control[4].lower()==phase["checksum"]
        assert (out/(direction+"-probe-business.stdout")).read_bytes().strip()==b"11"
        assert bytes.fromhex((out/(direction+"-probe-undo.stdout")).read_text().strip())==(folder/"tampered-undo.bin").read_bytes()
        assert (folder/"probe-pending-journal.bin").read_bytes()==(folder/"pending-journal.bin").read_bytes()
        assert (out/(direction+"-probe-listener-closed.stdout")).read_bytes().strip()==b"closed"
        assert (out/(direction+"-probe-mysql-closed.stdout")).read_bytes()==b""
        assert by_label[direction+"-probe-mysql-closed"]["exit_code"]==0
        result=base.load(folder/"probe-result.json")
        assert result==dict(status="expected_red" if red else "passed",pid=state["State"]["Pid"],exit_code=1,external_signal=red,
            control=control,business_value=11,undo_preserved=True,journal_preserved=True,worker_stage=error["stage"])
    assert len(set(pids))==2
    return dict(capacity_failed_processes=2,external_signals=2 if red else 0,pending_undo_business_preserved=True)


def verify(out):
    summary=base.load(out/"result.json")
    assert summary["log_capacity_probe"] and summary["expect_capacity_red"] is False
    result=logging.verify(out)
    result.update(records(out,False),log_worker_supervised=True)
    return result


def verify_red_archive(out):
    actual={str(p.relative_to(out)).replace("\\","/"):base.sha(p) for p in out.rglob("*") if p.is_file() and p.name!="catalog.json"}
    assert base.load(out/"catalog.json")==actual
    assert base.load(out/"result.json")["expect_capacity_red"] is True
    artifact=base.load(out/"audit/old-host.json")
    assert base.sha(Path(artifact["copy"]))==artifact["sha256"]==base.load(out/"artifacts.json")["seata-mysql-rm-host"]["sha256"]
    for name,digest in base.load(out/"audit/old-source.json").items():
        assert base.sha(out/"audit/source"/name)==digest==base.load(out/"source-inputs.json")[name]
    prior=base.load(out/"audit/old-code-validation.json")
    assert prior["status"]=="passed" and prior["original_tc_globals"]==2
    return dict(status="expected_red_verified",**records(out,True))


if __name__=="__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve()),indent=2))
