"""Publish an independently checked original-TC TCC recovery increment."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from tc250_runtime import ROOT
from tc250_owned_service import save,sha
from verify_tc250_tcc_recovery import verify
from verify_tc250_matrix import need
from tc250_tcc_controls import run as controls
from verify_tc250_tcc_publication import BASELINE,POST,production_paths,audit


def publish(packet):
    packet=Path(packet).resolve();positive=verify(packet);out=packet.parent/('audit-'+packet.name);out.mkdir(exist_ok=True)
    owner=packet.name.removeprefix('tcc-recovery-');work=Path('D:/codex-builds')/('tc250-tcc-controls-'+packet.name)
    argv=['docker','--config','D:/Temp/seata-docker-config','ps','-a','--filter','label=seata.tc250.recovery.owner='+owner,'--format','{{.ID}}'];observations=[]
    for attempt in range(1,4):
        try:
            result=subprocess.run(argv,capture_output=True,timeout=30);observations.append(dict(attempt=attempt,exit_code=result.returncode,stdout=result.stdout.decode(errors='replace'),stderr=result.stderr.decode(errors='replace')))
        except subprocess.TimeoutExpired:observations.append(dict(attempt=attempt,exit_code=None,stdout='',timeout=True))
        save(out/'independent-cleanup.json',dict(owner=owner,argv=argv,observations=observations))
        if observations[-1]['exit_code']==0:need(not observations[-1]['stdout'].strip(),'Recovery owned containers remain');break
    else:raise ValueError('Recovery Docker observation unavailable; absence not proved')
    selected=production_paths();need(len(selected)==897,'Recovery production inventory differs');save(out/'production-sources.json',dict(baseline=BASELINE,files=[dict(path=p,sha256=sha(ROOT/p)) for p in selected]))
    snapshots=[]
    for relative in POST:
        target=out/'checkers'/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/relative,target);snapshots.append(dict(path=relative,sha256=sha(ROOT/relative)))
    save(out/'checker-sources.json',snapshots)
    logs=['tc250-tcc-replay-red.log','tc250-tcc-replay-green-1.99.log','tc250-tcc-names-red.log','tc250-tcc-names-green.log','tc250-tcc-recovery-runtime.log','tc250-tcc-recovery-corrected.log','tc250-tcc-recovery-independent.log','tc250-tcc-controls.log','tc250-tcc-clippy-199.log','tc250-tcc-clippy-185.log']
    for name in logs:shutil.copyfile(Path('D:/codex-builds')/name,out/name)
    shutil.copyfile(Path('D:/codex-builds')/('tc250-tcc-recovery-'+owner)/'data/auto.cnf',out/'mysql-auto.cnf')
    print('TC250_TCC_RECHECKING_167_COUNTEREXAMPLES',flush=True)
    proof=controls(packet,work,True);save(out/'counterexamples.json',proof)
    save(out/'independent-validation.json',dict(status='TC250_TCC_HOST_RECOVERY_INCREMENT_VERIFIED',specification='docs/phase-4/tc-250-tcc-recovery-contract.md',packet=packet.relative_to(ROOT).as_posix(),recovery=positive,counterexamples=167,control_recheck=True,retained_controls=str(work),checker_unit_passed=6,production_unchanged=897,xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False))
    master=subprocess.run(['python','-B','tools/delivery-audit/audit.py','--check'],cwd=ROOT,env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp'),capture_output=True,timeout=30)
    (out/'master-scope.stdout').write_bytes(master.stdout);(out/'master-scope.stderr').write_bytes(master.stderr);need(master.returncode==0,'Recovery master inventory stale');save(out/'master-scope.json',json.loads(master.stdout))
    for row in snapshots:need(sha(ROOT/row['path'])==row['sha256'],'Recovery checker source changed during publication')
    save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'])
    return audit(out)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(publish(args.packet),sort_keys=True))
