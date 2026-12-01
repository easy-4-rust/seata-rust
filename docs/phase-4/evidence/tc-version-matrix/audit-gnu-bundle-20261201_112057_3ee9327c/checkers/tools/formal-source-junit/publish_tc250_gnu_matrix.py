"""Publish an independently checked original-TC GNU combined matrix."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from tc250_runtime import ROOT
from tc250_owned_service import save,sha
from verify_tc250_gnu_matrix import verify
from verify_tc250_matrix import need
from tc250_gnu_controls import run as controls
from verify_tc250_gnu_publication import BASELINE,POST,production_paths,audit,branch_ledger,toolchain_inputs


def publish(packet):
    packet=Path(packet).resolve();positive=verify(packet);out=packet.parent/('audit-'+packet.name);out.mkdir(exist_ok=True)
    work=Path('D:/codex-builds')/('tc250-gnu-controls-'+packet.name)
    first=ROOT/'docs/phase-4/evidence/tc-version-matrix/gnu-normal-20261201_110956_33d1633d'
    save(out/'initial-failure.json',dict(packet=first.relative_to(ROOT).as_posix(),catalog_sha256=sha(first/'catalog.json'),counted_in_qualified_matrix=False))
    owners=[(ROOT/r['packet']).name.removeprefix('gnu-normal-').removeprefix('gnu-remainder-') for r in json.loads((packet/'assembly.json').read_bytes())['members']]+[first.name.removeprefix('gnu-normal-')]
    cleanup=[]
    for owner in owners:
        argv=['docker','--config','D:/Temp/seata-docker-config','ps','-a','--filter','label=seata.tc250.recovery.owner='+owner,'--format','{{.ID}}'];observations=[]
        for attempt in range(1,4):
            try:
                observed=subprocess.run(argv,capture_output=True,timeout=30);observations.append(dict(attempt=attempt,exit_code=observed.returncode,stdout=observed.stdout.decode(errors='replace'),stderr=observed.stderr.decode(errors='replace')))
            except subprocess.TimeoutExpired:observations.append(dict(attempt=attempt,exit_code=None,stdout='',timeout=True))
            if observations[-1]['exit_code']==0:need(not observations[-1]['stdout'].strip(),'GNU owned containers remain');break
        else:raise ValueError('GNU owner observation unavailable; absence not proved')
        cleanup.append(dict(owner=owner,argv=argv,observations=observations));save(out/'independent-cleanup.json',cleanup)
    selected=production_paths();need(len(selected)==897,'Recovery production inventory differs');save(out/'production-sources.json',dict(baseline=BASELINE,files=[dict(path=p,sha256=sha(ROOT/p)) for p in selected]))
    snapshots=[]
    for relative in POST:
        target=out/'checkers'/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/relative,target);snapshots.append(dict(path=relative,sha256=sha(ROOT/relative)))
    save(out/'checker-sources.json',snapshots)
    logs=['tc250-gnu-artifact-red.log','tc250-gnu-artifact-green.log','tc250-gnu-json-wait-red.log','tc250-gnu-json-wait-green.log','tc250-tcc-gnu-path-red.log','tc250-tcc-gnu-path-green-1.99.log','tc250-tcc-gnu-path-green-1.85.log','tc250-gnu-matrix-runtime.log','tc250-gnu-matrix-corrected.log','tc250-gnu-matrix-remainder.log','tc250-gnu-combined-independent.log','tc250-gnu-java-undo.log','tc250-gnu-controls.log']
    logs += ['tc250-gnu-clippy-'+component+'-'+version+'.log' for component in ['db','client'] for version in ['1.99','1.85']]
    logs += ['tc250-gnu-path-clippy-windows-'+version+'.log' for version in ['1.99','1.85']]
    for name in logs:shutil.copyfile(Path('D:/codex-builds')/name,out/name)
    save(out/'global-identities.json',branch_ledger(packet));save(out/'toolchain-inputs.json',toolchain_inputs(packet))
    print('TC250_GNU_RECHECKING_60_COUNTEREXAMPLES',flush=True)
    proof=controls(packet,work,True);save(out/'counterexamples.json',proof)
    save(out/'independent-validation.json',dict(status='TC250_GNU_MATRIX_INCREMENT_VERIFIED',specification='docs/phase-4/tc-250-gnu-matrix-contract.md',packet=packet.relative_to(ROOT).as_posix(),runtime=positive,counterexamples=60,control_recheck=True,retained_controls=str(work),production_unchanged=897,java_undo_cases=12,recovery_matrix_complete=False,full_matrix_complete=False,whole_plan_complete=False))
    master=subprocess.run(['python','-B','tools/delivery-audit/audit.py','--check'],cwd=ROOT,env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp'),capture_output=True,timeout=30)
    (out/'master-scope.stdout').write_bytes(master.stdout);(out/'master-scope.stderr').write_bytes(master.stderr);need(master.returncode==0,'Recovery master inventory stale');save(out/'master-scope.json',json.loads(master.stdout))
    for row in snapshots:need(sha(ROOT/row['path'])==row['sha256'],'Recovery checker source changed during publication')
    save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'])
    return audit(out)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(publish(args.packet),sort_keys=True))
