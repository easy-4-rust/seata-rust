"""Read-only audit of the original 2.5.0 GNU AT host recovery publication."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tc250_runtime import ROOT,PREPARATION,load
from tc250_client_oracle import verify as client_dependencies
from verify_tc250_publication import semantic_json
from verify_tc250_matrix import need,sha
from verify_tc250_gnu_at_recovery import verify
from tc250_gnu_at_controls import run as controls,mutations

BASELINE='dc1aebf3dd84ae7365d5bf8c089b0513408ea148'
NEW=['tc250_gnu_at_recovery.py','tc250_gnu_recovery_service.py','tc250_gnu_recovery_wire.py','tc250_gnu_at_lifecycle.py','verify_tc250_gnu_at_recovery.py','tc250_gnu_at_controls.py','verify_tc250_gnu_at_publication.py','publish_tc250_gnu_at_recovery.py']
SHARED=['tc250_runtime.py','tc250_owned_service.py','tc250_gnu_service.py','tc250_gnu_artifact.py','tc250_gnu_at_observer.py','tc250_host_recovery.py','tc250_recovery_wire.py','tc250_recovery_controls.py','verify_tc250_recovery.py','verify_tc250_matrix.py','tc250_recovery_undo.py','tc250_client_oracle.py','tc250_client_release.py','verify_tc250_publication.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py','verify_tcc_host.py','tcc_load_controls.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py','SqlMatrixUndoOracle.java']
POST=['tools/formal-source-junit/'+name for name in NEW+SHARED]+['tools/formal-rm-java/validate.py','tools/java-go-at-shared-lock/wire.py','tools/java-go-at-shared-lock/proxy.py','tools/go-java-v1-real-at/verify.py','docs/phase-4/tc-250-gnu-at-recovery-contract.md']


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
    return 4


def toolchain_inputs(packet):
    result={};part=packet;commands=load(part/'commands.json');artifacts=load(part/'artifacts.json')
    for version in ['1.99','1.85']:
        observed,=[r for r in commands if r['label'].startswith('compiler-sysroot-'+version+'-')];compiler_root=Path((part/(observed['label']+'.stdout')).read_text(encoding='utf-8').strip())
        flags=artifacts[version+'-live_rm_host_recovery']['environment'];sysroot=Path(flags['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS'].removeprefix('--sysroot=')) if version=='1.85' else compiler_root
        library=sysroot/'lib/rustlib/x86_64-unknown-linux-gnu/lib';paths=sorted(p for p in library.rglob('*') if p.is_file());need(paths,'GNU standard-library source inventory empty')
        result[version]=dict(compiler_root=str(compiler_root),sysroot=str(sysroot),compiler_sha256=sha(compiler_root/'bin/rustc.exe'),libraries=[dict(path=p.relative_to(sysroot).as_posix(),sha256=sha(p)) for p in paths])
    for name,path in [('cc.cmd',Path('D:/Temp/seata-linux-cc.cmd')),('cc.py',Path('D:/Temp/seata-linux-cc.py')),('ar.cmd',ROOT.parent/'.seata-node-linux/zig-ar.cmd')]:
        need((part/name).read_bytes()==path.read_bytes(),'GNU executed linker input changed');result[name]=dict(path=str(path),sha256=sha(path))
    return result


def identity_ledger(packet):
    rows=[]
    for case in load(packet/'cases.json'):
        phase=case['phase'];rows.append(dict(case=case['folder'],xid=phase['xid'],branch_id=phase['branch_id'],resource=phase['resource'],direction=case['direction']))
    need(len(rows)==len({r['xid'] for r in rows})==len({(r['xid'],r['branch_id']) for r in rows})==4,'GNU AT original global/branch population duplicated')
    return rows


def normal_host_graphs(packet):
    artifacts=load(packet/'artifacts.json');commands={r['label']:r for r in load(packet/'commands.json')}
    for version in ['1.99','1.85']:
        build=commands[artifacts[version+'-seata-mysql-rm-host']['build_label']];emitted=[json.loads(line) for line in (packet/(build['label']+'.stdout')).read_bytes().splitlines() if line.startswith(b'{')]
        db,=[r for r in emitted if r.get('reason')=='compiler-artifact' and r['target']['name']=='seata_db_mysql'];need('experimental_changed_commit' not in db['features'],'GNU AT host database graph enabled writer-only feature')


def audit(folder,recheck=False):
    folder=Path(folder).resolve();need(folder.parent==(ROOT/'docs/phase-4/evidence/tc-version-matrix').resolve(),'GNU AT publication escaped scope')
    catalog=load(folder/'catalog.json');names={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and p!=folder/'catalog.json'}
    need(len(catalog)==len(names) and {r['path'] for r in catalog}==names,'GNU AT publication catalog coverage differs')
    for row in catalog:
        path=(folder/row['path']).resolve();need(path.is_relative_to(folder) and sha(path)==row['sha256'],'GNU AT publication catalog digest differs')
    sources=load(folder/'checker-sources.json');need(len(sources)==len(POST) and {r['path'] for r in sources}==set(POST),'GNU AT checker source inventory differs')
    for row in sources:need(sha(ROOT/row['path'])==row['sha256']==sha(folder/'checkers'/row['path']),'GNU AT actual checker source changed')
    result=load(folder/'independent-validation.json');packet=(ROOT/result['packet']).resolve();need(packet.parent==folder.parent and folder.name=='audit-'+packet.name,'GNU AT publication belongs to another packet')
    positive=verify(packet);normal_host_graphs(packet)
    need(result['status']=='TC250_GNU_AT_RECOVERY_INCREMENT_VERIFIED' and result['recovery']==positive and result['control_recheck'] is True and result['counterexamples']==70 and result['java_undo_cases']==4 and result['production_unchanged']==897 and all(result[k] is False for k in ['tcc_xa_recovery_complete','full_matrix_complete','whole_plan_complete']),'GNU AT published scope differs')
    need(production(folder)==897 and verify_java(folder,packet)==4 and load(folder/'identity-ledger.json')==identity_ledger(packet) and load(folder/'toolchain-inputs.json')==toolchain_inputs(packet),'GNU AT production/identity/toolchain/Java provenance differs')
    proof=load(folder/'counterexamples.json');work=Path('D:/codex-builds')/('tc250-gnu-at-controls-'+packet.name)
    need(result['retained_controls']==str(work) and load(work/'result.json')==proof and proof['base']['positive']==positive and proof['base']['catalog_sha256']==sha(packet/'catalog.json') and proof['rejected']==70 and len(proof['controls'])==70 and proof['full_counterexamples_instantiated'] is True,'GNU AT retained full counterexample binding differs')
    need({r['name'] for r in proof['controls']}=={name for name,changes in mutations(packet)},'GNU AT counterexample obligations changed')
    for name,digest in proof['base']['sources'].items():need(sha(ROOT/'tools/formal-source-junit'/name)==digest,'GNU AT control source changed')
    for row in proof['controls']:need(row['rejected'] is row['catalog_recomputed'] is True and sha(work/'deltas'/(row['name']+'.json'))==row['delta_sha256'],'GNU AT exact byte counterexample delta differs')
    if recheck:need(controls(packet,work,True)==proof,'GNU AT actual full counterexample replay differs')
    for version in ['1.99','1.85']:
        for component in ['host','producer']:
            text=(folder/('tc250-gnu-at-clippy-'+component+'-'+version+'.log')).read_text(encoding='utf-8');need('Finished `dev` profile' in text and '\nerror' not in text,'GNU AT actual selected strict target failed')
    cleanup=load(folder/'independent-cleanup.json');last=cleanup['observations'][-1];need(last['exit_code']==0 and not last['stdout'].strip() and 'label=seata.tc250.recovery.owner='+packet.name.removeprefix('gnu-at-recovery-') in cleanup['argv'],'GNU AT actual owned resources not independently proved absent')
    need(load(folder/'master-scope.json')['whole_plan_complete'] is False,'GNU AT full-plan scope overstated')
    return dict(status='verified',recovery=positive,java_undo_cases=4,counterexamples=70,controls_replayed=recheck,owned_containers=15,production_unchanged=897,tcc_xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args();print(json.dumps(audit(args.audit,args.controls),sort_keys=True))
