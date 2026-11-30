"""Verify both frozen-source TCC TC-mTLS profiles and all retained controls."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import subprocess
from tcc_binding_runtime import ROOT
from verify_tcc_tc_mtls_runtime import verify

BASELINE='1bde56778745b569e56ad1db0640654f3089426f'


def need(ok,reason):
    if not ok:raise ValueError(reason)


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def validate(audit,controls=False):
    load=lambda p:json.loads(p.read_bytes());catalog=load(audit/'catalog.json')
    need(len({r['path'] for r in catalog})==len(catalog) and {r['path'] for r in catalog}=={p.relative_to(audit).as_posix() for p in audit.rglob('*') if p.is_file() and p.name!='catalog.json'},'TC mTLS audit coverage differs')
    for row in catalog:
        p=(audit/row['path']).resolve();need(p.is_relative_to(audit.resolve()) and sha(p)==row['sha256'],'TC mTLS audit digest differs')
    post=load(audit/'post-runtime-sources.json')
    need({r['path'] for r in post}=={'tools/formal-source-junit/'+name for name in ['verify_tcc_tc_mtls_runtime.py','tcc_tc_mtls_review_controls.py','complete_tcc_tc_mtls_matrix.py','verify_tcc_tc_mtls_increment.py']} and len(post)==4,'Independent post-runtime checker source coverage differs')
    for row in post:need(sha(ROOT/row['path'])==row['sha256']==sha(audit/Path(row['path']).name),'Independent post-runtime checker source differs')
    config=load(audit/'increment.json');totals=collections.Counter();seen=set()
    need(config['whole_plan_complete'] is False and config['full_security_gate'] is False and config['full_host_gate'] is False,'TC mTLS scope overstated')
    for name in config['packets']:
        packet=(ROOT/name).resolve();need(packet.is_relative_to((ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-tc-mtls').resolve()),'TC mTLS packet escaped scope')
        result=load(packet/'result.json');mode=result['context_report'];need(mode not in seen,'TC mTLS report policy duplicated');seen.add(mode)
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
        negative=load(packet/'validation-controls.json');need(negative['rejected']==20 and negative['tc_rejected']==9 and negative['security']['rejected']==9 and negative['revision_controls']['rejected']==2,'TC mTLS controls missing')
        for group in [negative,negative['security'],negative['revision_controls']]:
            need(len(group['controls'])==(2 if group is negative['revision_controls'] else 9) and all(r['rejected'] is True and r['catalog_recomputed'] is True for r in group['controls']),'TC mTLS semantic control outcome differs')
            if controls:
                root=Path(group['retained_work']);need(root.resolve().is_relative_to(Path('D:/codex-builds').resolve()),'TC mTLS controls escaped owned scope')
                for row in group['controls']:
                    try:verify(root/row['name'])
                    except ValueError as error:need(str(error)==row['reason'],'TC mTLS control rejected for another reason')
                    else:raise ValueError('Corrupt TC mTLS evidence accepted')
        totals['controls']+=20
    need(seen=={'delayed','immediate'},'Full TC mTLS report-policy matrix missing')
    dynamic_rejections=totals.pop('tc_tls_rejected');need(dynamic_rejections>=20,'TC TLS real refusals missing')
    reconnects=totals.pop('tm_tls_reconnections');accepted=totals.pop('tc_tls_accepted');need(reconnects>=0 and accepted==56+reconnects,'TC TLS extra connections not exactly explained by pinned TM re-registration')
    need(dict(totals)==dict(globals=16,branches=32,context_reports=24,takeovers=8,health_transitions=64,components=20,probe_sessions=124,permission_probes=324,permission_denials=216,credential_refusals=8,tls_refusals=20,tc_tls_refusals=20,renewed_host_registrations=8,controls=40),'TC mTLS runtime totals differ')
    checks=load(audit/'checks.json');expected={(v,k) for v in ['199','185'] for k in ['native-tests','native-clippy','gnu-clippy']}
    need(len(checks)==6 and {(r['version'],r['scope']) for r in checks}==expected,'TC mTLS build checks missing')
    for row in checks:
        need(row['exit_code']==0 and sha(audit/(row['version']+'-'+row['scope']+'.log'))==row['sha256'],'TC mTLS build log differs')
        if row['scope']=='native-tests':need(row['tests']==[22,0,7],'TC mTLS native test population differs')
    readiness=load(audit/'readiness-regression.json');raw_log=(audit/'readiness-tests.log').read_bytes()
    need(readiness['tests']==3 and readiness['failed']==0 and readiness['sha256']==sha(audit/'readiness-tests.log') and b'Ran 3 tests' in raw_log and b'OK' in raw_log,'TC readiness regression evidence differs')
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
        recorded=load(ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-tc-mtls'/row['packet']/'cleanup.json');need(row['tracked_removed']==len(recorded) and all(r['removed'] is True for r in recorded),'TC mTLS tracked cleanup differs')
    return dict(status='verified',**totals,tc_tls_rejected=dynamic_rejections,tc_tls_accepted=accepted,tm_tls_reconnections=reconnects,production_files_unchanged=897,whole_plan_complete=False,full_host_gate=False,full_security_gate=False,full_workspace_rerun=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args();print(json.dumps(validate(args.audit,args.controls),sort_keys=True))
