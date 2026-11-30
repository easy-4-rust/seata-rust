"""Check original-TC FailedStore classification, prior-context callbacks and normal-host takeover."""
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
    totals=dict(globals=0,branches=0,context_reports=0,lost_report_responses=0,cancelled_report_waits=0,definite_report_rejections=0,takeovers=0,components=0,probe_sessions=0,health_transitions=0,controls=0)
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
                need(retained.is_relative_to(Path('D:/codex-builds').resolve()) and case.is_relative_to(retained),'Invalid retained control path')
                try:verify(case)
                except ValueError as error:need(str(error)==row['reason'],'Semantic rejection reason differs')
                else:raise ValueError('Corrupt reporting-fault evidence accepted')
        totals['controls']+=negative['rejected']
    need(seen=={(mode,'report_reject') for mode in ['delayed','immediate']},'Full reporting policy/fault matrix missing')
    need(totals==dict(globals=8,branches=16,context_reports=8,lost_report_responses=0,cancelled_report_waits=0,definite_report_rejections=8,takeovers=4,components=20,probe_sessions=124,health_transitions=32,controls=12),'Full runtime totals differ')
    checks=load(audit/'checks.json')
    expected={(v,s) for v in ['199','185'] for s in ['native-tests','native-clippy','gnu-clippy']}
    need(len(checks)==6 and {(r['version'],r['scope']) for r in checks}==expected,'Required build checks missing')
    for row in checks:
        need(row['exit_code']==0 and sha(audit/(row['version']+'-'+row['scope']+'.log'))==row['sha256'],'Build/test log differs')
        if row['scope']=='native-tests':need(row['tests']==[22,0,5],'Native test population differs')
    equality=load(audit/'production-source-equality.json');rows=equality['files']
    need(equality['basis']=='ace6a533fefd3bd149f73e79f5c8f05c8ca85ccf' and len(rows)==897,'Production baseline/inventory differs')
    tracked=subprocess.check_output(['git','ls-tree','-r','--name-only',equality['basis']],cwd=ROOT).decode().splitlines()
    expected={p for p in tracked if (p in ['Cargo.toml','Cargo.lock'] or p.startswith(('crates/','examples/','third_party/'))) and (p=='Cargo.lock' or Path(p).name=='Cargo.toml' or ('/src/' in p and p.endswith('.rs')))}
    need(len({r['path'] for r in rows})==897 and {r['path'] for r in rows}==expected,'Production inventory coverage differs')
    raw=subprocess.check_output(['git','cat-file','--batch'],cwd=ROOT,input=''.join(equality['basis']+':'+r['path']+'\n' for r in rows).encode());cursor=0
    for row in rows:
        end=raw.index(b'\n',cursor);size=int(raw[cursor:end].split()[2]);cursor=end+1;original=raw[cursor:cursor+size];cursor+=size+1
        need(hashlib.sha256(original).hexdigest()==row['sha256']==sha(ROOT/row['path']),'Production source changed')
    assets=load(audit/'java-source-assets.json')
    need(assets['FailedStore_ordinal']==18 and len(assets['assets'])==5 and len({r['source'] for r in assets['assets']})==5,'Pinned Java failure assets missing')
    from native_rm_host_recovery import reg
    for row in assets['assets']:
        target=(audit/row['target']).resolve()
        need(target.is_relative_to((audit/'original-java').resolve()) and row['pin']==reg.PIN and sha(target)==row['sha256'],'Pinned Java asset digest differs')
        original=subprocess.check_output(['git','-C',str(reg.ORACLE),'show',reg.PIN+':'+row['source']])
        need(hashlib.sha256(original).hexdigest()==row['sha256'],'Java asset differs from original Git object')
    import re
    enum=next((audit/r['target']).read_text() for r in assets['assets'] if r['source'].endswith('/TransactionExceptionCode.java'))
    declaration=re.sub(r'/\*.*?\*/','',enum,flags=re.S).split('public enum TransactionExceptionCode {',1)[1].split(';',1)[0]
    members=[part.strip() for part in declaration.split(',')]
    need(members.index('FailedStore')==18,'Original Java FailedStore wire ordinal changed')
    return dict(status='verified',**totals,production_files_unchanged=897,whole_plan_complete=False,full_host_gate=False,full_workspace_rerun=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args()
    print(json.dumps(validate(args.audit,args.controls),sort_keys=True))
