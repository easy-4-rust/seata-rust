"""Drive real normal-host byte-limit failure, with an explicit old-process RED."""
import json
import shutil
import time


def run(command, save, sql, case, evidence, direction, phase, control_query, held,
        start_host, live, inspect, fetch, wait, wait_json, producer, tls, expect_red):
    barrier = wait_json(case,"log-probe-barrier.json",producer)
    assert barrier == dict(xid=phase["xid"],branch_id=phase["branch_id"],locked=True)
    name,event,state = start_host("probe")
    before = fetch(event["address"])
    assert f'seata_rm_journal_branches{{phase="{direction}",state="pending"}} 1\n' in before
    (evidence/"probe-before.metrics").write_text(before)
    (case/"capacity-host-ready").write_text("observed host ready before releasing original branch row lock\n")
    wait_json(case,"log-probe-released.json",producer)
    if expect_red:
        prefix='seata_structured_logs_dropped_total{reason="closed"} '
        def closed():
            metrics=fetch(event["address"])
            if any(l.startswith(prefix) and int(l[len(prefix):])>0 for l in metrics.splitlines()):
                (evidence/"probe-red.metrics").write_text(metrics);return True
            return False
        wait(closed,name,20)
        first=live(name);time.sleep(1.2);second=live(name)
        assert first["State"]["Pid"]==second["State"]["Pid"]==state["State"]["Pid"]
        assert fetch(event["address"],"/readyz")=="ready\n"
        save(evidence/"probe-red-alive.json",dict(first=first,second=second,file_worker_failed=True))
        command(direction+"-probe-manual-sigterm",["docker","kill","--signal","SIGTERM",name])
    assert command(direction+"-probe-exit",["docker","wait",name],timeout=30).strip()==b"1"
    stopped=inspect(name);save(evidence/"probe-stopped.json",stopped)
    assert stopped["Id"]==state["Id"] and not stopped["State"]["Running"] and stopped["State"]["ExitCode"]==1
    output=command(direction+"-probe-logs",["docker","logs",name])
    assert [json.loads(line)["event"] for line in output.splitlines()]==["started"]
    # docker logs 的 stderr 单独保留，绝不把运行失败当作 clean stopped。
    error=json.loads((evidence.parent/(direction+"-probe-logs.stderr")).read_bytes())
    assert error["stage"]==("structured_log_shutdown" if expect_red else "structured_log_worker")
    assert error["structured_logs_cleanup_failed"] and error["exit_code"]==1
    assert not any(error[k] for k in ["client_cleanup_failed","database_cleanup_failed","metrics_cleanup_failed"])
    port=event["address"].rsplit(":",1)[1]
    # 由仍存活的原生产者独立观察回环监听，未给故障宿主发送停止信号。
    command(direction+"-probe-listener-closed",["docker","exec",producer,"bash","-c",
        f"if (echo >/dev/tcp/127.0.0.1/{port}) 2>/dev/null; then exit 1; fi; echo closed"])
    tls.sessions(sql,direction+"-probe-mysql-closed","host_tls_two",False)
    current=sql(direction+"-probe-control",control_query).split("\t")
    assert current[1:]==held[1:]
    assert sql(direction+"-probe-business","SELECT v FROM rm_host_records WHERE id=1")=="11"
    undo=sql(direction+"-probe-undo",f"SELECT HEX(rollback_info) FROM undo_log WHERE xid=X'{phase['xid'].encode().hex()}' AND branch_id={phase['branch_id']} AND log_status=0")
    assert bytes.fromhex(undo)==(case/"tampered-undo.bin").read_bytes()
    journal=case/"journal/branches.log"
    assert journal.read_bytes()==(case/"pending-journal.bin").read_bytes()
    shutil.copyfile(journal,evidence/"probe-pending-journal.bin")
    assert (case/"journal/probe-events.jsonl").read_bytes()==b""
    save(evidence/"probe-result.json",dict(status="expected_red" if expect_red else "passed",pid=state["State"]["Pid"],
        exit_code=1,external_signal=expect_red,control=current,business_value=11,undo_preserved=True,journal_preserved=True,
        worker_stage=error["stage"]))
