"""Check the full immediate/deferred loss/cancellation matrix and retained semantic negatives."""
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
    config=load(audit/'increment.json')
    need(config['whole_plan_complete'] is False and config['full_host_gate'] is False,'Audit scope overstated')
    totals=dict(globals=0,branches=0,context_reports=0,lost_report_responses=0,cancelled_report_waits=0,takeovers=0,components=0,probe_sessions=0,health_transitions=0,controls=0)
    seen=set()
    for name in config['packets']:
        packet=(ROOT/name).resolve();need(packet.is_relative_to(ROOT.resolve()),'Packet outside repository')
        result=load(packet/'result.json');key=(result['context_report'],result['report_fault'])
        need(key not in seen,'Reporting fault combination duplicated');seen.add(key)
        actual=verify(packet)
        for field,value in actual.items():
            if field in totals:totals[field]+=value
        negative=load(packet/'validation-controls.json');need(negative['rejected']==len(negative['controls'])==6,'Semantic controls missing')
        for row in negative['controls']:
            need(row['rejected'] is True and row['catalog_recomputed'] is True,'Semantic control not executed')
            if controls:
                retained=Path(negative['retained_work']).resolve();case=(retained/row['name']).resolve()
                need(retained.is_relative_to(Path('E:/codex-builds').resolve()) and case.is_relative_to(retained),'Invalid retained control path')
                try:verify(case)
                except ValueError as error:need(str(error)==row['reason'],'Semantic rejection reason differs')
                else:raise ValueError('Corrupt reporting-fault evidence accepted')
        totals['controls']+=negative['rejected']
    need(seen=={(mode,fault) for mode in ['delayed','immediate'] for fault in ['report_lost','report_cancel']},'Full reporting policy/fault matrix missing')
    need(totals==dict(globals=16,branches=32,context_reports=16,lost_report_responses=16,cancelled_report_waits=8,takeovers=8,components=40,probe_sessions=248,health_transitions=64,controls=24),'Full runtime totals differ')
    checks=load(audit/'checks.json')
    expected={(v,s) for v in ['199','185'] for s in ['native-tests','native-clippy','gnu-clippy']}
    need(len(checks)==6 and {(r['version'],r['scope']) for r in checks}==expected,'Required build checks missing')
    for row in checks:
        need(row['exit_code']==0 and sha(audit/(row['version']+'-'+row['scope']+'.log'))==row['sha256'],'Build/test log differs')
        if row['scope']=='native-tests':need(row['tests']==[22,0,5],'Native test population differs')
    equality=load(audit/'production-source-equality.json');rows=equality['files']
    need(equality['basis']=='8b7067bac7c48744c9876f9b0b2e90354bd2dbd8' and len(rows)==897,'Production baseline/inventory differs')
    tracked=subprocess.check_output(['git','ls-tree','-r','--name-only',equality['basis']],cwd=ROOT).decode().splitlines()
    expected={p for p in tracked if (p in ['Cargo.toml','Cargo.lock'] or p.startswith(('crates/','examples/','third_party/'))) and (p=='Cargo.lock' or Path(p).name=='Cargo.toml' or ('/src/' in p and p.endswith('.rs')))}
    need(len({r['path'] for r in rows})==897 and {r['path'] for r in rows}==expected,'Production inventory coverage differs')
    raw=subprocess.check_output(['git','cat-file','--batch'],cwd=ROOT,input=''.join(equality['basis']+':'+r['path']+'\n' for r in rows).encode());cursor=0
    for row in rows:
        end=raw.index(b'\n',cursor);size=int(raw[cursor:end].split()[2]);cursor=end+1;original=raw[cursor:cursor+size];cursor+=size+1
        need(hashlib.sha256(original).hexdigest()==row['sha256']==sha(ROOT/row['path']),'Production source changed')
    return dict(status='verified',**totals,production_files_unchanged=897,whole_plan_complete=False,full_host_gate=False,full_workspace_rerun=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args()
    print(json.dumps(validate(args.audit,args.controls),sort_keys=True))
