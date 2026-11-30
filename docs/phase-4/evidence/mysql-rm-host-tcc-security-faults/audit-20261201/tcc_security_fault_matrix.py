"""Run six frozen-source secure report-fault profiles with the original TC."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
from tcc_binding_runtime import ROOT
from tcc_security_fault_controls import run as controls
from verify_linux_tcc_security import verify


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def main(policies,faults):
    base=ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-security-faults'
    audit=base/'audit-20261201';audit.mkdir(parents=True,exist_ok=True)
    config_path=audit/'increment.json'
    config=json.loads(config_path.read_bytes()) if config_path.exists() else dict(specification='docs/phase-4/mysql-rm-host-tcc-security-faults-contract.md',packets=[],whole_plan_complete=False,full_host_gate=False,full_security_gate=False)
    existing={(json.loads((ROOT/name/'result.json').read_bytes())['context_report'],json.loads((ROOT/name/'result.json').read_bytes())['report_fault']) for name in config['packets']}
    for policy,fault in itertools.product(policies,faults):
        if (policy,fault) in existing:continue
        label=policy+'-'+fault
        print('RUNNING '+label,flush=True)
        args=[sys.executable,'-B',str(ROOT/'tools/formal-source-junit/linux_tcc_host.py'),'--direction','rollback','--context-report',policy,'--fault',fault,'--secure-tcc','--work-root','E:/codex-builds']
        result=subprocess.run(args,cwd=ROOT,capture_output=True,timeout=900,env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp'))
        (audit/(label+'.stdout')).write_bytes(result.stdout);(audit/(label+'.stderr')).write_bytes(result.stderr)
        if result.returncode:raise RuntimeError(label+': '+result.stderr.decode(errors='replace')[-1800:])
        packet=Path(result.stdout.decode().strip().splitlines()[-1]).resolve()
        if not packet.is_relative_to(base.resolve()):raise ValueError('Unexpected joint evidence path')
        positive=verify(packet)
        negative=controls(packet);save(packet/'validation-controls.json',negative)
        save(packet/'catalog.json',[dict(path=p.relative_to(packet).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        config['packets'].append(packet.relative_to(ROOT).as_posix());save(config_path,config)
        print('VERIFIED '+label+' '+json.dumps(positive,sort_keys=True)+' controls='+str(negative['rejected']),flush=True)
    print('REQUESTED_SECURE_FAULT_PROFILES_VERIFIED',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--policy',choices=['delayed','immediate']);parser.add_argument('--fault',choices=['report_lost','report_cancel','report_reject']);args=parser.parse_args()
    main([args.policy] if args.policy else ['delayed','immediate'],[args.fault] if args.fault else ['report_lost','report_cancel','report_reject'])
