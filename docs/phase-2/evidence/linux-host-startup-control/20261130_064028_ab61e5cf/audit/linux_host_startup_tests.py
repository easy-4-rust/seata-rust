"""Run actual startup cleanup inside a live Linux runtime and query it externally."""
import hashlib
import json
import shutil
from pathlib import Path


def run(work,out,artifacts,db,token,image,create,command,live,wait_json,sql,password):
    case=work/"runtime/startup-tests";case.mkdir()
    evidence=out/"startup-tests";evidence.mkdir()
    binary=Path(artifacts["startup_control"]["path"])
    name="linux-host-startup-tests-"+token.lower()
    create(name,image,["--network","container:"+db,"--mount",f"type=bind,source={binary.parent},target=/b,readonly",
        "--mount",f"type=bind,source={work/'runtime'},target=/runtime","-e","SEATA_STARTUP_OUT=/runtime/startup-tests",
        "-e","SEATA_MYSQL_PASSWORD="+password,"-e","SEATA_STARTUP_TOKEN=startup-test-token-12345678901234567890",
        "--entrypoint","/b/"+binary.name],["--exact","owned_startup_cleanup_cases","--ignored","--nocapture"])
    result=wait_json(case,"passed.json",name)
    assert result["pid"]==1 and result["runtime_still_alive"] and len(result["cases"])==4
    state=live(name)
    # 在 Rust runtime 仍活着、根观察连接仍存在时进行独立管理查询。
    counts=sql("startup-independent-live-sessions","SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_USER='startup_control_host'; SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_USER='root'").splitlines()
    assert counts[0]=="0" and int(counts[1])>=3
    (evidence/"running.json").write_text(json.dumps(state,indent=2)+'\n')
    command("startup-live-process",["docker","exec",name,"sh","-c","cat /proc/1/stat; ls -l /proc/1/fd"])
    (case/"release").write_text("independent live-runtime account check completed\n")
    assert command("startup-test-exit",["docker","wait",name],timeout=15).strip()==b"0"
    logs=command("startup-test-logs",["docker","logs",name]);assert b"1 passed; 0 failed" in logs
    for p in case.rglob("*"):
        if p.is_file():
            dest=evidence/p.relative_to(case);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
    frame=(evidence/"registration_cancel/registration.bin").read_bytes()
    assert frame[:2]==b"\xda\xda" and int.from_bytes(frame[3:7],"big")==len(frame)
    head=int.from_bytes(frame[7:9],"big");assert int.from_bytes(frame[head:head+2],"big")==103
    (evidence/"verified.json").write_text(json.dumps(dict(status="passed",cases=4,external_live_runtime=True,
        runtime_user_sessions=0,root_observer_sessions=int(counts[1]),registration_type=103,
        registration_sha256=hashlib.sha256(frame).hexdigest()),indent=2)+'\n')
