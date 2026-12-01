"""Read-only publication gate for original TC 2.5 GNU TCC host recovery."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tc250_runtime import ROOT,load
from verify_tc250_matrix import need,sha
from verify_tc250_gnu_tcc_recovery import verify
from tc250_gnu_tcc_controls import run as controls,mutations

BASELINE='a40b1ab62565a7eb32eb1ad007485e137a57c54a'
NEW=['tc250_gnu_tcc_recovery.py','tc250_gnu_tcc_service.py','tc250_gnu_tcc_observer.py','test_tc250_gnu_tcc_observer.py','tc250_gnu_tcc_wire.py','tc250_gnu_tcc_lifecycle.py','verify_tc250_gnu_tcc_recovery.py','tc250_gnu_tcc_controls.py','verify_tc250_gnu_tcc_publication.py','publish_tc250_gnu_tcc_recovery.py']
SHARED=['tc250_runtime.py','tc250_owned_service.py','tc250_gnu_service.py','tc250_gnu_recovery_service.py','tc250_gnu_artifact.py','tc250_gnu_at_observer.py','tc250_host_recovery.py','tc250_tcc_recovery.py','verify_tc250_matrix.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py','verify_tcc_host.py','verify_linux_tcc_host.py','tcc_load_controls.py','tc250_recovery_controls.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py']
POST=['tools/formal-source-junit/'+name for name in NEW+SHARED]+['tools/formal-rm-java/validate.py','tools/java-go-at-shared-lock/wire.py','tools/java-go-at-shared-lock/proxy.py','tools/go-java-v1-real-at/verify.py','docs/phase-4/tc-250-gnu-tcc-recovery-contract.md']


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


def toolchain_inputs(packet):
    result={};part=packet;commands=load(part/'commands.json');artifacts=load(part/'artifacts.json')
    for version in ['1.99','1.85']:
        observed,=[r for r in commands if r['label'].startswith('compiler-sysroot-'+version+'-')];compiler_root=Path((part/(observed['label']+'.stdout')).read_text(encoding='utf-8').strip())
        flags=artifacts[version+'-live_tcc_host']['environment'];sysroot=Path(flags['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS'].removeprefix('--sysroot=')) if version=='1.85' else compiler_root
        library=sysroot/'lib/rustlib/x86_64-unknown-linux-gnu/lib';paths=sorted(p for p in library.rglob('*') if p.is_file());need(paths,'GNU standard-library source inventory empty')
        result[version]=dict(compiler_root=str(compiler_root),sysroot=str(sysroot),compiler_sha256=sha(compiler_root/'bin/rustc.exe'),libraries=[dict(path=p.relative_to(sysroot).as_posix(),sha256=sha(p)) for p in paths])
    for name,path in [('cc.cmd',Path('D:/Temp/seata-linux-cc.cmd')),('cc.py',Path('D:/Temp/seata-linux-cc.py')),('ar.cmd',ROOT.parent/'.seata-node-linux/zig-ar.cmd')]:
        need((part/name).read_bytes()==path.read_bytes(),'GNU executed linker input changed');result[name]=dict(path=str(path),sha256=sha(path))
    return result


def identities(packet):
    result=[]
    for case in load(packet/'cases.json'):
        for branch in case['tried']['branches']:result.append(dict(case=case['folder'],direction=case['direction'],xid=branch['xid'],branch_id=branch['branch_id'],resource=branch['resource_id'],application_data=branch['application_data']))
    need(len(result)==len({(r['xid'],r['branch_id']) for r in result})==16 and len({r['xid'] for r in result})==8,'GNU TCC original identity population collided')
    return result


def normal_graphs(packet):
    commands={r['label']:r for r in load(packet/'commands.json')}
    for key,artifact in load(packet/'artifacts.json').items():
        build=commands[artifact['build_label']];emitted=[json.loads(line) for line in (packet/(build['label']+'.stdout')).read_bytes().splitlines() if line.startswith(b'{')];db,=[r for r in emitted if r.get('reason')=='compiler-artifact' and r['target']['name']=='seata_db_mysql']
        need('tcc' in db['features'] and 'experimental_changed_commit' not in db['features'],'GNU TCC normal production feature graph differs')


def audit(folder,recheck=False):
    folder=Path(folder).resolve();need(folder.parent==(ROOT/'docs/phase-4/evidence/tc-version-matrix').resolve(),'GNU TCC audit escaped scope')
    catalog=load(folder/'catalog.json');names={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and p.name!='catalog.json'};need(len(catalog)==len(names) and {r['path'] for r in catalog}==names,'GNU TCC audit catalog coverage differs')
    for row in catalog:
        path=(folder/row['path']).resolve();need(path.is_relative_to(folder) and sha(path)==row['sha256'],'GNU TCC audit digest differs')
    sources=load(folder/'checker-sources.json');need(len(sources)==len(POST) and {r['path'] for r in sources}==set(POST),'GNU TCC checker coverage differs')
    for row in sources:need(sha(ROOT/row['path'])==row['sha256']==sha(folder/'checkers'/row['path']),'GNU TCC checker source changed')
    result=load(folder/'independent-validation.json');packet=(ROOT/result['packet']).resolve();need(packet.parent==folder.parent and folder.name=='audit-'+packet.name,'GNU TCC audit belongs to another packet')
    positive=verify(packet);normal_graphs(packet);need(result['recovery']==positive and result['status']=='TC250_GNU_TCC_RECOVERY_INCREMENT_VERIFIED' and result['control_recheck'] is True and result['production_unchanged']==production(folder)==897 and all(result[k] is False for k in ['xa_recovery_complete','full_matrix_complete','whole_plan_complete']),'GNU TCC publication scope differs')
    need(load(folder/'identity-ledger.json')==identities(packet) and load(folder/'toolchain-inputs.json')==toolchain_inputs(packet),'GNU TCC identity/toolchain provenance differs')
    proof=load(folder/'counterexamples.json');work=Path('D:/codex-builds')/('tc250-gnu-tcc-controls-'+packet.name);expected={name for name,changes in mutations(packet)}
    need(result['retained_controls']==str(work) and proof==load(work/'result.json') and proof['base']['positive']==positive and proof['base']['catalog_sha256']==sha(packet/'catalog.json') and proof['full_counterexamples_instantiated'] is True and len(expected)==proof['rejected']==len(proof['controls'])==result['counterexamples'] and expected=={r['name'] for r in proof['controls']},'GNU TCC retained full counterexamples differ')
    for name,digest in proof['base']['sources'].items():need(sha(ROOT/'tools/formal-source-junit'/name)==digest,'GNU TCC control source changed')
    for row in proof['controls']:need(row['rejected'] is row['catalog_recomputed'] is True and sha(work/'deltas'/(row['name']+'.json'))==row['delta_sha256'],'GNU TCC actual counterexample delta differs')
    if recheck:need(controls(packet,work,True)==proof,'GNU TCC actual full counterexample replay differs')
    for version in ['1.99','1.85']:
        name='tc250-gnu-tcc-clippy-'+version;record=load(folder/(name+'.json'));text=(folder/(name+'.log')).read_text(encoding='utf-8');need(record['exit_code']==0 and record['environment']==load(packet/'artifacts.json')[version+'-live_tcc_host']['environment'] and record['argv']==['cargo','+'+('stable' if version=='1.99' else '1.85.0'),'clippy','--offline','--locked','--target','x86_64-unknown-linux-gnu','-p','seata-mysql-rm-host','--features','tcc','--test','live_tcc_host','--test','live_tcc_journal_replay','--','-D','warnings'] and 'Finished `dev` profile' in text and '\nerror' not in text,'GNU TCC strict target did not pass')
    regression=load(folder/'observer-regression.json');need(regression==dict(exit_code=0,tests=3,red_exit_code=1) and 'FAILED (errors=1)' in (folder/'tc250-gnu-tcc-observer-red.log').read_text() and 'Ran 3 tests' in (folder/'tc250-gnu-tcc-observer-green.log').read_text() and 'OK' in (folder/'tc250-gnu-tcc-observer-green.log').read_text(),'GNU TCC terminal-marker regression evidence absent')
    absence=load(folder/'independent-cleanup.json');need(len(absence['owners'])==2,'GNU TCC failed/accepted run owners missing')
    for row in absence['owners']:need(row['exit_code']==0 and not row['stdout'].strip() and row['argv']==['docker','--config','D:/Temp/seata-docker-config','ps','-a','--filter','label=seata.tc250.recovery.owner='+row['owner'],'--format','{{.ID}}'],'GNU TCC owned resources remain or actual query differs')
    failed=load(folder/'failed-attempt.json');failed_packet=ROOT/failed['packet'];need(failed_packet.name=='gnu-tcc-recovery-'+absence['owners'][0]['owner'] and load(failed_packet/'failure.json')['completed_cases']==[] and failed['containers']==9 and len(load(failed_packet/'cleanup.json'))==9 and all(r['removed'] for r in load(failed_packet/'cleanup.json')),'GNU TCC failed attempt was promoted or not cleaned')
    failed_catalog=load(failed_packet/'catalog.json');need(sha(failed_packet/'catalog.json')==failed['catalog_sha256'] and {r['path'] for r in failed_catalog}=={p.relative_to(failed_packet).as_posix() for p in failed_packet.rglob('*') if p.is_file() and p.name!='catalog.json'},'GNU TCC failed-attempt retention inventory differs')
    for row in failed_catalog:need(sha(failed_packet/row['path'])==row['sha256'],'GNU TCC failed-attempt original bytes changed')
    need(absence['owners'][1]['owner']==packet.name.removeprefix('gnu-tcc-recovery-') and load(folder/'master-scope.json')['whole_plan_complete'] is False,'GNU TCC full goal overstated')
    return dict(status='verified',recovery=positive,counterexamples=len(expected),controls_replayed=recheck,production_unchanged=897,owned_containers=54,xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args();print(json.dumps(audit(args.audit,args.controls),sort_keys=True))
