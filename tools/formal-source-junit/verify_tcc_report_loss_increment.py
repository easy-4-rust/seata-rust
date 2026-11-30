"""Check report-loss scope, build logs, unchanged production sources and retained negatives."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tcc_binding_runtime import ROOT
from verify_linux_tcc_report_loss_host import verify


def need(ok,reason):
    if not ok:raise ValueError(reason)


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def validate(audit,controls=False):
    load=lambda p:json.loads(p.read_bytes())
    catalog=load(audit/'catalog.json')
    need(len({r['path'] for r in catalog})==len(catalog) and {r['path'] for r in catalog}=={p.relative_to(audit).as_posix() for p in audit.rglob('*') if p.is_file() and p.name!='catalog.json'},'Audit file coverage differs')
    for row in catalog:
        path=(audit/row['path']).resolve();need(path.is_relative_to(audit.resolve()) and sha(path)==row['sha256'],'Audit digest differs')
    config=load(audit/'increment.json');packet=(ROOT/config['packet']).resolve()
    need(packet.is_relative_to(ROOT.resolve()) and config['whole_plan_complete'] is False and config['full_host_gate'] is False,'Audit scope overstated')
    actual=verify(packet)
    for key,value in dict(globals=4,branches=8,context_reports=4,lost_report_responses=4,takeovers=2,components=10,probe_sessions=62).items():need(actual[key]==value,'Full live matrix differs')
    checks=load(audit/'checks.json')
    expected={(v,s) for v in ['199','185'] for s in ['native-tests','native-clippy','gnu-clippy']}
    need(len(checks)==6 and {(r['version'],r['scope']) for r in checks}==expected,'Required build checks missing')
    for row in checks:
        need(row['exit_code']==0 and sha(audit/(row['version']+'-'+row['scope']+'.log'))==row['sha256'],'Build/test log differs')
        if row['scope']=='native-tests':need(row['tests']==[22,0,5],'Native test population differs')
    equality=load(audit/'production-source-equality.json');rows=equality['files']
    need(equality['basis']=='78d7f4cd512fb906e91ad79e6e8f4574b3cde04b' and len(rows)==897,'Production baseline/inventory differs')
    raw=subprocess.check_output(['git','cat-file','--batch'],cwd=ROOT,input=''.join(equality['basis']+':'+r['path']+'\n' for r in rows).encode());cursor=0
    for row in rows:
        end=raw.index(b'\n',cursor);size=int(raw[cursor:end].split()[2]);cursor=end+1;original=raw[cursor:cursor+size];cursor+=size+1
        need(hashlib.sha256(original).hexdigest()==row['sha256']==sha(ROOT/row['path']),'Production source changed')
    negative=load(packet/'validation-controls.json');need(negative['rejected']==len(negative['controls'])==6,'Semantic controls missing')
    for row in negative['controls']:
        need(row['rejected'] is True and row['catalog_recomputed'] is True,'Semantic control not executed')
        if controls:
            retained=Path(negative['retained_work']).resolve();case=(retained/row['name']).resolve()
            need(retained.is_relative_to(Path('E:/codex-builds').resolve()) and case.is_relative_to(retained),'Invalid retained control path')
            try:verify(case)
            except ValueError as error:need(str(error)==row['reason'],'Semantic rejection reason differs')
            else:raise ValueError('Corrupt loss evidence accepted')
    return dict(status='verified',**actual,controls=6,production_files_unchanged=897,whole_plan_complete=False,full_workspace_rerun=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args()
    print(json.dumps(validate(args.audit,args.controls),sort_keys=True))
