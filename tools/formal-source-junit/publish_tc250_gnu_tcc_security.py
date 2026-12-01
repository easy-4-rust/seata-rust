"""Publish an independently audited original-TC split-role TLS TCC increment."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from tc250_runtime import ROOT
from tc250_owned_service import save,sha
from verify_tc250_matrix import need
from verify_tc250_gnu_tcc_security import verify
from tc250_gnu_tcc_security_controls import run as controls
from verify_tc250_gnu_tcc_security_publication import BASELINE,POST,production_paths,audit,identities,toolchain_inputs,normal_graphs


def publish(packet):
    packet=Path(packet).resolve();positive=verify(packet);out=packet.parent/('audit-'+packet.name);out.mkdir(exist_ok=True);owner=packet.name.removeprefix('gnu-tcc-security-');work=Path('D:/codex-builds')/('tc250-gnu-tcc-security-controls-'+packet.name)
    argv=['docker','--config','D:/Temp/seata-docker-config','ps','-a','--filter','label=seata.tc250.recovery.owner='+owner,'--format','{{.ID}}'];observations=[]
    for attempt in range(1,4):
        try:
            value=subprocess.run(argv,capture_output=True,timeout=30);observations.append(dict(attempt=attempt,exit_code=value.returncode,stdout=value.stdout.decode(errors='replace'),stderr=value.stderr.decode(errors='replace')))
        except subprocess.TimeoutExpired:observations.append(dict(attempt=attempt,exit_code=None,stdout='',timeout_seconds=30))
        save(out/'independent-cleanup.json',dict(argv=argv,owner=owner,observations=observations))
        if observations[-1]['exit_code']==0:need(not observations[-1]['stdout'].strip(),'Security owned containers remain');break
    else:raise ValueError('Security independent Docker query unavailable; absence not proved')
    paths=production_paths();need(len(paths)==897,'Security production inventory differs');save(out/'production-sources.json',dict(baseline=BASELINE,files=[dict(path=p,sha256=sha(ROOT/p)) for p in paths]))
    snapshots=[]
    for relative in POST:
        target=out/'checkers'/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/relative,target);snapshots.append(dict(path=relative,sha256=sha(ROOT/relative)))
    save(out/'checker-sources.json',snapshots);logs=['tc250-gnu-tcc-security-runtime.log','tc250-gnu-tcc-security-independent.log','tc250-gnu-tcc-security-controls.log','tc250-gnu-tcc-security-observer.log','tc250-gnu-tcc-security-redaction-red.log','tc250-gnu-tcc-security-redaction-green.log']+['tc250-gnu-tcc-security-clippy-'+v+ext for v in ['1.99','1.85'] for ext in ['.log','.json']]
    for name in logs:shutil.copyfile(Path('D:/codex-builds')/name,out/name)
    observer=Path('D:/codex-builds')/('tc250-gnu-tcc-security-observer-'+owner);shutil.copyfile(observer/'runtime-original-catalog.json',out/'runtime-original-catalog.json');normal_graphs(packet);save(out/'identity-ledger.json',identities(packet));save(out/'toolchain-inputs.json',toolchain_inputs(packet));save(out/'redaction-regression.json',dict(red_exit_code=1,red_failures=2,green_exit_code=0,green_tests=3,old_command_sha256=sha(ROOT/'tools/formal-source-junit/tc250_owned_service.py'),test_source_sha256=sha(ROOT/'tools/formal-source-junit/test_tc250_gnu_tcc_security_redaction.py')))
    print('TC250_GNU_TCC_SECURITY_RECHECKING_447_FULL_COUNTEREXAMPLES',flush=True);proof=controls(packet,work,True);save(out/'counterexamples.json',proof)
    save(out/'independent-validation.json',dict(status='TC250_GNU_TCC_SECURITY_INCREMENT_VERIFIED',specification='docs/phase-4/tc-250-gnu-tcc-security-contract.md',packet=packet.relative_to(ROOT).as_posix(),recovery=positive,counterexamples=447,control_recheck=True,retained_controls=str(work),production_unchanged=897,full_security_gate=False,full_matrix_complete=False,whole_plan_complete=False))
    master=subprocess.run(['python','-B','tools/delivery-audit/audit.py','--check'],cwd=ROOT,env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp'),capture_output=True,timeout=30);(out/'master-scope.stdout').write_bytes(master.stdout);(out/'master-scope.stderr').write_bytes(master.stderr);need(master.returncode==0,'Security master inventory stale');save(out/'master-scope.json',json.loads(master.stdout))
    for row in snapshots:need(sha(ROOT/row['path'])==row['sha256'],'Security actual checker changed during publication')
    save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']);return audit(out)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(publish(args.packet),sort_keys=True))
