"""Resume verified TCC certificate profiles without replaying completed transactions."""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import sys
from tcc_binding_runtime import ROOT
from verify_tcc_certificates import verify
from tcc_certificates_controls import run as controls

BASE=ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-certificates'


def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')


def recompress(packet,audit,policy):
    label='seata.tcc.linux.owner='+packet.name
    result=subprocess.run(['docker','--config','D:/Temp/seata-docker-config','ps','-a','-q','--filter','label='+label],capture_output=True,check=True);assert not result.stdout.strip()
    work=Path(json.loads((packet/'artifacts.json').read_bytes())['actor-199']['path']).parent.parent
    assert work.resolve().is_relative_to(Path('D:/codex-builds').resolve())
    stack=[work/'data',work/'artifacts'];rows=[]
    while stack:
        for p in stack.pop().iterdir():
            state=p.lstat()
            if state.st_file_attributes&0x400:continue
            if stat.S_ISDIR(state.st_mode):stack.append(p)
            elif stat.S_ISREG(state.st_mode):
                assert p.resolve().is_relative_to(work.resolve())
                rows.append(dict(path=p.relative_to(work).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
    for i in range(0,len(rows),20):
        result=subprocess.run(['compact','/C','/F','/I','/Q']+[str(work/r['path']) for r in rows[i:i+20]],capture_output=True);assert result.returncode==0
    for row in rows:assert hashlib.sha256((work/row['path']).read_bytes()).hexdigest()==row['sha256']
    save(audit/(policy+'-runtime-recompression.json'),dict(owner_label=label,remaining=[],files=rows))


def main(policies,audit_only=False):
    audit=BASE/'audit-20261201';audit.mkdir(exist_ok=True);target=audit/'increment.json'
    config=json.loads(target.read_bytes()) if target.exists() else dict(specification='docs/phase-4/mysql-rm-host-tcc-certificates-contract.md',packets=[],whole_plan_complete=False,full_host_gate=False,full_security_gate=False)
    seen={json.loads((ROOT/p/'result.json').read_bytes())['context_report'] for p in config['packets']}
    for policy in policies:
        if policy in seen:continue
        stdout=audit/(policy+'.stdout');reused=stdout.exists() and bool(stdout.read_bytes().strip())
        if not reused:
            assert not audit_only,'Certificate runtime packet missing'
            run=subprocess.run([sys.executable,'-B','tools/formal-source-junit/linux_tcc_host.py','--certificate-rotation','--credential-rotation','--secure-tcc','--tc-mtls','--context-report',policy,'--work-root','D:/codex-builds'],cwd=ROOT,capture_output=True,timeout=1500)
            stdout.write_bytes(run.stdout);(audit/(policy+'.stderr')).write_bytes(run.stderr)
            if run.returncode:raise RuntimeError(policy+': '+run.stderr.decode(errors='replace')[-2500:])
        packet=Path(stdout.read_bytes().decode().strip().splitlines()[-1]).resolve();assert packet.is_relative_to(BASE.resolve())
        result=json.loads((packet/'result.json').read_bytes());assert result['context_report']==policy and result['globals']==8 and result['credential_rotation'] is True and result['certificate_rotation'] is True
        positive=verify(packet);path=packet/'validation-controls.json'
        negative=json.loads(path.read_bytes()) if path.exists() else controls(packet)
        assert negative['baseline']==positive and negative['rejected']==33
        save(path,negative);save(packet/'independent-validation.json',positive)
        save(packet/'catalog.json',[dict(path=p.relative_to(packet).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        config['packets'].append(packet.relative_to(ROOT).as_posix());save(target,config)
        recompress(packet,audit,policy)
        print('VERIFIED '+policy+' '+json.dumps(positive,sort_keys=True)+' controls=33 reused='+str(reused),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--policy',choices=['delayed','immediate']);parser.add_argument('--audit-only',action='store_true');args=parser.parse_args();main([args.policy] if args.policy else ['delayed','immediate'],args.audit_only)
