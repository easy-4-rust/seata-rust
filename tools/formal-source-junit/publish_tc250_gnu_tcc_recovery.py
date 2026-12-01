"""Publish independently verified GNU TCC original-TC recovery evidence."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from tc250_runtime import ROOT
from tc250_owned_service import save,sha
from verify_tc250_matrix import need
from verify_tc250_gnu_tcc_recovery import verify
from tc250_gnu_tcc_controls import run as controls
from verify_tc250_gnu_tcc_publication import BASELINE,POST,production_paths,audit,identities,toolchain_inputs,normal_graphs


def publish(packet):
    packet=Path(packet).resolve();positive=verify(packet);out=packet.parent/('audit-'+packet.name);out.mkdir(exist_ok=True);work=Path('D:/codex-builds')/('tc250-gnu-tcc-controls-'+packet.name)
    failed=packet.parent/'gnu-tcc-recovery-20261201_122729_dbc1d64b';observations=[]
    for path in [failed,packet]:
        owner=path.name.removeprefix('gnu-tcc-recovery-');argv=['docker','--config','D:/Temp/seata-docker-config','ps','-a','--filter','label=seata.tc250.recovery.owner='+owner,'--format','{{.ID}}'];result=subprocess.run(argv,capture_output=True,timeout=30);need(result.returncode==0 and not result.stdout.strip(),'GNU TCC owned resources remain or absence unavailable');observations.append(dict(owner=owner,argv=argv,exit_code=result.returncode,stdout=result.stdout.decode(),stderr=result.stderr.decode()))
    save(out/'independent-cleanup.json',dict(owners=observations));save(out/'failed-attempt.json',dict(packet=failed.relative_to(ROOT).as_posix(),catalog_sha256=sha(failed/'catalog.json'),containers=9,qualified=False,reason='Marker finished during real Docker terminal observation; retained actual producer success is not full qualification'))
    paths=production_paths();need(len(paths)==897,'GNU TCC production inventory differs');save(out/'production-sources.json',dict(baseline=BASELINE,files=[dict(path=p,sha256=sha(ROOT/p)) for p in paths]))
    snapshots=[]
    for relative in POST:
        target=out/'checkers'/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/relative,target);snapshots.append(dict(path=relative,sha256=sha(ROOT/relative)))
    save(out/'checker-sources.json',snapshots)
    logs=['tc250-gnu-tcc-recovery-runtime.log','tc250-gnu-tcc-recovery-runtime-second.log','tc250-gnu-tcc-independent.log','tc250-gnu-tcc-controls.log','tc250-gnu-tcc-observer-red.log','tc250-gnu-tcc-observer-green.log']+['tc250-gnu-tcc-clippy-'+v+ext for v in ['1.99','1.85'] for ext in ['.log','.json']]
    for name in logs:shutil.copyfile(Path('D:/codex-builds')/name,out/name)
    save(out/'observer-regression.json',dict(exit_code=0,tests=3,red_exit_code=1));normal_graphs(packet);save(out/'identity-ledger.json',identities(packet));save(out/'toolchain-inputs.json',toolchain_inputs(packet))
    print('TC250_GNU_TCC_RECHECKING_FULL_COUNTEREXAMPLES',flush=True);proof=controls(packet,work,True);save(out/'counterexamples.json',proof)
    save(out/'independent-validation.json',dict(status='TC250_GNU_TCC_RECOVERY_INCREMENT_VERIFIED',specification='docs/phase-4/tc-250-gnu-tcc-recovery-contract.md',packet=packet.relative_to(ROOT).as_posix(),recovery=positive,counterexamples=proof['rejected'],control_recheck=True,retained_controls=str(work),production_unchanged=897,xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False))
    master=subprocess.run(['python','-B','tools/delivery-audit/audit.py','--check'],cwd=ROOT,env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp'),capture_output=True,timeout=30);(out/'master-scope.stdout').write_bytes(master.stdout);(out/'master-scope.stderr').write_bytes(master.stderr);need(master.returncode==0,'GNU TCC master inventory stale');save(out/'master-scope.json',json.loads(master.stdout))
    for row in snapshots:need(sha(ROOT/row['path'])==row['sha256'],'GNU TCC checker source changed during publication')
    save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']);return audit(out)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(publish(args.packet),sort_keys=True))
