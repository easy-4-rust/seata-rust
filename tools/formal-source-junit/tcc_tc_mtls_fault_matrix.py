"""Run or independently recover all six frozen-source TCC dual-TLS report faults."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tcc_binding_runtime import ROOT
from tcc_tc_mtls_fault_controls import run as controls
from verify_tcc_tc_mtls_fault_runtime import verify


def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')


def main(policies,faults):
    base=ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-tc-mtls-faults';audit=base/'audit-20261201';audit.mkdir(exist_ok=True)
    target=audit/'increment.json';config=json.loads(target.read_bytes()) if target.exists() else dict(specification='docs/phase-4/mysql-rm-host-tcc-tc-mtls-faults-contract.md',packets=[],whole_plan_complete=False,full_security_gate=False,full_host_gate=False)
    seen={(json.loads((ROOT/name/'result.json').read_bytes())['context_report'],json.loads((ROOT/name/'result.json').read_bytes())['report_fault']) for name in config['packets']}
    for policy,fault in itertools.product(policies,faults):
        if (policy,fault) in seen:continue
        label=policy+'-'+fault;packet=None;stdout=audit/(label+'.stdout')
        if stdout.exists() and stdout.read_bytes().strip():
            candidate=Path(stdout.read_bytes().decode().strip().splitlines()[-1])
            if candidate.resolve().is_relative_to(base.resolve()) and (candidate/'result.json').exists():
                r=json.loads((candidate/'result.json').read_bytes())
                if r['globals']==4 and r['context_report']==policy and r['report_fault']==fault and r['tc_mtls'] is True:packet=candidate.resolve()
        reused=packet is not None
        if packet is None:
            print('RUNNING '+label,flush=True)
            r=subprocess.run([sys.executable,'-B','tools/formal-source-junit/linux_tcc_host.py','--direction','rollback','--context-report',policy,'--secure-tcc','--tc-mtls','--fault',fault,'--work-root','D:/codex-builds'],cwd=ROOT,capture_output=True,timeout=1200,env=os.environ|dict(CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2',TEMP='D:/Temp',TMP='D:/Temp'))
            stdout.write_bytes(r.stdout);(audit/(label+'.stderr')).write_bytes(r.stderr)
            if r.returncode:raise RuntimeError(label+': '+r.stderr.decode(errors='replace')[-2000:])
            packet=Path(r.stdout.decode().strip().splitlines()[-1]).resolve()
        assert packet.is_relative_to(base.resolve());positive=verify(packet);negative=controls(packet);save(packet/'validation-controls.json',negative)
        save(packet/'catalog.json',[dict(path=p.relative_to(packet).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        config['packets'].append(packet.relative_to(ROOT).as_posix());save(target,config)
        token=packet.name;r=subprocess.run(['docker','--config','D:/Temp/seata-docker-config','ps','-a','-q','--filter','label=seata.tcc.linux.owner='+token],capture_output=True);assert r.returncode==0 and not r.stdout.strip()
        artifact=json.loads((packet/'artifacts.json').read_bytes())['actor-199'];work=Path(artifact['path']).parent.parent;assert work.resolve().is_relative_to(Path('D:/codex-builds').resolve());rows=[]
        for part in ['data','artifacts']:
            for p in (work/part).rglob('*'):
                m=p.lstat()
                if m.st_file_attributes&0x400 or not stat.S_ISREG(m.st_mode):continue
                assert p.resolve().is_relative_to(work.resolve());before=hashlib.sha256(p.read_bytes()).hexdigest();r=subprocess.run(['compact','/C','/F','/I','/Q',str(p)],capture_output=True);assert r.returncode==0 and hashlib.sha256(p.read_bytes()).hexdigest()==before;rows.append(dict(path=p.relative_to(work).as_posix(),sha256=before))
        save(audit/(label+'-runtime-recompression.json'),dict(owner_label='seata.tcc.linux.owner='+token,remaining=[],files=rows,reused_runtime=reused))
        print('VERIFIED '+label+' '+json.dumps(positive,sort_keys=True)+' controls='+str(negative['rejected'])+' reused='+str(reused),flush=True)
    print('REQUESTED_TCC_TC_MTLS_FAULT_PROFILES_VERIFIED',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--policy',choices=['delayed','immediate']);parser.add_argument('--fault',choices=['report_lost','report_cancel','report_reject']);args=parser.parse_args();main([args.policy] if args.policy else ['delayed','immediate'],[args.fault] if args.fault else ['report_lost','report_cancel','report_reject'])
