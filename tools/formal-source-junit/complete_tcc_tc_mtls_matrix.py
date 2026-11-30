"""Preserve completed runtime packets and apply independent reviewed mTLS validation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tcc_binding_runtime import ROOT
from tcc_tc_mtls_review_controls import run as controls
from verify_tcc_tc_mtls_runtime import verify


def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')


def main(policies):
    base=ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-tc-mtls';audit=base/'audit-20261201';audit.mkdir(exist_ok=True)
    path=audit/'increment.json';config=json.loads(path.read_bytes()) if path.exists() else dict(specification='docs/phase-4/mysql-rm-host-tcc-tc-mtls-contract.md',packets=[],whole_plan_complete=False,full_host_gate=False,full_security_gate=False)
    config['independent_checker']='verify_tcc_tc_mtls_runtime.py'
    seen={json.loads((ROOT/name/'result.json').read_bytes())['context_report'] for name in config['packets']}
    for policy in policies:
        if policy in seen:continue
        packet=None;stdout=audit/(policy+'.stdout')
        if stdout.exists() and stdout.read_bytes().strip():
            candidate=Path(stdout.read_bytes().decode().strip().splitlines()[-1])
            if candidate.resolve().is_relative_to(base.resolve()) and (candidate/'result.json').exists():
                result=json.loads((candidate/'result.json').read_bytes())
                if result['globals']==8 and result['context_report']==policy and result.get('tc_mtls') is True:packet=candidate.resolve()
        reused=packet is not None
        if packet is None:
            print('RUNNING '+policy,flush=True)
            result=subprocess.run([sys.executable,'-B','tools/formal-source-junit/linux_tcc_host.py','--context-report',policy,'--secure-tcc','--tc-mtls','--work-root','E:/codex-builds'],cwd=ROOT,capture_output=True,timeout=1200,env=os.environ|dict(CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2',TEMP='D:/Temp',TMP='D:/Temp'))
            stdout.write_bytes(result.stdout);(audit/(policy+'.stderr')).write_bytes(result.stderr)
            if result.returncode:raise RuntimeError(policy+': '+result.stderr.decode(errors='replace')[-1800:])
            packet=Path(result.stdout.decode().strip().splitlines()[-1]).resolve()
        assert packet.is_relative_to(base.resolve());positive=verify(packet);negative=controls(packet);save(packet/'validation-controls.json',negative)
        save(packet/'catalog.json',[dict(path=p.relative_to(packet).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        config['packets'].append(packet.relative_to(ROOT).as_posix());save(path,config)
        token=packet.name;r=subprocess.run(['docker','--config','D:/Temp/seata-docker-config','ps','-a','-q','--filter','label=seata.tcc.linux.owner='+token],capture_output=True);assert r.returncode==0 and not r.stdout.strip()
        work=Path('E:/codex-builds')/('linux-tcc-dynamic-'+token);rows=[]
        for part in ['data','artifacts']:
            for p in (work/part).rglob('*'):
                m=p.lstat()
                if m.st_file_attributes&0x400 or not stat.S_ISREG(m.st_mode):continue
                assert p.resolve().is_relative_to(work.resolve());before=hashlib.sha256(p.read_bytes()).hexdigest();r=subprocess.run(['compact','/C','/F','/I','/Q',str(p)],capture_output=True);assert r.returncode==0 and hashlib.sha256(p.read_bytes()).hexdigest()==before;rows.append(dict(path=p.relative_to(work).as_posix(),sha256=before))
        save(audit/(policy+'-runtime-recompression.json'),dict(owner_label='seata.tcc.linux.owner='+token,remaining=[],files=rows,runtime_packet_reused_without_transaction_rerun=reused))
        print('VERIFIED '+policy+' '+json.dumps(positive,sort_keys=True)+' controls='+str(negative['rejected'])+' reused='+str(reused),flush=True)
    print('REVIEWED_TCC_TC_MTLS_MATRIX_VERIFIED',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--policy',choices=['delayed','immediate']);args=parser.parse_args();main([args.policy] if args.policy else ['delayed','immediate'])
