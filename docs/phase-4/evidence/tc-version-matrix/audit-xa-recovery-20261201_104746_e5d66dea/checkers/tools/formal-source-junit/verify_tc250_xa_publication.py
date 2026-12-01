"""Read-only audit of the original 2.5.0 XA host recovery publication."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tc250_runtime import ROOT,load
from verify_tc250_matrix import need,sha
from verify_tc250_xa_recovery import verify
from tc250_xa_controls import run as controls,mutations

BASELINE='84270a13adca317f8a5a056e8f8a80d76a1aa17d'
NEW=['tc250_xa_recovery.py','tc250_xa_identity.py','test_tc250_xa_identity.py','tc250_xa_wire.py','verify_tc250_xa_recovery.py','tc250_xa_controls.py','verify_tc250_xa_publication.py','publish_tc250_xa_recovery.py']
SHARED=['tc250_runtime.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py','verify_tc250_matrix.py','verify_tcc_host.py','validate_linux_xa_end_trace.py','tcc_load_controls.py','tc250_recovery_controls.py','verify_tc250_recovery.py','tc250_recovery_wire.py','tc250_owned_service.py','tc250_host_recovery.py','rm_host_process_proxy.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py']
POST=['tools/formal-source-junit/'+name for name in NEW+SHARED]+['tools/formal-rm-java/validate.py','tools/java-go-at-shared-lock/wire.py','tools/go-java-v1-real-at/verify.py','crates/seata_db_mysql/tests/live_xa_host_producer.rs','docs/phase-4/tc-250-xa-recovery-contract.md']


def production_paths():
    names=subprocess.check_output(['git','ls-tree','-r','--name-only',BASELINE],cwd=ROOT).decode().splitlines()
    return sorted(p for p in names if (p in ['Cargo.toml','Cargo.lock'] or p.startswith(('crates/','examples/','third_party/'))) and (p=='Cargo.lock' or Path(p).name=='Cargo.toml' or ('/src/' in p and p.endswith('.rs'))))


def production(folder):
    report=load(folder/'production-sources.json');rows=report['files'];expected=production_paths()
    need(report['baseline']==BASELINE and len(rows)==len(expected)==897 and [r['path'] for r in rows]==expected,'Recovery production inventory differs')
    current={p.relative_to(ROOT).as_posix() for base in ['crates','examples','third_party'] for p in (ROOT/base).rglob('*') if p.is_file() and (p.name=='Cargo.toml' or '/src/' in p.relative_to(ROOT).as_posix() and p.suffix=='.rs')}|{'Cargo.toml','Cargo.lock'}
    need(current==set(expected),'Recovery added or removed a production file')
    raw=subprocess.check_output(['git','cat-file','--batch'],cwd=ROOT,input=''.join(BASELINE+':'+path+'\n' for path in expected).encode());at=0
    for row in rows:
        end=raw.index(b'\n',at);size=int(raw[at:end].split()[2]);at=end+1;blob=raw[at:at+size];at+=size+1
        need(hashlib.sha256(blob).hexdigest()==row['sha256']==sha(ROOT/row['path']),'Recovery changed a production file')
    return 897


def audit(folder,recheck=False):
    folder=Path(folder).resolve();need(folder.parent==(ROOT/'docs/phase-4/evidence/tc-version-matrix').resolve(),'Recovery publication escaped scope')
    catalog=load(folder/'catalog.json');names={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and p.name!='catalog.json'}
    need(len(catalog)==len(names) and {r['path'] for r in catalog}==names,'Recovery publication catalog coverage differs')
    for row in catalog:
        path=(folder/row['path']).resolve();need(path.is_relative_to(folder) and sha(path)==row['sha256'],'Recovery publication catalog digest differs')
    sources=load(folder/'checker-sources.json');need(len(sources)==len(POST) and {r['path'] for r in sources}==set(POST),'Recovery checker inventory differs')
    for row in sources:need(sha(ROOT/row['path'])==row['sha256']==sha(folder/'checkers'/row['path']),'Recovery executed checker changed')
    result=load(folder/'independent-validation.json');packet=(ROOT/result['packet']).resolve();need(packet.parent==folder.parent and folder.name=='audit-'+packet.name,'Recovery publication belongs to another packet')
    positive=verify(packet);need(result['status']=='TC250_XA_HOST_RECOVERY_INCREMENT_VERIFIED' and positive==result['recovery'] and result['control_recheck'] is True and result['counterexamples']==100 and result['checker_unit_passed']==3 and result['production_unchanged']==897 and all(result[key] is False for key in ['full_matrix_complete','whole_plan_complete']),'Recovery published scope differs')
    proof=load(folder/'counterexamples.json');work=Path('D:/codex-builds')/('tc250-xa-controls-'+packet.name)
    need(result['retained_controls']==str(work) and load(work/'result.json')==proof and proof['base']['positive']==positive and proof['base']['catalog_sha256']==sha(packet/'catalog.json') and proof['rejected']==100 and len(proof['controls'])==100 and proof['full_counterexamples_instantiated'] is True,'Recovery retained counterexample binding differs')
    need({r['name'] for r in proof['controls']}=={name for name,changes in mutations(packet)},'Recovery counterexample obligations changed')
    for name,digest in proof['base']['sources'].items():need(sha(ROOT/'tools/formal-source-junit'/name)==digest,'Recovery control checker source changed')
    for row in proof['controls']:need(row['rejected'] is row['catalog_recomputed'] is True and sha(work/'deltas'/(row['name']+'.json'))==row['delta_sha256'],'Recovery exact counterexample delta changed')
    if recheck:need(controls(packet,work,True)==proof,'Recovery actual counterexample recheck differs')
    need(production(folder)==897,'XA production baseline changed')
    for version in ['1.99','1.85']:
        for component in ['host','producer']:
            text=(folder/('tc250-xa-clippy-'+component+'-'+version+'.log')).read_text(encoding='utf-8');need('Finished `dev` profile' in text and '\nerror' not in text,'XA selected strict target failed')
    text=(folder/'tc250-xa-identity-green.log').read_text(encoding='utf-8');need('Ran 3 tests' in text and '\nOK\n' in text,'XA identity tests did not execute')
    need((folder/'mysql-auto.cnf').read_bytes()==(Path('D:/codex-builds')/('tc250-xa-recovery-'+packet.name.removeprefix('xa-recovery-'))/'data/auto.cnf').read_bytes(),'XA engine identity copy differs')
    cleanup=load(folder/'independent-cleanup.json');last=cleanup['observations'][-1];need(last['exit_code']==0 and not last['stdout'].strip() and 'label=seata.tc250.recovery.owner='+packet.name.removeprefix('xa-recovery-') in cleanup['argv'],'Recovery actual owner absence not established')
    master=load(folder/'master-scope.json');need(master['whole_plan_complete'] is False,'Recovery whole-plan scope overstated')
    return dict(status='verified',recovery=positive,counterexamples=100,controls_replayed=recheck,production_unchanged=897,checker_unit_passed=3,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args();print(json.dumps(audit(args.audit,args.controls),sort_keys=True))
