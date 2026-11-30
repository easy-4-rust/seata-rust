"""Own two existing bounded RM/TM observers without synthetic readiness connections."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[2]


class XaFaultRelay:
    def __init__(self,evidence,work,rm_port,tm_port,upstream,mode,env):
        self.evidence=evidence;self.stop_file=work/'proxy.stop';self.processes=[];self.closed=False
        try:
            for role,port in [('RM',rm_port),('TM',tm_port)]:
                args=[sys.executable,'-B',str(ROOT/'tools/formal-rm-java/rm_proxy.py'),
                    '--listen-port',str(port),'--upstream-port',str(upstream),'--events',str(evidence/(role+'-frames.jsonl')),
                    '--stop-file',str(self.stop_file),'--role',role,'--mode',mode if role=='RM' else 'basic','--run-seconds','180']
                process=subprocess.Popen(args,cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
                self.processes.append((role,process,args))
        except BaseException:
            self.close(require_success=False)
            raise
        (evidence/'proxy-processes.json').write_text(json.dumps([dict(role=r,pid=p.pid,args=a) for r,p,a in self.processes],indent=2)+'\n',encoding='utf-8')

    def start(self):
        deadline=time.monotonic()+10
        try:
            for role,process,_ in self.processes:
                path=self.evidence/(role+'-frames.jsonl')
                while True:
                    assert process.poll() is None,('owned proxy exited before readiness',role)
                    if path.exists():
                        lines=path.read_bytes().splitlines()
                        if lines:
                            try:ready=json.loads(lines[0])
                            except ValueError:ready=None
                            if ready is not None:
                                assert ready['event']=='ready' and ready['pid']==process.pid and ready['role']==role
                                break
                    assert time.monotonic()<deadline,('owned proxy readiness deadline',role)
                    time.sleep(.02)
        except BaseException:
            self.close(require_success=False)
            raise

    def close(self,require_success=True):
        if self.closed:return
        self.closed=True;self.stop_file.write_bytes(b'stop\n');rows=[]
        for role,process,_ in self.processes:
            try:stdout,stderr=process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill();stdout,stderr=process.communicate(timeout=5)
            (self.evidence/(role+'-proxy.stdout')).write_bytes(stdout)
            (self.evidence/(role+'-proxy.stderr')).write_bytes(stderr)
            rows.append(dict(role=role,pid=process.pid,exit_code=process.returncode,stopped=process.poll() is not None))
        (self.evidence/'proxy-cleanup.json').write_text(json.dumps(rows,indent=2)+'\n',encoding='utf-8')
        if require_success:assert all(row['exit_code']==0 and row['stopped'] for row in rows),rows
