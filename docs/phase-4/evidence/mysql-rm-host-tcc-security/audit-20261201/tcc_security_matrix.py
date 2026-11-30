"""Run secure normal-TCC-host commit/rollback/takeover with original Java TC."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tcc_binding_runtime import ROOT
from tcc_report_reject_matrix import compress_owned
from verify_linux_tcc_security import verify
from tcc_security_controls import run as controls


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def main():
    base=ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-security';audit=base/'audit-20261201';audit.mkdir(exist_ok=True)
    config=dict(specification='docs/phase-4/mysql-rm-host-tcc-security-contract.md',packets=[],full_host_gate=False,whole_plan_complete=False)
    for mode in ['delayed','immediate']:
        print('RUNNING '+mode,flush=True)
        args=[sys.executable,'-B',str(ROOT/'tools/formal-source-junit/linux_tcc_host.py'),'--context-report',mode,'--secure-tcc','--work-root','D:/codex-builds']
        result=subprocess.run(args,cwd=ROOT,capture_output=True,timeout=900)
        (audit/(mode+'.stdout')).write_bytes(result.stdout);(audit/(mode+'.stderr')).write_bytes(result.stderr)
        if result.returncode:raise RuntimeError(mode+': '+result.stderr.decode(errors='replace')[-2500:])
        packet=Path(result.stdout.decode().strip().splitlines()[-1]).resolve()
        if not packet.is_relative_to(base.resolve()):raise ValueError('Security evidence escaped scope')
        actual=verify(packet)
        compress_owned(Path('D:/codex-builds')/('linux-tcc-dynamic-'+packet.name),packet.name.rsplit('_',1)[1])
        negative=controls(packet);save(packet/'validation-controls.json',negative)
        save(packet/'catalog.json',[dict(path=p.relative_to(packet).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        config['packets'].append(packet.relative_to(ROOT).as_posix());save(audit/'increment.json',config)
        print('VERIFIED '+mode+' '+json.dumps(actual,sort_keys=True),flush=True)
    print('SECURE_TCC_BASELINE_MATRIX_VERIFIED',flush=True)


if __name__=='__main__':main()
