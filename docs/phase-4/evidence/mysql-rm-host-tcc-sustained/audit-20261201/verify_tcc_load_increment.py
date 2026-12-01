"""Read-only audit of a published sustained increment; optionally replay controls."""
import argparse
import collections
import json
from pathlib import Path
from tcc_binding_runtime import ROOT
from verify_tcc_load import verify, load, need, sha
from tcc_load_controls import run as controls
from tcc_load_matrix import POST, catalog_check, production, local_checks


def audit(folder,recheck=False):
    folder=Path(folder).resolve();catalog_check(folder)
    post=load(folder/'post-runtime-sources.json')
    need(len(post)==len(POST) and {r['path'] for r in post}=={'tools/formal-source-junit/'+name for name in POST},'Sustained checker source inventory differs')
    for row in post:need(sha(ROOT/row['path'])==row['sha256']==sha(folder/Path(row['path']).name),'Sustained checker source changed')
    result=load(folder/'independent-validation.json');need(result['status']=='TCC_SUSTAINED_INCREMENT_VERIFIED' and result['specification']=='docs/phase-4/mysql-rm-host-tcc-sustained-load-contract.md' and result['control_recheck'] is True and result['controls']==60 and all(result[key] is False for key in ['whole_plan_complete','full_host_gate','full_security_gate','maximum_capacity_claim']),'Sustained published scope overstated')
    need(set(result['packets'])==set(result['profiles'])=={'199','185'},'Sustained dual toolchain scope differs')
    proofs=load(folder/'full-runtime-controls.json');need(set(proofs)=={'199','185'},'Sustained full control profiles missing')
    totals=collections.Counter();owners=set()
    for version,relative in result['packets'].items():
        packet=(ROOT/relative).resolve();need(packet.is_relative_to((ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-sustained').resolve()),'Sustained packet escaped scope')
        positive=verify(packet);need(positive==result['profiles'][version] and positive['version']==version,'Sustained profile verdict changed')
        totals.update({key:value for key,value in positive.items() if type(value) is int and key not in ['duration_ms','observation_retries']})
        owner=load(packet/'mysql-started.json')['Config']['Labels']['seata.tcc.load.owner'];owners.add(owner)
        proof=proofs[version];work=Path(proof['retained_work']).resolve()
        need(work.is_relative_to(Path('D:/codex-builds').resolve()) and work.name=='tcc-load-controls-'+owner,'Sustained full control owner differs')
        need(load(work/'result.json')==proof and proof['base']['baseline']==positive and proof['base']['catalog_sha256']==sha(packet/'catalog.json') and proof['base']['smoke'] is False and proof['rejected']==30 and len(proof['controls'])==30 and len({r['name'] for r in proof['controls']})==30 and proof['full_counterexamples_instantiated'] is True,'Sustained retained full controls changed')
        need({'maintenance-rewritten-as-sync','maintenance-pretended-tcc'}<={r['name'] for r in proof['controls']},'Sustained maintenance weakening controls missing')
        for row in proof['controls']:need(row['rejected'] is True and row['catalog_recomputed'] is True and sha(work/'deltas'/(row['name']+'.json'))==row['delta_sha256'],'Sustained full counterexample delta changed')
        if recheck:need(controls(packet,work,False,True)==proof,'Sustained full counterexample recheck differs')
        observation=load(folder/('cleanup-observation-'+owner+'.json'));last=observation['observations'][-1]
        need(observation['owner']==owner and 'label=seata.tcc.load.owner='+owner in observation['argv'] and last['timeout'] is False and last['exit_code']==0 and not last['stdout'].strip(),'Sustained container absence not observed')
    need(dict(totals)==result['totals'] and result['production']==production(folder) and result['local']==local_checks(folder),'Sustained aggregate/source/local evidence differs')
    preflight=load(folder/'preflight.json');need(preflight['status']=='SUSTAINED_PREFLIGHT_ONLY' and set(preflight['smokes'])=={'199','185'} and preflight['native_fence']==result['native_fence'] and result['native_fence']['cases']==16,'Sustained preflight/native evidence differs')
    for version,row in preflight['smokes'].items():
        packet=(ROOT/row['packet']).resolve();need(packet.is_relative_to((ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-sustained').resolve()) and verify(packet,True)==row['positive'] and row['positive']['version']==version and row['controls']==28 and row['control_recheck'] is True and row['qualified_as_sustained'] is False,'Sustained smoke gate changed')
        work=Path(row['retained_work']).resolve();need(work.is_relative_to(Path('D:/codex-builds').resolve()) and work.name.startswith('tcc-load-controls-final-smoke-'),'Sustained smoke controls escaped scope')
        proof=load(work/'result.json');need(proof['base']['baseline']==row['positive'] and proof['base']['catalog_sha256']==sha(packet/'catalog.json') and proof['rejected']==28 and len(proof['controls'])==28,'Sustained smoke control proof changed')
        for control in proof['controls']:need(control['rejected'] is True and control['catalog_recomputed'] is True and sha(work/'deltas'/(control['name']+'.json'))==control['delta_sha256'],'Sustained smoke delta changed')
        if recheck:need(controls(packet,work,True,True)==proof,'Sustained smoke recheck differs')
    cleanup=load(folder/'independent-cleanup.json');need(len(cleanup)==2 and {row['owner'] for row in cleanup}==owners and all(row['remaining']==[] and row['tracked_removed']==8 for row in cleanup),'Sustained cleanup population differs')
    aggregate=load(folder/'aggregate-negative-controls.json');need(aggregate['rejected']==2 and {r['name'] for r in aggregate['controls']}=={'single-toolchain','two-short-smokes'} and all(row['exit_code']!=0 and row['qualified_verdict_unchanged'] is True for row in aggregate['controls']),'Sustained aggregate negative gate missing')
    for row in aggregate['controls']:need(sha(folder/('aggregate-'+row['name']+'.stderr'))==row['stderr_sha256'] and row['reason'] in (folder/('aggregate-'+row['name']+'.stderr')).read_text(),'Sustained aggregate refusal evidence changed')
    return dict(status='verified',**dict(totals),full_controls=60,smoke_controls=56,aggregate_controls=2,controls_replayed=recheck,whole_plan_complete=False,full_host_gate=False,full_security_gate=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args();print(json.dumps(audit(args.audit,args.controls),sort_keys=True))
