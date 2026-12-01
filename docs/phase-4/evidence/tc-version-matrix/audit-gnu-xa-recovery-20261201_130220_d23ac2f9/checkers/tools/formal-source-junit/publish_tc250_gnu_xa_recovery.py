"""Publish independently verified GNU XA original-TC recovery evidence."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from tc250_runtime import ROOT
from tc250_owned_service import save,sha
from verify_tc250_matrix import need
from verify_tc250_gnu_xa_recovery import verify
from tc250_gnu_xa_controls import run as controls
from verify_tc250_gnu_xa_publication import BASELINE,POST,production_paths,audit,identities,toolchain_inputs,normal_graphs


def publish(packet):
    packet=Path(packet).resolve();positive=verify(packet);out=packet.parent/('audit-'+packet.name);out.mkdir(exist_ok=True);work=Path('D:/codex-builds')/('tc250-gnu-xa-controls-'+packet.name)
    owner=packet.name.removeprefix('gnu-xa-recovery-');argv=['docker','--config','D:/Temp/seata-docker-config','ps','-a','--filter','label=seata.tc250.recovery.owner='+owner,'--format','{{.ID}}'];absence=subprocess.run(argv,capture_output=True,timeout=30);need(absence.returncode==0 and not absence.stdout.strip(),'GNU XA owner absence unavailable or resources remain');save(out/'independent-cleanup.json',dict(owner=owner,argv=argv,exit_code=absence.returncode,stdout=absence.stdout.decode(),stderr=absence.stderr.decode()))
    paths=production_paths();need(len(paths)==897,'GNU XA production inventory differs');save(out/'production-sources.json',dict(baseline=BASELINE,files=[dict(path=p,sha256=sha(ROOT/p)) for p in paths]))
    snapshots=[]
    for relative in POST:
        target=out/'checkers'/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/relative,target);snapshots.append(dict(path=relative,sha256=sha(ROOT/relative)))
    save(out/'checker-sources.json',snapshots)
    logs=['tc250-gnu-xa-recovery-runtime.log','tc250-gnu-xa-independent.log','tc250-gnu-xa-controls.log']+['tc250-gnu-xa-clippy-'+role+'-'+version+ext for version in ['1.99','1.85'] for role in ['host','producer'] for ext in ['.log','.json']]
    for name in logs:shutil.copyfile(Path('D:/codex-builds')/name,out/name)
    normal_graphs(packet);save(out/'identity-ledger.json',identities(packet));save(out/'toolchain-inputs.json',toolchain_inputs(packet))
    print('TC250_GNU_XA_RECHECKING_FULL_COUNTEREXAMPLES',flush=True);proof=controls(packet,work,True);save(out/'counterexamples.json',proof)
    save(out/'independent-validation.json',dict(status='TC250_GNU_XA_RECOVERY_INCREMENT_VERIFIED',specification='docs/phase-4/tc-250-gnu-xa-recovery-contract.md',packet=packet.relative_to(ROOT).as_posix(),recovery=positive,counterexamples=proof['rejected'],control_recheck=True,retained_controls=str(work),production_unchanged=897,full_matrix_complete=False,whole_plan_complete=False))
    master=subprocess.run(['python','-B','tools/delivery-audit/audit.py','--check'],cwd=ROOT,env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp'),capture_output=True,timeout=30);(out/'master-scope.stdout').write_bytes(master.stdout);(out/'master-scope.stderr').write_bytes(master.stderr);need(master.returncode==0,'GNU XA master inventory stale');save(out/'master-scope.json',json.loads(master.stdout))
    for row in snapshots:need(sha(ROOT/row['path'])==row['sha256'],'GNU XA checker source changed during publication')
    save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']);return audit(out)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(publish(args.packet),sort_keys=True))
