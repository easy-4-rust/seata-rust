"""Independently validate all six secure original-TC reporting fault profiles."""
import argparse
import collections
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
from tcc_binding_runtime import ROOT
from verify_linux_tcc_security import verify

BASELINE='b6e2bdae3d9772ddca4f778fefa6cc845a0595e9'


def need(ok,reason):
    if not ok:raise ValueError(reason)


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(audit,controls=False):
    load=lambda p:json.loads(p.read_bytes())
    catalog=load(audit/'catalog.json')
    need({r['path'] for r in catalog}=={p.relative_to(audit).as_posix() for p in audit.rglob('*') if p.is_file() and p.name!='catalog.json'} and len({r['path'] for r in catalog})==len(catalog),'Joint audit coverage differs')
    for row in catalog:
        p=(audit/row['path']).resolve();need(p.is_relative_to(audit.resolve()) and sha(p)==row['sha256'],'Joint audit digest differs')
    config=load(audit/'increment.json');totals=collections.Counter();seen=set()
    need(config['whole_plan_complete'] is False and config['full_host_gate'] is False and config['full_security_gate'] is False,'Joint scope overstated')
    for name in config['packets']:
        packet=(ROOT/name).resolve();need(packet.is_relative_to((ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-security-faults').resolve()),'Joint packet escaped scope')
        result=load(packet/'result.json');identity=(result['context_report'],result['report_fault']);need(identity not in seen,'Joint profile duplicated');seen.add(identity)
        current=verify(packet);totals.update({k:v for k,v in current.items() if type(v) is int})
        negative=load(packet/'validation-controls.json');need(negative['rejected']==15 and negative['faults']['rejected']==6 and negative['security']['rejected']==9,'Joint semantic controls missing')
        for group in ['faults','security']:
            retained=negative[group];need(all(r['rejected'] is True and r['catalog_recomputed'] is True for r in retained['controls']),'Joint control outcome differs')
            if controls:
                root=Path(retained['retained_work']);need(root.resolve().is_relative_to(Path('D:/codex-builds').resolve()),'Joint control path escaped owned scope')
                for row in retained['controls']:
                    try:verify(root/row['name'])
                    except ValueError as error:need(str(error)==row['reason'],'Joint control rejected for another reason')
                    else:raise ValueError('Corrupt joint evidence accepted')
        totals['controls']+=15
    need(seen==set(itertools.product(['delayed','immediate'],['report_lost','report_cancel','report_reject'])),'Six secure fault profiles missing')
    expected=dict(globals=24,branches=48,context_reports=24,lost_report_responses=16,cancelled_report_waits=8,definite_report_rejections=8,takeovers=12,health_transitions=96,components=60,probe_sessions=372,permission_probes=972,permission_denials=648,credential_refusals=24,tls_refusals=60,controls=90)
    need(dict(totals)==expected,'Joint runtime totals differ')
    equality=load(audit/'production-source-equality.json');rows=equality['files'];need(equality['basis']==BASELINE,'Joint production baseline differs')
    tracked=subprocess.check_output(['git','ls-tree','-r','--name-only',BASELINE],cwd=ROOT).decode().splitlines()
    paths={p for p in tracked if (p in ['Cargo.toml','Cargo.lock'] or p.startswith(('crates/','examples/','third_party/'))) and (p=='Cargo.lock' or Path(p).name=='Cargo.toml' or ('/src/' in p and p.endswith('.rs')))}
    need(len(rows)==897 and len({r['path'] for r in rows})==897 and {r['path'] for r in rows}==paths,'Joint production inventory differs')
    raw=subprocess.check_output(['git','cat-file','--batch'],cwd=ROOT,input=''.join(BASELINE+':'+r['path']+'\n' for r in rows).encode());cursor=0
    for row in rows:
        end=raw.index(b'\n',cursor);size=int(raw[cursor:end].split()[2]);cursor=end+1;original=raw[cursor:cursor+size];cursor+=size+1
        need(hashlib.sha256(original).hexdigest()==row['sha256']==sha(ROOT/row['path']),'Joint production source changed')
    cleanup=load(audit/'independent-cleanup.json')
    need({r['packet'] for r in cleanup['checked']}=={Path(name).name for name in config['packets']},'Joint independent cleanup coverage differs')
    for row in cleanup['checked']:
        need(row['label']=='seata.tcc.linux.owner='+row['packet'] and not row['remaining'],'Joint full owner filter differs')
        recorded=load(ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-security-faults'/row['packet']/'cleanup.json')
        need(row['tracked_removed']==len(recorded) and all(r['removed'] is True for r in recorded),'Joint tracked cleanup differs')
    return dict(status='verified',**totals,production_files_unchanged=897,whole_plan_complete=False,full_host_gate=False,full_security_gate=False,full_workspace_rerun=False,native_tests_rerun=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args()
    print(json.dumps(validate(args.audit,args.controls),sort_keys=True))
