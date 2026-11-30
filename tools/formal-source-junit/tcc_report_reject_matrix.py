"""Real original-TC FailedStore responses with normal-host rollback/takeover."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tcc_binding_runtime import ROOT
from verify_linux_tcc_report_loss_host import verify
from tcc_report_loss_host_controls import run as controls


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def compress_owned(work,token):
    state=subprocess.run(['docker','--config','D:/Temp/seata-docker-config','ps','-a','-q','--filter','label=seata.tcc.linux.owner='+token],capture_output=True)
    if state.returncode or state.stdout.strip():raise RuntimeError('Owned runtime still present')
    work=work.resolve()
    if not work.is_relative_to(Path('D:/codex-builds').resolve()):raise ValueError('Unexpected retained runtime path')
    for part in ['data','artifacts']:
        for path in (work/part).rglob('*'):
            metadata=path.lstat()
            if metadata.st_file_attributes & 0x400 or not stat.S_ISREG(metadata.st_mode) or metadata.st_file_attributes & 0x800:continue
            if not path.resolve().is_relative_to(work):raise ValueError('Owned compression escaped runtime')
            result=subprocess.run(['compact','/C','/I','/Q',str(path)],capture_output=True)
            if result.returncode:raise RuntimeError('Owned byte-preserving compression failed')


def main():
    base=ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-report-reject';audit=base/'audit-20261201';audit.mkdir(exist_ok=True)
    config=dict(specification='docs/phase-4/mysql-rm-host-tcc-contract.md',packets=[],full_host_gate=False,whole_plan_complete=False)
    for mode in ['delayed','immediate']:
        print('RUNNING '+mode,flush=True)
        args=[sys.executable,'-B',str(ROOT/'tools/formal-source-junit/linux_tcc_host.py'),'--direction','rollback','--context-report',mode,'--fault','report_reject','--work-root','D:/codex-builds']
        result=subprocess.run(args,cwd=ROOT,capture_output=True,timeout=600,env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp'))
        (audit/(mode+'.stdout')).write_bytes(result.stdout);(audit/(mode+'.stderr')).write_bytes(result.stderr)
        if result.returncode:raise RuntimeError(mode+': '+result.stderr.decode(errors='replace')[-2000:])
        packet=Path(result.stdout.decode().strip().splitlines()[-1]).resolve()
        if not packet.is_relative_to(base.resolve()):raise ValueError('Unexpected runtime evidence')
        actual=verify(packet)
        compress_owned(Path('D:/codex-builds')/('linux-tcc-dynamic-'+packet.name),packet.name.rsplit('_',1)[1])
        negative=controls(packet,control_root=Path('D:/codex-builds'));save(packet/'validation-controls.json',negative)
        save(packet/'catalog.json',[dict(path=p.relative_to(packet).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        config['packets'].append(packet.relative_to(ROOT).as_posix());save(audit/'increment.json',config)
        print('VERIFIED '+mode+' '+json.dumps(actual,sort_keys=True),flush=True)
    print('FULL_REPORT_REJECTION_MATRIX_VERIFIED',flush=True)


if __name__=='__main__':main()
