"""Observe the same owned Windows native load and original TC until real exit."""
import json,subprocess,time
from pathlib import Path
from inventory_rebuilt import need,save


def run(argv,cwd,env,out,tc,timeout):
    child=None;samples=[];started=time.monotonic_ns()
    try:
        with (out/'client.stdout').open('wb') as stdout,(out/'client.stderr').open('wb') as stderr:
            child=subprocess.Popen(argv,cwd=cwd,env=env,stdout=stdout,stderr=stderr,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
            save(out/'owned-client.json',dict(pid=child.pid,tc_pid=tc.pid,argv=argv,started_monotonic_ns=started))
            while child.poll() is None:
                need(time.monotonic_ns()-started<timeout*1_000_000_000,'Owned sustained client deadline')
                need(tc.poll() is None,'Original TC exited while load remained live')
                need(b'panicked at' not in (out/'client.stderr').read_bytes(),'Native load worker panicked; stop the owned test instead of waiting on its barrier')
                script='Get-Process -Id '+str(child.pid)+','+str(tc.pid)+" | Select-Object Id,StartTime,WorkingSet64,PrivateMemorySize64,HandleCount,@{Name='ThreadCount';Expression={$_.Threads.Count}},@{Name='CpuMs';Expression={$_.TotalProcessorTime.TotalMilliseconds}} | ConvertTo-Json -Compress"
                value=subprocess.run(['powershell.exe','-NoProfile','-Command',script],cwd=cwd,env=env,
                                     capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
                if child.poll() is not None:break
                need(value.returncode==0,'Live process resource observation failed')
                rows=json.loads(value.stdout);rows=rows if isinstance(rows,list) else [rows]
                need({r['Id'] for r in rows}=={child.pid,tc.pid},'Owned native/TC PID observation differs')
                samples.append(dict(monotonic_ns=time.monotonic_ns(),processes=rows,
                    completed_rounds=len(list((out/'observations').glob('round-*.json')))))
                save(out/'resource-samples.json',samples)
                # 进程句柄等待保持所有权；采样等待不暂停原负载，也不重启子程序。
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:pass
        save(out/'owned-client-exit.json',dict(pid=child.pid,tc_pid=tc.pid,exit_code=child.returncode,
            finished_monotonic_ns=time.monotonic_ns(),samples=len(samples)))
        return subprocess.CompletedProcess(argv,child.returncode,(out/'client.stdout').read_bytes(),(out/'client.stderr').read_bytes())
    finally:
        if child is not None and child.poll() is None:
            child.kill();child.wait(timeout=15)
