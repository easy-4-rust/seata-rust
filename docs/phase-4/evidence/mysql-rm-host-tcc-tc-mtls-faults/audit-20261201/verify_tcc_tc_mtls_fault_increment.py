"""Verify all six dual-TLS reporting fault profiles and retained counterexamples."""
import argparse
import collections
import itertools
import hashlib
import json
from pathlib import Path
import subprocess
from tcc_binding_runtime import ROOT
from verify_tcc_tc_mtls_fault_runtime import verify

BASELINE='4fa072c7a79fd6515dc31a6d5b27822c1b7a2773'


def need(ok,reason):
    if not ok:raise ValueError(reason)


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def validate(audit,controls=False):
    load=lambda p:json.loads(p.read_bytes());catalog=load(audit/'catalog.json')
    need(len({r['path'] for r in catalog})==len(catalog) and {r['path'] for r in catalog}=={p.relative_to(audit).as_posix() for p in audit.rglob('*') if p.is_file() and p.name!='catalog.json'},'TC mTLS audit coverage differs')
    for row in catalog:
        p=(audit/row['path']).resolve();need(p.is_relative_to(audit.resolve()) and sha(p)==row['sha256'],'TC mTLS audit digest differs')
    post=load(audit/'post-runtime-sources.json')
    need({r['path'] for r in post}=={'tools/formal-source-junit/'+name for name in ['verify_tcc_tc_mtls_fault_runtime.py','tcc_tc_mtls_fault_controls.py','tcc_tc_mtls_fault_matrix.py','verify_tcc_tc_mtls_fault_increment.py','tcc_tc_mtls_review_controls.py','verify_tcc_tc_mtls_runtime.py']} and len(post)==6,'Independent post-runtime checker source coverage differs')
    for row in post:need(sha(ROOT/row['path'])==row['sha256']==sha(audit/Path(row['path']).name),'Independent post-runtime checker source differs')
    config=load(audit/'increment.json');totals=collections.Counter();seen=set()
    need(config['whole_plan_complete'] is False and config['full_security_gate'] is False and config['full_host_gate'] is False,'TC mTLS scope overstated')
    for name in config['packets']:
        packet=(ROOT/name).resolve();need(packet.is_relative_to((ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-tc-mtls-faults').resolve()),'TC mTLS packet escaped scope')
        result=load(packet/'result.json');mode=(result['context_report'],result['report_fault']);need(mode not in seen,'TC mTLS report fault profile duplicated');seen.add(mode)
        current=verify(packet);totals.update({k:v for k,v in current.items() if type(v) is int})
        # 运行材料只能按角色挂载，避免通过额外目标路径取得服务端/其他客户端私钥。
        artifacts=load(packet/'artifacts.json');work=Path(artifacts['actor-199']['path']).parent.parent
        for version in result['versions']:
            for direction in result['directions']:
                for mode in result['modes']:
                    case=packet/('-'.join([version,direction,mode]))
                    for filename,generation in [('producer-started.json','one'),('host-container-started.json','one')]+([('recovered-container-started.json','two')] if mode=='recover' else []):
                        state=load(case/filename);mounts={r['Destination']:r for r in state['Mounts']}
                        need(set(mounts)=={'/artifacts','/seata-owned-runtime','/seata-tls','/seata-tc-tls'},'TC actor has unexpected private-material mount')
                        need(Path(mounts['/seata-tc-tls']['Source']).resolve()==(work/('tc-client-'+generation)).resolve(),'TC actor material came from another identity')
                    listener=load(case/'tc-tls-running.json');mount=next(r for r in listener['Mounts'] if r['Destination']=='/seata-tc-tls');folder=Path(mount['Source'])
                    need(not mount['RW'] and {p.name for p in folder.iterdir()}=={'root.der','server.der','server.key.der','client.der','renewed-client.der'},'TC listener received private client credentials')
        negative=load(packet/'validation-controls.json');need(negative['rejected']==26,'TC mTLS fault controls missing')
        for group,count in [(negative['tls'],9),(negative['tls']['security'],9),(negative['tls']['revision_controls'],2),(negative['report'],6)]:
            need(len(group['controls'])==count and all(r['rejected'] is True and r['catalog_recomputed'] is True for r in group['controls']),'TC mTLS fault control outcome differs')
            if controls:
                root=Path(group['retained_work']);need(root.resolve().is_relative_to(Path('D:/codex-builds').resolve()),'TC mTLS fault controls escaped scope')
                for row in group['controls']:
                    try:verify(root/row['name'])
                    except ValueError as error:need(str(error)==row['reason'],'TC mTLS fault control rejected for another reason')
                    else:raise ValueError('Corrupt TC mTLS fault evidence accepted')
        totals['controls']+=26
    need(seen==set(itertools.product(['delayed','immediate'],['report_lost','report_cancel','report_reject'])),'Full six-profile TC mTLS fault matrix missing')
    rejected=totals.pop('tc_tls_rejected');accepted=totals.pop('tc_tls_accepted');tm=totals.pop('tm_tls_reconnections');rm=totals.pop('rm_tls_reconnections');renewed=totals.pop('renewed_rm_connections')
    need(rejected>=60 and tm>=0 and rm>=0 and renewed>=12 and accepted==84+tm+rm,'TC TLS channel counts not explained by exact approved registrations')
    need(dict(totals)==dict(globals=24,branches=48,context_reports=24,takeovers=12,health_transitions=96,components=60,probe_sessions=372,permission_probes=972,permission_denials=648,credential_refusals=24,tls_refusals=60,tc_tls_refusals=60,renewed_host_registrations=12,frame_fault_unit_components=36,lost_report_responses=16,cancelled_report_waits=8,definite_report_rejections=8,controls=156),'TC mTLS fault runtime totals differ')
    defaults=load(audit/'default-sidecar-regressions.json')
    need(len(defaults)==2,'New default sidecar regression coverage missing')
    from verify_tcc_tc_mtls_runtime import verify as default_verify
    default_seen=set()
    for row in defaults:
        packet=(ROOT/row['packet']).resolve();need(packet.is_relative_to((ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-tc-mtls').resolve()),'Default sidecar regression escaped scope')
        result=load(packet/'result.json');need(result['report_fault'] is None and result['tc_mtls'] is True,'Default sidecar regression injected report fault')
        current=default_verify(packet,False);need(current==row['verified'],'Default sidecar regression evidence changed')
        default_seen.add((result['versions'][0],result['directions'][0],result['modes'][0],result['context_report']))
    need(default_seen=={('199','commit','normal','delayed'),('185','rollback','recover','immediate')},'Dual-version default sidecar paths missing')
    checks=load(audit/'checks.json');expected={(v,k) for v in ['199','185'] for k in ['native-frame-tests','native-clippy','gnu-clippy']}
    need(len(checks)==6 and {(r['version'],r['scope']) for r in checks}==expected,'TC mTLS build checks missing')
    for row in checks:
        need(row['exit_code']==0 and sha(audit/(row['version']+'-'+row['scope']+'.log'))==row['sha256'],'TC mTLS build log differs')
        if row['scope']=='native-frame-tests':need(row['tests']==[3,0,0],'TC mTLS native test population differs')
    equality=load(audit/'production-source-equality.json');rows=equality['files'];need(equality['basis']==BASELINE,'TC mTLS production baseline differs')
    tracked=subprocess.check_output(['git','ls-tree','-r','--name-only',BASELINE],cwd=ROOT).decode().splitlines()
    paths={p for p in tracked if (p in ['Cargo.toml','Cargo.lock'] or p.startswith(('crates/','examples/','third_party/'))) and (p=='Cargo.lock' or Path(p).name=='Cargo.toml' or ('/src/' in p and p.endswith('.rs')))}
    need(len(rows)==897 and len({r['path'] for r in rows})==897 and {r['path'] for r in rows}==paths,'TC mTLS production inventory differs')
    raw=subprocess.check_output(['git','cat-file','--batch'],cwd=ROOT,input=''.join(BASELINE+':'+r['path']+'\n' for r in rows).encode());cursor=0
    for row in rows:
        end=raw.index(b'\n',cursor);size=int(raw[cursor:end].split()[2]);cursor=end+1;original=raw[cursor:cursor+size];cursor+=size+1
        need(hashlib.sha256(original).hexdigest()==row['sha256']==sha(ROOT/row['path']),'TC mTLS production source changed')
    cleanup=load(audit/'independent-cleanup.json');need({r['packet'] for r in cleanup['checked']}=={Path(name).name for name in config['packets']},'TC mTLS cleanup coverage differs')
    for row in cleanup['checked']:
        need(row['label']=='seata.tcc.linux.owner='+row['packet'] and not row['remaining'],'TC mTLS owner label not exactly checked')
        recorded=load(ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-tc-mtls-faults'/row['packet']/'cleanup.json');need(row['tracked_removed']==len(recorded) and all(r['removed'] is True for r in recorded),'TC mTLS tracked cleanup differs')
    return dict(status='verified',**totals,tc_tls_rejected=rejected,tc_tls_accepted=accepted,tm_tls_reconnections=tm,rm_tls_reconnections=rm,renewed_rm_connections=renewed,production_files_unchanged=897,whole_plan_complete=False,full_host_gate=False,full_security_gate=False,full_workspace_rerun=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args();print(json.dumps(validate(args.audit,args.controls),sort_keys=True))
