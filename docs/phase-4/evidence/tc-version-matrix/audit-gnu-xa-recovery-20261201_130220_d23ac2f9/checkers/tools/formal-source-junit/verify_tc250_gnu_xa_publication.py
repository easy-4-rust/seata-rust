"""Read-only publication audit of original TC 2.5 GNU XA three-host recovery."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tc250_runtime import ROOT,load
from verify_tc250_matrix import need,sha
from verify_tc250_gnu_xa_recovery import verify
from tc250_gnu_xa_controls import run as controls,mutations

BASELINE='a40b1ab62565a7eb32eb1ad007485e137a57c54a'
NEW=['tc250_gnu_xa_recovery.py','tc250_gnu_xa_service.py','tc250_gnu_xa_wire.py','tc250_gnu_xa_lifecycle.py','verify_tc250_gnu_xa_recovery.py','tc250_gnu_xa_controls.py','verify_tc250_gnu_xa_publication.py','publish_tc250_gnu_xa_recovery.py']
SHARED=['tc250_runtime.py','tc250_owned_service.py','tc250_gnu_service.py','tc250_gnu_recovery_service.py','tc250_gnu_artifact.py','tc250_gnu_tcc_observer.py','tc250_host_recovery.py','tc250_xa_identity.py','validate_linux_xa_end_trace.py','verify_tc250_matrix.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py','verify_tcc_host.py','tcc_load_controls.py','tc250_recovery_controls.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py']
POST=['tools/formal-source-junit/'+name for name in NEW+SHARED]+['tools/formal-rm-java/validate.py','tools/java-go-at-shared-lock/wire.py','tools/java-go-at-shared-lock/proxy.py','tools/go-java-v1-real-at/verify.py','docs/phase-4/tc-250-gnu-xa-recovery-contract.md']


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
        flags=artifacts[version+'-live_xa_host_producer']['environment'];sysroot=Path(flags['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS'].removeprefix('--sysroot=')) if version=='1.85' else compiler_root
        library=sysroot/'lib/rustlib/x86_64-unknown-linux-gnu/lib';paths=sorted(p for p in library.rglob('*') if p.is_file());need(paths,'GNU standard-library source inventory empty')
        result[version]=dict(compiler_root=str(compiler_root),sysroot=str(sysroot),compiler_sha256=sha(compiler_root/'bin/rustc.exe'),libraries=[dict(path=p.relative_to(sysroot).as_posix(),sha256=sha(p)) for p in paths])
    for name,path in [('cc.cmd',Path('D:/Temp/seata-linux-cc.cmd')),('cc.py',Path('D:/Temp/seata-linux-cc.py')),('ar.cmd',ROOT.parent/'.seata-node-linux/zig-ar.cmd')]:
        need((part/name).read_bytes()==path.read_bytes(),'GNU executed linker input changed');result[name]=dict(path=str(path),sha256=sha(path))
    return result


def identities(packet):
    result=[dict(case=r['folder'],direction=r['direction'],xid=r['checkpoint']['xid'],branch_id=r['checkpoint']['branch_id'],resource=r['checkpoint']['resource_id']) for r in load(packet/'cases.json')];need(len(result)==len({r['xid'] for r in result})==len({(r['xid'],r['branch_id']) for r in result})==4,'GNU XA original identities collided');return result


def normal_graphs(packet):
    commands={r['label']:r for r in load(packet/'commands.json')}
    for key,artifact in load(packet/'artifacts.json').items():
        build=commands[artifact['build_label']];emitted=[json.loads(line) for line in (packet/(build['label']+'.stdout')).read_bytes().splitlines() if line.startswith(b'{')];db,=[r for r in emitted if r.get('reason')=='compiler-artifact' and r['target']['name']=='seata_db_mysql'];need('xa' in db['features'] and 'experimental_changed_commit' not in db['features'],'GNU XA actual feature graph differs')


def audit(folder,recheck=False):
    folder=Path(folder).resolve();need(folder.parent==(ROOT/'docs/phase-4/evidence/tc-version-matrix').resolve(),'GNU XA audit escaped scope');catalog=load(folder/'catalog.json');names={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and p.name!='catalog.json'};need(len(catalog)==len(names) and {r['path'] for r in catalog}==names,'GNU XA audit catalog coverage differs')
    for row in catalog:
        path=(folder/row['path']).resolve();need(path.is_relative_to(folder) and sha(path)==row['sha256'],'GNU XA audit digest differs')
    sources=load(folder/'checker-sources.json');need(len(sources)==len(POST) and {r['path'] for r in sources}==set(POST),'GNU XA checker inventory differs')
    for row in sources:need(sha(ROOT/row['path'])==row['sha256']==sha(folder/'checkers'/row['path']),'GNU XA checker source changed')
    result=load(folder/'independent-validation.json');packet=(ROOT/result['packet']).resolve();need(packet.parent==folder.parent and folder.name=='audit-'+packet.name,'GNU XA audit belongs to another packet');positive=verify(packet);normal_graphs(packet)
    need(result['status']=='TC250_GNU_XA_RECOVERY_INCREMENT_VERIFIED' and result['recovery']==positive and result['control_recheck'] is True and result['production_unchanged']==production(folder)==897 and all(result[k] is False for k in ['full_matrix_complete','whole_plan_complete']),'GNU XA publication scope differs')
    need(load(folder/'identity-ledger.json')==identities(packet) and load(folder/'toolchain-inputs.json')==toolchain_inputs(packet),'GNU XA original identity/toolchain provenance differs')
    proof=load(folder/'counterexamples.json');work=Path('D:/codex-builds')/('tc250-gnu-xa-controls-'+packet.name);expected={name for name,changes in mutations(packet)};need(result['retained_controls']==str(work) and proof==load(work/'result.json') and proof['base']['positive']==positive and proof['base']['catalog_sha256']==sha(packet/'catalog.json') and proof['full_counterexamples_instantiated'] is True and len(expected)==len(proof['controls'])==proof['rejected']==result['counterexamples'] and expected=={r['name'] for r in proof['controls']},'GNU XA retained complete counterexamples differ')
    for name,digest in proof['base']['sources'].items():need(sha(ROOT/'tools/formal-source-junit'/name)==digest,'GNU XA actual control source changed')
    for row in proof['controls']:need(row['rejected'] is row['catalog_recomputed'] is True and sha(work/'deltas'/(row['name']+'.json'))==row['delta_sha256'],'GNU XA retained instantiated delta differs')
    if recheck:need(controls(packet,work,True)==proof,'GNU XA complete counterexample recheck differs')
    for version in ['1.99','1.85']:
        for role,package,target,kind in [('host','seata-mysql-rm-host','seata-mysql-rm-host','--bin'),('producer','seata-db-mysql','live_xa_host_producer','--test')]:
            name='tc250-gnu-xa-clippy-'+role+'-'+version;record=load(folder/(name+'.json'));text=(folder/(name+'.log')).read_text(encoding='utf-8');need(record['exit_code']==0 and record['environment']==load(packet/'artifacts.json')[version+'-'+target]['environment'] and record['argv']==['cargo','+'+('stable' if version=='1.99' else '1.85.0'),'clippy','--offline','--locked','--target','x86_64-unknown-linux-gnu','-p',package,'--features','xa',kind,target,'--','-D','warnings'] and 'Finished `dev` profile' in text and '\nerror' not in text,'GNU XA actual strict target failed')
    absence=load(folder/'independent-cleanup.json');need(absence['exit_code']==0 and not absence['stdout'].strip() and absence['owner']==packet.name.removeprefix('gnu-xa-recovery-') and absence['argv']==['docker','--config','D:/Temp/seata-docker-config','ps','-a','--filter','label=seata.tc250.recovery.owner='+absence['owner'],'--format','{{.ID}}'],'GNU XA actual owner absence not proved');need(load(folder/'master-scope.json')['whole_plan_complete'] is False,'GNU XA promoted whole goal')
    return dict(status='verified',recovery=positive,counterexamples=len(expected),controls_replayed=recheck,production_unchanged=897,owned_containers=19,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args();print(json.dumps(audit(args.audit,args.controls),sort_keys=True))
