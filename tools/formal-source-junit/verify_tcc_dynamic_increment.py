"""Verify the complete immediate/deferred host update increment without closing production gates."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tcc_binding_runtime import ROOT
from verify_linux_tcc_host import verify


def need(ok,reason):
    if not ok:raise ValueError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(audit,controls=False):
    load=lambda p:json.loads(p.read_bytes())
    catalog=load(audit/'catalog.json')
    need({r['path'] for r in catalog}=={p.relative_to(audit).as_posix() for p in audit.rglob('*') if p.is_file() and p.name!='catalog.json'},'Audit coverage differs')
    for row in catalog:
        path=(audit/row['path']).resolve();need(path.is_relative_to(audit.resolve()) and sha(path)==row['sha256'],'Audit digest differs')
    checks=load(audit/'checks.json')
    expected={(version,scope) for version in ['199','185'] for scope in ['native-tests','native-clippy','gnu-clippy']}
    need(len(checks)==6 and {(r['version'],r['scope']) for r in checks}==expected,'Required build/test checks missing')
    for row in checks:
        log=audit/(row['version']+'-'+row['scope']+'.log')
        need(row['exit_code']==0 and sha(log)==row['sha256'],'Build/test log differs or failed')
        if row['scope']=='native-tests':
            need(row['tests']==[22,0,5],'Native test population differs')
    config=load(audit/'increment.json');totals=dict(globals=0,branches=0,context_reports=0,takeovers=0,controls=0)
    modes=set()
    for name in config['packets']:
        packet=(ROOT/name).resolve();need(packet.is_relative_to(ROOT.resolve()),'Invalid packet path')
        mode=load(packet/'result.json')['context_report'];need(mode in ['immediate','delayed'] and mode not in modes,'Dynamic mode missing/duplicated');modes.add(mode)
        value=verify(packet)
        need(value['context_reports']==(16 if mode=='immediate' else 8),'Actual registered reports differ')
        for key in ['globals','branches','context_reports','takeovers']:totals[key]+=value[key]
        negative=load(packet/'validation-controls.json');need(negative['context_report']==mode and negative['rejected']==len(negative['controls'])==8,'Dynamic semantic controls missing')
        for row in negative['controls']:
            need(row['rejected'] is True and row['catalog_recomputed'] is True,'Unexecuted semantic control')
            if controls:
                retained=Path(negative['retained_work']).resolve();case=(retained/row['name']).resolve()
                need(retained.is_relative_to(Path('E:/codex-builds').resolve()) and case.is_relative_to(retained),'Invalid retained control path')
                try:verify(case)
                except ValueError as error:need(str(error)==row['reason'],'Control failed for unexpected reason')
                else:raise ValueError('Corrupt dynamic evidence accepted')
        totals['controls']+=negative['rejected']
    need(modes=={'immediate','delayed'} and totals==dict(globals=16,branches=32,context_reports=24,takeovers=8,controls=16),'Full dynamic host matrix missing')
    equality=load(audit/'production-source-equality.json');need(equality['basis']=='b07323bf25f4bfa12fc2ebfc028d8d00a37cc8b0','Unexpected production baseline')
    rows=equality['files'];need(len(rows)==897,'Production inventory differs')
    raw=subprocess.check_output(['git','cat-file','--batch'],cwd=ROOT,input=''.join(equality['basis']+':'+r['path']+'\n' for r in rows).encode());cursor=0
    for row in rows:
        end=raw.index(b'\n',cursor);size=int(raw[cursor:end].split()[2]);cursor=end+1;original=raw[cursor:cursor+size];cursor+=size+1
        need(hashlib.sha256(original).hexdigest()==row['sha256']==sha(ROOT/row['path']),'Production Rust/Cargo source changed')
    need(config['whole_plan_complete'] is False and config['full_host_gate'] is False,'Production scope overstated')
    return dict(status='verified',**totals,production_files_unchanged=897,full_workspace_rerun=False,full_host_gate=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args()
    print(json.dumps(validate(args.audit,args.controls),sort_keys=True))
