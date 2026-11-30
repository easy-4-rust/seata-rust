"""Run both reporting policies and fault boundaries through the real normal GNU host."""
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
from tcc_binding_runtime import ROOT
from verify_linux_tcc_report_loss_host import verify
from tcc_report_loss_host_controls import run as controls


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def main():
    base=ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-report-faults'
    audit=base/'audit-20261201';audit.mkdir(exist_ok=True)
    config=dict(specification='docs/phase-4/mysql-rm-host-tcc-contract.md',packets=[],full_host_gate=False,whole_plan_complete=False)
    for mode,fault in itertools.product(['delayed','immediate'],['report_lost','report_cancel']):
        label=mode+'-'+fault
        print('RUNNING '+label,flush=True)
        args=[sys.executable,'-B',str(ROOT/'tools/formal-source-junit/linux_tcc_host.py'),'--direction','rollback','--context-report',mode,'--fault',fault]
        result=subprocess.run(args,cwd=ROOT,capture_output=True,timeout=600,env=os.environ|dict(TEMP='E:/codex-builds/linux-xa-preparation-20261130/tmp',TMP='E:/codex-builds/linux-xa-preparation-20261130/tmp'))
        (audit/(label+'.stdout')).write_bytes(result.stdout);(audit/(label+'.stderr')).write_bytes(result.stderr)
        if result.returncode:raise RuntimeError(label+': '+result.stderr.decode(errors='replace')[-2000:])
        packet=Path(result.stdout.decode().strip().splitlines()[-1]).resolve()
        if not packet.is_relative_to(base.resolve()):raise ValueError('Runtime evidence outside owned scope')
        positive=verify(packet)
        negative=controls(packet);save(packet/'validation-controls.json',negative)
        save(packet/'catalog.json',[dict(path=p.relative_to(packet).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        config['packets'].append(packet.relative_to(ROOT).as_posix());save(audit/'increment.json',config)
        # 只压缩已终态且 owner 标签无残留的本轮数据，保留原字节与失败现场。
        state=subprocess.run(['docker','--config','D:/Temp/seata-docker-config','ps','-a','-q','--filter','label=seata.tcc.linux.owner='+packet.name.rsplit('_',1)[1]],capture_output=True)
        if state.returncode or state.stdout.strip():raise RuntimeError('Owned runtime containers remain')
        for part in ['data','artifacts']:
            path=(Path('E:/codex-builds')/('linux-tcc-dynamic-'+packet.name)/part).resolve()
            if not path.is_relative_to(Path('E:/codex-builds').resolve()):raise ValueError('Invalid compression path')
            value=subprocess.run(['compact','/C','/S:'+str(path),'/I','/Q'],capture_output=True)
            if value.returncode:raise RuntimeError('Owned runtime compression failed')
        print('VERIFIED '+label+' '+json.dumps(positive,sort_keys=True),flush=True)
    print('FULL_REPORT_FAULT_MATRIX_VERIFIED',flush=True)


if __name__=='__main__':main()
