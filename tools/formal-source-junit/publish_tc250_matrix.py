"""Publish actual normal matrix checks while leaving recovery and full goals open."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from verify_tc250_matrix import verify,need,sha
from verify_tc250_publication import POST,BASELINE,audit as published_audit
from tc250_runtime import ROOT
from tc250_matrix_controls import run as controls


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def publish(packet):
    packet=Path(packet).resolve();out=packet.parent/('audit-'+packet.name);out.mkdir(exist_ok=True)
    positive=verify(packet);owner=packet.name.removeprefix('runtime-');work=Path('D:/codex-builds')/('tc250-normal-controls-'+packet.name)
    argv=['docker','--config','D:/Temp/seata-docker-config','ps','-a','--filter','label=seata.tc250.owner='+owner,'--format','{{.ID}}'];observations=[]
    for attempt in range(1,4):
        try:
            probe=subprocess.run(argv,capture_output=True,timeout=30);observations.append(dict(attempt=attempt,exit_code=probe.returncode,stdout=probe.stdout.decode(errors='replace'),stderr=probe.stderr.decode(errors='replace')))
        except subprocess.TimeoutExpired:observations.append(dict(attempt=attempt,exit_code=None,stdout='',timeout=True))
        save(out/'independent-cleanup.json',dict(argv=argv,owner=owner,observations=observations))
        if observations[-1]['exit_code']==0:
            need(not observations[-1]['stdout'].strip(),'TC250 owned containers remain');break
    else:raise ValueError('TC250 container absence could not be established')
    paths=subprocess.check_output(['git','ls-tree','-r','--name-only',BASELINE],cwd=ROOT).decode().splitlines()
    selected=sorted(p for p in paths if (p in ['Cargo.toml','Cargo.lock'] or p.startswith(('crates/','examples/','third_party/'))) and (p=='Cargo.lock' or Path(p).name=='Cargo.toml' or ('/src/' in p and p.endswith('.rs'))))
    need(len(selected)==897,'TC250 production inventory differs');save(out/'production-sources.json',dict(baseline=BASELINE,files=[dict(path=p,sha256=sha(ROOT/p)) for p in selected]))
    snapshots=[]
    for relative in POST:
        source=ROOT/relative;target=out/'checkers'/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target);snapshots.append(dict(path=relative,sha256=sha(source)))
    save(out/'checker-sources.json',snapshots)
    logs=['tc250-runtime-red.log','tc250-runtime-green.log','tc250-verifier-red.log','tc250-verifier-green.log','tc250-publication-red.log','tc250-publication-green.log','tc250-matrix-first-runtime.log','tc250-matrix-corrected-runtime.log','tc250-normal-independent-verification.log','tc250-client-oracle-preparation.log','tc250-java-undo-oracle.log','tc250-normal-controls-definition-red.log','tc250-normal-controls.log']
    logs += ['tc250-clippy-'+component+'-'+version+'.log' for component in ['db','client'] for version in ['1.99','1.85']]
    for name in logs:shutil.copyfile(Path('D:/codex-builds')/name,out/name)
    print('TC250_RECHECKING_29_COUNTEREXAMPLES',flush=True)
    proof=controls(packet,work,True);save(out/'counterexamples.json',proof)
    save(out/'independent-validation.json',dict(status='TC250_NORMAL_INCREMENT_VERIFIED',specification='docs/phase-4/tc-250-runtime-matrix-contract.md',packet=packet.relative_to(ROOT).as_posix(),normal=positive,retained_controls=str(work),counterexamples=29,control_recheck=True,java_undo_cases=12,production_unchanged=897,recovery_matrix_complete=False,full_matrix_complete=False,whole_plan_complete=False))
    master=subprocess.run(['python','-B','tools/delivery-audit/audit.py','--check'],cwd=ROOT,env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp'),capture_output=True,timeout=30)
    (out/'master-scope.stdout').write_bytes(master.stdout);(out/'master-scope.stderr').write_bytes(master.stderr);need(master.returncode==0,'TC250 master inventory stale')
    need(json.loads(master.stdout)['whole_plan_complete'] is False,'TC250 full plan scope overstated')
    for row in snapshots:need(sha(ROOT/row['path'])==row['sha256'],'TC250 checker changed during publication')
    save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'])
    return published_audit(out)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(publish(args.packet),sort_keys=True))
