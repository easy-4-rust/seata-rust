"""Read-only audit of the original 2.5.0 GNU combined matrix publication."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tc250_runtime import ROOT,PREPARATION,load
from tc250_client_oracle import verify as client_dependencies
from verify_tc250_publication import semantic_json
from verify_tc250_matrix import stream
from verify_tc250_matrix import need,sha
from verify_tc250_gnu_matrix import verify
from tc250_gnu_controls import run as controls,mutations

BASELINE='d936530ad6016841ad8dd34f980d28166b76c3fa'
NEW=['tc250_gnu_artifact.py','test_tc250_gnu_artifact.py','tc250_gnu_service.py','tc250_gnu_matrix.py','tc250_gnu_at_observer.py','test_tc250_gnu_json_wait.py','tc250_gnu_remainder.py','tc250_gnu_bundle.py','verify_tc250_gnu_matrix.py','tc250_gnu_controls.py','verify_tc250_gnu_publication.py','publish_tc250_gnu_matrix.py']
SHARED=['tc250_runtime.py','tc250_owned_service.py','tc250_at_observer.py','verify_tc250_matrix.py','tc250_undo_oracle.py','tc250_client_oracle.py','tc250_client_release.py','verify_tc250_publication.py','tc250_recovery_controls.py','verify_tc250_recovery.py','tc250_recovery_wire.py','tcc_load_controls.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py','verify_tcc_host.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py','SqlMatrixUndoOracle.java']
POST=['tools/formal-source-junit/'+name for name in NEW+SHARED]+['tools/formal-rm-java/validate.py','tools/java-go-at-shared-lock/wire.py','tools/java-go-at-shared-lock/proxy.py','tools/go-java-v1-real-at/verify.py','crates/seata_db_mysql/tests/support/tcc_managed_fixture.rs','docs/phase-4/tc-250-gnu-matrix-contract.md']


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


def verify_java(folder,packet):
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
    return 12


def branch_ledger(packet):
    rows=[];globals_seen=set();branches_seen=set()
    for case in load(packet/'cases.json'):
        result=stream(packet/case['folder'],case['branch_type'],case['direction'],case['globals']);identities=result['identities'];xids={xid for xid,branch in identities}
        need(not globals_seen.intersection(xids),'GNU qualified global identity counted more than once');globals_seen.update(xids)
        for (xid,branch),origin in identities.items():
            need((xid,branch) not in branches_seen,'GNU qualified branch counted more than once');branches_seen.add((xid,branch));rows.append(dict(case=case['folder'],xid=xid,branch_id=branch,resource=origin['resource'],branch_type=origin['branch_type']))
    need(len(rows)==len(globals_seen)==len(branches_seen)==20,'GNU unique qualified population differs');return rows


def toolchain_inputs(packet):
    result={};part=packet/'runs/primary';commands=load(part/'commands.json');artifacts=load(part/'artifacts.json')
    for version in ['1.99','1.85']:
        observed,=[r for r in commands if r['label'].startswith('compiler-sysroot-'+version+'-')];compiler_root=Path((part/(observed['label']+'.stdout')).read_text(encoding='utf-8').strip())
        flags=artifacts[version+'-live_tcc_java']['environment'];sysroot=Path(flags['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS'].removeprefix('--sysroot=')) if version=='1.85' else compiler_root
        library=sysroot/'lib/rustlib/x86_64-unknown-linux-gnu/lib';paths=sorted(p for p in library.rglob('*') if p.is_file());need(paths,'GNU standard-library source inventory empty')
        result[version]=dict(compiler_root=str(compiler_root),sysroot=str(sysroot),compiler_sha256=sha(compiler_root/'bin/rustc.exe'),libraries=[dict(path=p.relative_to(sysroot).as_posix(),sha256=sha(p)) for p in paths])
    for name,path in [('cc.cmd',Path('D:/Temp/seata-linux-cc.cmd')),('cc.py',Path('D:/Temp/seata-linux-cc.py')),('ar.cmd',ROOT.parent/'.seata-node-linux/zig-ar.cmd')]:
        need((part/name).read_bytes()==path.read_bytes(),'GNU executed linker input changed');result[name]=dict(path=str(path),sha256=sha(path))
    return result


def observer_assertions_unchanged():
    original=(ROOT/'tools/formal-source-junit/tc250_at_observer.py').read_text(encoding='utf-8');current=(ROOT/'tools/formal-source-junit/tc250_gnu_at_observer.py').read_text(encoding='utf-8')
    expected=original[original.index('def observe_at'):].replace("key=case['id'];wait_file(folder/(key+'.held.json'),process)\n        phase=json.loads((folder/(key+'.held.json')).read_bytes())","key=case['id'];phase=wait_json(folder/(key+'.held.json'),process)").replace("wait_file(folder/(key+'.finished.json'),process)","wait_json(folder/(key+'.finished.json'),process)")
    need(expected==current[current.index('def observe_at'):],'GNU mounted handoff changed original physical AT assertions')


def audit(folder,recheck=False):
    folder=Path(folder).resolve();need(folder.parent==(ROOT/'docs/phase-4/evidence/tc-version-matrix').resolve(),'GNU publication escaped scope')
    catalog=load(folder/'catalog.json');names={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and p!=folder/'catalog.json'}
    need(len(catalog)==len(names) and {r['path'] for r in catalog}==names,'GNU publication catalog coverage differs')
    for row in catalog:
        path=(folder/row['path']).resolve();need(path.is_relative_to(folder) and sha(path)==row['sha256'],'GNU publication catalog bytes differ')
    sources=load(folder/'checker-sources.json');need(len(sources)==len(POST) and {r['path'] for r in sources}==set(POST),'GNU checker inventory differs')
    for row in sources:need(sha(ROOT/row['path'])==row['sha256']==sha(folder/'checkers'/row['path']),'GNU actual checker source changed')
    result=load(folder/'independent-validation.json');packet=(ROOT/result['packet']).resolve();need(packet.parent==folder.parent and folder.name=='audit-'+packet.name,'GNU publication belongs to another bundle')
    observer_assertions_unchanged()
    positive=verify(packet);need(result['status']=='TC250_GNU_MATRIX_INCREMENT_VERIFIED' and result['runtime']==positive and result['counterexamples']==60 and result['control_recheck'] is True and result['production_unchanged']==897 and result['java_undo_cases']==12 and all(result[k] is False for k in ['recovery_matrix_complete','full_matrix_complete','whole_plan_complete']),'GNU published scope differs')
    need(positive['selected_owned_containers']==22 and production(folder)==897 and verify_java(folder,packet)==12 and load(folder/'global-identities.json')==branch_ledger(packet) and load(folder/'toolchain-inputs.json')==toolchain_inputs(packet),'GNU unique identities, toolchain or production baseline differs')
    proof=load(folder/'counterexamples.json');work=Path('D:/codex-builds')/('tc250-gnu-controls-'+packet.name)
    need(result['retained_controls']==str(work) and load(work/'result.json')==proof and proof['base']['positive']==positive and proof['base']['catalog_sha256']==sha(packet/'catalog.json') and proof['rejected']==60 and len(proof['controls'])==60 and proof['full_counterexamples_instantiated'] is True,'GNU actual retained counterexamples differ')
    need({r['name'] for r in proof['controls']}=={name for name,changes in mutations(packet)},'GNU counterexample obligations changed')
    for name,digest in proof['base']['sources'].items():need(sha(ROOT/'tools/formal-source-junit'/name)==digest,'GNU control source changed')
    for row in proof['controls']:need(row['rejected'] is row['catalog_recomputed'] is True and sha(work/'deltas'/(row['name']+'.json'))==row['delta_sha256'],'GNU counterexample exact byte delta differs')
    if recheck:need(controls(packet,work,True)==proof,'GNU full counterexample replay differs')
    for version in ['1.99','1.85']:
        for component in ['db','client']:
            text=(folder/('tc250-gnu-clippy-'+component+'-'+version+'.log')).read_text(encoding='utf-8');need('Finished `dev` profile' in text and '\nerror' not in text,'GNU actual selected strict target failed')
        text=(folder/('tc250-gnu-path-clippy-windows-'+version+'.log')).read_text(encoding='utf-8');need('Finished `dev` profile' in text and '\nerror' not in text,'Windows fixture strict target failed')
        text=(folder/('tc250-tcc-gnu-path-green-'+version+'.log')).read_text(encoding='utf-8');need('test result: ok. 2 passed;' in text,'Windows path-policy tests did not execute')
    for name in ['tc250-gnu-artifact-green.log','tc250-gnu-json-wait-green.log']:
        text=(folder/name).read_text(encoding='utf-8');need('Ran 2 tests' in text and '\nOK\n' in text,'GNU observer/artifact unit tests did not execute')
    first=load(folder/'initial-failure.json');origin=(ROOT/first['packet']).resolve();need(origin.parent==packet.parent and sha(origin/'catalog.json')==first['catalog_sha256'] and first['counted_in_qualified_matrix'] is False and len(load(origin/'cleanup.json'))==6,'GNU initial failure provenance differs')
    owners={r['packet'].removeprefix('docs/phase-4/evidence/tc-version-matrix/').removeprefix('gnu-normal-').removeprefix('gnu-remainder-') for r in load(packet/'assembly.json')['members']};owners.add(origin.name.removeprefix('gnu-normal-'))
    observed=load(folder/'independent-cleanup.json');need(len(observed)==len(owners)==3 and {r['owner'] for r in observed}==owners,'GNU independent resource owners differ')
    for row in observed:
        last=row['observations'][-1];need(last['exit_code']==0 and not last['stdout'].strip() and 'label=seata.tc250.recovery.owner='+row['owner'] in row['argv'],'GNU owner absence not independently proved')
    need(load(folder/'master-scope.json')['whole_plan_complete'] is False,'GNU full plan scope overstated')
    return dict(status='verified',globals=20,branches=20,cases=12,native_frames=positive['frames'],identifications=positive['identifications'],java_undo_cases=12,counterexamples=60,controls_replayed=recheck,production_unchanged=897,selected_owned_containers=22,all_attempt_owned_containers=28,recovery_matrix_complete=False,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args();print(json.dumps(audit(args.audit,args.controls),sort_keys=True))


