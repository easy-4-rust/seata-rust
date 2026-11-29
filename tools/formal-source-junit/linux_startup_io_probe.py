"""Real regular-file EFBIG before the original TC TM registration is released."""
import json,shutil,time
from pathlib import Path


def run(work,case,evidence,direction,phase,held,control_query,settings,client,binary,db,tc,producer,token,image,
        relay,create,command,save,sql,live,inspect,wait,wait_json,password,metrics_token,expect_red):
    wait_json(case,"log-probe-barrier.json",producer)
    logs=case/"startup-io-logs";logs.mkdir()
    command(direction+"-io-owner",["docker","exec",tc,"chown","65532:65532",f"/runtime/{direction}/branches.log",f"/runtime/{direction}/startup-io-logs"])
    document=json.loads(json.dumps(client));document.update(roles="tm_and_rm",startup_timeout_ms=60000)
    document["network"]["registration_timeout_ms"]=60000
    host=json.loads(json.dumps(settings));host["database"]["user"]="startup_io_host"
    host["journal"]["path"]="/journal/branches.log"
    host["structured_logs"]=dict(path="/log-out/events.jsonl",capacity=256,maximum_record_bytes=8192,
        maximum_file_bytes=8388608,records_per_sync=16,sync_interval_ms=100,shutdown_timeout_ms=5000)
    save(case/"io-client.json",document);save(case/"io-host.json",host)
    name="linux-startup-io-"+direction+"-"+token.lower()
    relay.arm();before=len(relay.events)
    script=f"trap '' XFSZ; exec /b/{binary.name} --client-config /runtime/{direction}/io-client.json --host-config /runtime/{direction}/io-host.json"
    create(name,image,["--network","container:"+db,"--user","65532:65532","--cap-drop","ALL",
        "--security-opt","no-new-privileges:true","--read-only","--pids-limit","128","--ulimit","fsize=0:0",
        "--tmpfs","/journal:rw,nosuid,nodev,noexec,uid=65532,gid=65532,mode=0700,size=1048576",
        "--mount",f"type=bind,source={binary.parent},target=/b,readonly",
        "--mount",f"type=bind,source={work/'runtime'},target=/runtime,readonly",
        "--mount",f"type=bind,source={case/'branches.log'},target=/journal/branches.log",
        "--mount",f"type=bind,source={logs},target=/log-out",
        "-e","SEATA_HOST_PASSWORD="+password,"-e","SEATA_HOST_TOKEN="+metrics_token,"--entrypoint","/bin/bash"],["-c",script])
    wait(lambda:relay.held_ready.is_set(),name,10)
    wait(lambda:any(e.get("payload_type")==104 and e["sequence"]>before for e in relay.events),name,10)
    running=live(name);save(evidence/"io-running.json",running)
    command(direction+"-io-kernel",["docker","exec",name,"sh","-c","cat /proc/1/limits; cat /proc/1/status; ls -l /proc/1/fd; cat /proc/net/tcp"])
    assert command(direction+"-io-before-logs",["docker","logs",name])==b""
    (case/"capacity-host-ready").write_text("RM ready and original TM reply held; release database row\n")
    wait_json(case,"log-probe-released.json",producer)
    # 原 TC 可能仍在等待已强杀的前代 RM 的 15 秒响应预算，保留真实超时与后续重试。
    wait(lambda:any(e.get("payload_type") in [4,6] and e["sequence"]>before for e in relay.events),name,25)
    time.sleep(2)
    assert live(name)["State"]["Pid"]==running["State"]["Pid"]
    assert command(direction+"-io-held-logs",["docker","logs",name])==b""
    clock=int(command(direction+"-io-release-clock",["docker","exec",tc,"date","+%s%3N"]).strip())
    save(evidence/"io-held-reply.json",relay.held)
    relay.release_tm(clock)
    assert command(direction+"-io-exit",["docker","wait",name],timeout=20).strip()==b"1"
    final=inspect(name);save(evidence/"io-stopped.json",final)
    assert not final["State"]["Running"] and not final["State"]["OOMKilled"] and final["State"]["ExitCode"]==1
    assert command(direction+"-io-logs",["docker","logs",name])==b""
    error=json.loads((evidence.parent/(direction+"-io-logs.stderr")).read_bytes())
    assert error["stage"]=="structured_log_worker" and error["structured_logs_cleanup_failed"]
    assert not any(error[k] for k in ["client_cleanup_failed","database_cleanup_failed","metrics_cleanup_failed"])
    if expect_red:assert "structured_log_io" not in error
    else:
        io=error["structured_log_io"]
        assert io["os_error"]==27 and io["stage"] in ["write","flush"]
        assert 0<io["observed_unix_millis"]<clock
        assert io["written_records"]==io["synchronized_records"]==io["written_bytes"]==0
    wait(lambda:sql(direction+"-io-closed-"+str(time.monotonic_ns()),"SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_USER='startup_io_host'")=="0",None,10)
    current=sql(direction+"-io-control",control_query).split("\t");assert current[1:]==held[1:]
    assert sql(direction+"-io-business","SELECT v FROM rm_host_records WHERE id=1")=="11"
    undo=sql(direction+"-io-undo",f"SELECT HEX(rollback_info) FROM undo_log WHERE xid=X'{phase['xid'].encode().hex()}' AND branch_id={phase['branch_id']} AND log_status=0")
    assert bytes.fromhex(undo)==(case/"tampered-undo.bin").read_bytes()
    assert (case/"branches.log").read_bytes()==(case/"pending-journal.bin").read_bytes()
    shutil.copyfile(case/"branches.log",evidence/"io-pending-journal.bin")
    assert (logs/"events.jsonl").read_bytes()==b"";shutil.copyfile(logs/"events.jsonl",evidence/"io-events.jsonl")
    command(direction+"-io-file-mode",["docker","exec",tc,"stat","-c","%a %u %g",f"/runtime/{direction}/startup-io-logs/events.jsonl"])
    save(evidence/"io-result.json",dict(status="expected_red" if expect_red else "passed",pid=running["State"]["Pid"],
        exit_code=1,release_linux_unix_millis=clock,no_started=True,no_external_signal=True,
        pending_undo_business_preserved=True,control=current))
