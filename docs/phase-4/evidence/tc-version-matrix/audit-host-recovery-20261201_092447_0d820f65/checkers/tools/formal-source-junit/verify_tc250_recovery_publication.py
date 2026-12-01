"""Read-only audit of the original 2.5.0 AT host recovery publication."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tc250_runtime import ROOT,PREPARATION,load
from tc250_client_oracle import verify as client_dependencies
from verify_tc250_publication import semantic_json
from verify_tc250_matrix import need,sha
from verify_tc250_recovery import verify
from tc250_recovery_controls import run as controls,mutations

BASELINE='06ae438445f6d0f6786a2d605a0dee5d9519b442'
NEW=['tc250_owned_service.py','test_tc250_owned_cleanup.py','tc250_host_recovery.py','tc250_recovery_wire.py','test_tc250_recovery_wire.py','verify_tc250_recovery.py','tc250_recovery_undo.py','tc250_recovery_controls.py','verify_tc250_recovery_publication.py','publish_tc250_recovery.py']
SHARED=['tc250_runtime.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py','tc250_client_oracle.py','tc250_client_release.py','verify_tc250_publication.py','verify_tc250_matrix.py','verify_tcc_host.py','tcc_load_controls.py','rm_host_process_proxy.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py','SqlMatrixUndoOracle.java']
POST=['tools/formal-source-junit/'+name for name in NEW+SHARED]+['tools/formal-rm-java/validate.py','tools/java-go-at-shared-lock/wire.py','tools/go-java-v1-real-at/verify.py']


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
    positive=verify(packet);need(result['status']=='TC250_AT_HOST_RECOVERY_INCREMENT_VERIFIED' and positive==result['recovery'] and result['control_recheck'] is True and result['counterexamples']==34 and result['java_undo_cases']==4 and result['checker_unit_passed']==7 and result['production_unchanged']==897 and all(result[key] is False for key in ['tcc_xa_recovery_complete','full_matrix_complete','whole_plan_complete']),'Recovery published scope differs')
    proof=load(folder/'counterexamples.json');work=Path('D:/codex-builds')/('tc250-recovery-controls-'+packet.name)
    need(result['retained_controls']==str(work) and load(work/'result.json')==proof and proof['base']['positive']==positive and proof['base']['catalog_sha256']==sha(packet/'catalog.json') and proof['rejected']==34 and len(proof['controls'])==34 and proof['full_counterexamples_instantiated'] is True,'Recovery retained counterexample binding differs')
    need({r['name'] for r in proof['controls']}=={name for name,changes in mutations(packet)},'Recovery counterexample obligations changed')
    for name,digest in proof['base']['sources'].items():need(sha(ROOT/'tools/formal-source-junit'/name)==digest,'Recovery control checker source changed')
    for row in proof['controls']:need(row['rejected'] is row['catalog_recomputed'] is True and sha(work/'deltas'/(row['name']+'.json'))==row['delta_sha256'],'Recovery exact counterexample delta changed')
    if recheck:need(controls(packet,work,True)==proof,'Recovery actual counterexample recheck differs')
    jars,dependencies=client_dependencies();need(load(folder/'java-client-dependencies.json')==dependencies,'Recovery original Java client dependencies changed')
    java=load(folder/'java-undo-validation.json');profile=load(PREPARATION/'runtime-profile.json');java_work=Path('D:/codex-builds')/('tc250-recovery-java-'+packet.name)
    need(java['status']=='TC250_RECOVERY_JAVA_UNDO_VERIFIED' and java['cases']==4 and java['runtime_transactions_repeated'] is False and java['source_sha256']==sha(ROOT/'tools/formal-source-junit/SqlMatrixUndoOracle.java')==sha(folder/'SqlMatrixUndoOracle.java') and java['class_sha256']==sha(folder/'SqlMatrixUndoOracle.class')==sha(java_work/'classes/SqlMatrixUndoOracle.class') and java['libraries']==profile['files'],'Recovery Java oracle source/executable differs')
    commands=load(folder/'java-commands.json');need([r['label'] for r in commands]==['java-version','java-compile','java-run'] and all(r['exit_code']==0 for r in commands),'Recovery Java oracle did not actually run')
    for index,name in [(1,'compile'),(2,'run')]:
        path=java_work/(name+'.args');need(commands[index]['argv'][-1]=='@'+str(path) and path.read_bytes()==(folder/('java-'+name+'.args')).read_bytes(),'Recovery Java actual arguments changed')
    run_args=(folder/'java-run.args').read_text(encoding='utf-8');need(all(str(p).replace('\\','/') in run_args for p in jars),'Recovery Java parser used different client libraries')
    class_log=(folder/'java-class-load.log').read_text(encoding='utf-8');need(java['parser_source'] in class_log and '/seata-rm-datasource-2.5.0.jar' in java['parser_source'].replace('\\','/'),'Recovery did not load original Java 2.5 parser')
    cases=load(packet/'cases.json');expected={r['folder']+'/original.undo.json':r for r in cases};oracle=load(folder/'java-undo/java-oracle.json')
    need(len(java['inputs'])==len(oracle['cases'])==4 and {r['path'] for r in java['inputs']}=={r['path'] for r in oracle['cases']}==set(expected),'Recovery Java Undo matrix differs')
    for row in java['inputs']:
        case=expected[row['path']];original=packet/case['folder']/'runtime/original.undo.json';copied=folder/'java-undo'/row['path'];encoded=copied.with_name(copied.name+'.java.json')
        need(sha(original)==row['sha256']==sha(copied) and semantic_json(original.read_bytes())==semantic_json(encoded.read_bytes()),'Recovery Java parser changed original Undo semantics')
        parsed=next(r for r in oracle['cases'] if r['path']==row['path']);need(parsed['xid']==row['xid']==case['phase']['xid'] and parsed['branch_id']==row['branch_id']==case['phase']['branch_id'] and parsed['logs']==1,'Recovery Java parser changed original branch')
    need(production(folder)==897,'Recovery production baseline changed')
    for version in ['1.99','1.85']:
        for component in ['host','producer']:
            text=(folder/('tc250-recovery-clippy-'+component+'-'+version+'.log')).read_text(encoding='utf-8');need('Finished `dev` profile' in text and '\nerror' not in text,'Recovery selected strict target failed')
    for name,count in [('tc250-recovery-cleanup-green.log',3),('tc250-recovery-wire-green.log',4)]:
        text=(folder/name).read_text(encoding='utf-8');need('Ran '+str(count)+' tests' in text and '\nOK\n' in text,'Recovery checker tests did not execute')
    cleanup=load(folder/'independent-cleanup.json');last=cleanup['observations'][-1];need(last['exit_code']==0 and not last['stdout'].strip() and 'label=seata.tc250.recovery.owner='+packet.name.removeprefix('host-recovery-') in cleanup['argv'],'Recovery actual owner absence not established')
    master=load(folder/'master-scope.json');need(master['whole_plan_complete'] is False,'Recovery whole-plan scope overstated')
    return dict(status='verified',globals=4,branches=4,actual_host_kills=4,refused=positive['refused'],succeeded=positive['succeeded'],native_frames=positive['frames'],kernel_owned_connections=positive['connections'],java_undo_cases=4,counterexamples=34,controls_replayed=recheck,production_unchanged=897,checker_unit_passed=7,tcc_xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args();print(json.dumps(audit(args.audit,args.controls),sort_keys=True))
