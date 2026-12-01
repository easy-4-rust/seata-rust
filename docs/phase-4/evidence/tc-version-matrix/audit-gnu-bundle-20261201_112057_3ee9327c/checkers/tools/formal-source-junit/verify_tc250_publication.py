"""Read-only publication audit including exact decimal Java Undo semantics."""
import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import subprocess
from tc250_runtime import ROOT,PREPARATION,load
from tc250_client_oracle import verify as client_dependencies
from verify_tc250_matrix import verify,need,sha
from tc250_matrix_controls import run as controls

BASELINE='7ecc05a28e1a8608f3d3a59a4c54cf2299b96f03'
NEW=['tc250_matrix.py','tc250_runtime.py','tc250_at_observer.py','verify_tc250_matrix.py','tc250_matrix_controls.py','tc250_undo_oracle.py','tc250_client_oracle.py','tc250_client_release.py','prepare_tc250_client_oracle.py','verify_tc250_publication.py','publish_tc250_matrix.py','test_tc250_runtime.py','test_tc250_verifier.py','test_tc250_publication.py']
POST=['tools/formal-source-junit/'+name for name in NEW+['SqlMatrixUndoOracle.java','verify_tc_250_preparation.py','tc_250_release.py','prepare_tc_250.py','verify_tcc_host.py','tcc_load_controls.py']]+['tools/formal-rm-java/validate.py','tools/java-go-at-shared-lock/wire.py','tools/go-java-v1-real-at/verify.py']


def semantic_json(raw):
    def normalize(value):
        if isinstance(value,dict):return {key:normalize(item) for key,item in value.items() if key!='@class'}
        if isinstance(value,list):
            if len(value)==2 and isinstance(value[0],str) and value[0].startswith('java.util.') and isinstance(value[1],list):return normalize(value[1])
            return [normalize(item) for item in value]
        return value
    return normalize(json.loads(raw,parse_float=Decimal))


def production(audit):
    report=load(audit/'production-sources.json');need(report['baseline']==BASELINE and len(report['files'])==897,'TC250 production source comparison scope differs')
    paths=subprocess.check_output(['git','ls-tree','-r','--name-only',BASELINE],cwd=ROOT).decode().splitlines()
    expected={p for p in paths if (p in ['Cargo.toml','Cargo.lock'] or p.startswith(('crates/','examples/','third_party/'))) and (p=='Cargo.lock' or Path(p).name=='Cargo.toml' or ('/src/' in p and p.endswith('.rs')))}
    rows=report['files'];need({r['path'] for r in rows}==expected and len({r['path'] for r in rows})==897,'TC250 production file inventory differs')
    raw=subprocess.check_output(['git','cat-file','--batch'],cwd=ROOT,input=''.join(BASELINE+':'+r['path']+'\n' for r in rows).encode());cursor=0
    for row in rows:
        end=raw.index(b'\n',cursor);size=int(raw[cursor:end].split()[2]);cursor=end+1;blob=raw[cursor:cursor+size];cursor+=size+1
        need(hashlib.sha256(blob).hexdigest()==row['sha256']==sha(ROOT/row['path']),'TC250 changed a production file')
    return 897


def audit(folder,recheck=False):
    folder=Path(folder).resolve();need(folder.parent==(ROOT/'docs/phase-4/evidence/tc-version-matrix').resolve(),'TC250 publication escaped scope')
    catalog=load(folder/'catalog.json');names={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and p.name!='catalog.json'}
    need(len(catalog)==len(names) and {r['path'] for r in catalog}==names,'TC250 publication catalog coverage differs')
    for row in catalog:
        path=(folder/row['path']).resolve();need(path.is_relative_to(folder) and sha(path)==row['sha256'],'TC250 publication catalog digest differs')
    sources=load(folder/'checker-sources.json');need(len(sources)==len(POST) and {r['path'] for r in sources}==set(POST),'TC250 checker inventory differs')
    for row in sources:need(sha(ROOT/row['path'])==row['sha256']==sha(folder/'checkers'/row['path']),'TC250 publication checker source changed')
    result=load(folder/'independent-validation.json');packet=ROOT/result['packet'];need(folder.name=='audit-'+packet.name,'TC250 publication belongs to another packet')
    positive=verify(packet);need(positive==result['normal'] and result['status']=='TC250_NORMAL_INCREMENT_VERIFIED' and result['control_recheck'] is True and all(result[key] is False for key in ['recovery_matrix_complete','full_matrix_complete','whole_plan_complete']),'TC250 published scope differs')
    proof=load(folder/'counterexamples.json');work=Path(result['retained_controls']);need(work==Path('D:/codex-builds')/('tc250-normal-controls-'+packet.name) and load(work/'result.json')==proof and proof['base']['positive']==positive and proof['base']['catalog_sha256']==sha(packet/'catalog.json') and proof['base']['verifier_sha256']==sha(ROOT/'tools/formal-source-junit/verify_tc250_matrix.py') and proof['base']['control_source_sha256']==sha(ROOT/'tools/formal-source-junit/tc250_matrix_controls.py') and proof['rejected']==29 and len(proof['controls'])==29 and proof['full_counterexamples_instantiated'] is True,'TC250 retained counterexample binding differs')
    for row in proof['controls']:need(row['rejected'] is row['catalog_recomputed'] is True and sha(work/'deltas'/(row['name']+'.json'))==row['delta_sha256'],'TC250 counterexample delta changed')
    if recheck:need(controls(packet,work,True)==proof,'TC250 actual counterexample recheck differs')
    jars,dependencies=client_dependencies();need(load(folder/'java-client-dependencies.json')==dependencies,'TC250 Java client oracle provenance changed')
    java=load(folder/'java-undo-validation.json');need(java['status']=='ORIGINAL_TC250_JAVA_UNDO_SEMANTICS_VERIFIED' and java['cases']==12 and java['runtime_transactions_repeated'] is False and java['source_sha256']==sha(ROOT/'tools/formal-source-junit/SqlMatrixUndoOracle.java')==sha(folder/'SqlMatrixUndoOracle.java') and java['class_sha256']==sha(folder/'SqlMatrixUndoOracle.class'),'TC250 Java oracle source or result differs')
    commands=load(folder/'java-undo-commands.json');need([r['label'] for r in commands]==['java-version','java-undo-compile','java-undo-run'] and all(r['exit_code']==0 for r in commands),'TC250 Java oracle did not execute')
    profile=load(PREPARATION/'runtime-profile.json');need(java['libraries']==profile['files'],'TC250 original server libraries changed for Java oracle')
    work_java=Path('D:/codex-builds')/('tc250-java-undo-'+packet.name)
    need(sha(work_java/'classes/SqlMatrixUndoOracle.class')==java['class_sha256'],'TC250 executed Java oracle class changed')
    for name,command in [('compile',commands[1]),('run',commands[2])]:
        argfile=work_java/('compile.args' if name=='compile' else 'run.args')
        need(command['argv'][-1]=='@'+str(argfile) and argfile.read_bytes()==(folder/('java-undo-'+name+'.args')).read_bytes(),'TC250 actual Java argument file changed')
    run_args=(folder/'java-undo-run.args').read_text(encoding='utf-8')
    need(all(str(path).replace('\\','/') in run_args for path in jars),'TC250 original client oracle libraries were not on the actual class path')
    class_log=(folder/'java-undo-class-load.log').read_text(encoding='utf-8');need(java['parser_source'] in class_log and '/seata-rm-datasource-2.5.0.jar' in java['parser_source'].replace('\\','/'),'TC250 actually loaded another Java parser')
    expected={}
    for case in load(packet/'cases.json'):
        if case['branch_type']=='at':
            for path in (packet/case['folder']/'observations').glob('*.undo.json'):expected[case['folder']+'/'+path.name]=path
    need(len(expected)==12 and len(java['inputs'])==12 and {r['path'] for r in java['inputs']}==set(expected),'TC250 Java Undo input matrix differs')
    oracle=load(folder/'java-undo/java-oracle.json');need(len(oracle['cases'])==12 and {r['path'] for r in oracle['cases']}==set(expected),'TC250 Java parsed coverage differs')
    for row in java['inputs']:
        original=expected[row['path']];copy=folder/'java-undo'/row['path'];encoded=copy.with_name(copy.name+'.java.json')
        need(sha(original)==row['sha256']==sha(copy) and semantic_json(original.read_bytes())==semantic_json(encoded.read_bytes()),'TC250 original Java parser changed exact Undo semantics')
        identity=json.loads(original.read_bytes());parsed=next(r for r in oracle['cases'] if r['path']==row['path']);need(parsed['xid']==identity['xid'] and parsed['branch_id']==identity['branchId'] and parsed['logs']==len(identity['sqlUndoLogs'][1]),'TC250 Java parsed original branch identity differs')
    need(production(folder)==result['production_unchanged']==897,'TC250 production baseline changed')
    for version in ['1.99','1.85']:
        for component in ['db','client']:
            log=(folder/('tc250-clippy-'+component+'-'+version+'.log')).read_text(encoding='utf-8');need('Finished `dev` profile' in log and '\nerror' not in log,'TC250 strict selected targets failed')
    for name,count in [('tc250-runtime-green.log',2),('tc250-verifier-green.log',4),('tc250-publication-green.log',3)]:
        log=(folder/name).read_text(encoding='utf-8');need('Ran '+str(count)+' tests' in log and '\nOK\n' in log,'TC250 checker unit evidence missing')
    cleanup=load(folder/'independent-cleanup.json');last=cleanup['observations'][-1];need(last['exit_code']==0 and not last['stdout'].strip() and 'label=seata.tc250.owner='+packet.name.removeprefix('runtime-') in cleanup['argv'],'TC250 owner absence not independently observed')
    return dict(status='verified',globals=20,branches=20,windows_rust_versions=['1.99','1.85'],java_undo_cases=12,matching_client_java_sources=219,counterexamples=29,controls_replayed=recheck,production_unchanged=897,recovery_matrix_complete=False,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args();print(json.dumps(audit(args.audit,args.controls),sort_keys=True))
