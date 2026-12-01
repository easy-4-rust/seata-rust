"""Read-only publication gate for original TC 2.5 GNU split-role TLS TCC."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import zipfile
from tc250_runtime import ROOT,load
from verify_tc250_matrix import need,sha
from verify_tc250_gnu_tcc_security import verify
from tc250_gnu_tcc_security_controls import run as controls,mutations

BASELINE='e61ed53f0a96e10754167d5995f5b14c66ae45ba'
NEW=['tc250_gnu_tcc_security.py','tc250_gnu_tcc_security_service.py','test_tc250_gnu_tcc_security_redaction.py','tc250_gnu_tcc_security_observer.py','tc250_gnu_tcc_security_wire.py','tc250_gnu_tcc_security_lifecycle.py','tc250_gnu_tcc_security_database.py','tc250_gnu_tcc_security_controls.py','verify_tc250_gnu_tcc_security.py','verify_tc250_gnu_tcc_security_publication.py','publish_tc250_gnu_tcc_security.py']
SHARED=['tc250_runtime.py','tc250_owned_service.py','tc250_gnu_service.py','tc250_gnu_recovery_service.py','tc250_gnu_tcc_service.py','tc250_gnu_artifact.py','tc250_gnu_at_observer.py','tc250_gnu_tcc_observer.py','tc250_host_recovery.py','tc250_tcc_recovery.py','verify_tc250_matrix.py','verify_tc_250_preparation.py','prepare_tc_250.py','tc_250_release.py','verify_tcc_host.py','verify_linux_tcc_host.py','verify_linux_tcc_security.py','linux_tcc_security.py','linux_rm_host_mysql_tls.py','tcc_security_grants.py','tcc_load_controls.py','tc250_recovery_controls.py','rm_host_recovery_proxy.py','rm_host_process_proxy.py','java_writer_jdbc_profile_tc.py']
POST=['tools/formal-source-junit/'+name for name in NEW+SHARED]+['tools/formal-rm-java/validate.py','tools/java-go-at-shared-lock/wire.py','tools/java-go-at-shared-lock/proxy.py','tools/go-java-v1-real-at/verify.py','docs/phase-4/tc-250-gnu-tcc-security-contract.md','docs/phase-4/mysql-rm-host-tcc-security-contract.md','deploy/mysql/tcc_writer_grants.sql.in','deploy/mysql/tcc_rm_grants.sql.in','deploy/mysql/at_metadata_grants.sql.in']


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
        for branch in case['tried']['branches']:result.append(dict(case=case['folder'],direction=case['direction'],mode=case['mode'],xid=branch['xid'],branch_id=branch['branch_id'],resource=branch['resource_id'],application_data=branch['application_data']))
    need(len(result)==len({(r['xid'],r['branch_id']) for r in result})==32 and len({r['xid'] for r in result})==16,'Security publication original identities collided');return result


def normal_graphs(packet):
    commands={r['label']:r for r in load(packet/'commands.json')}
    for key,artifact in load(packet/'artifacts.json').items():
        build=commands[artifact['build_label']];emitted=[json.loads(line) for line in (packet/(build['label']+'.stdout')).read_bytes().splitlines() if line.startswith(b'{')];db,=[r for r in emitted if r.get('reason')=='compiler-artifact' and r['target']['name']=='seata_db_mysql'];need('tcc' in db['features'] and 'experimental_changed_commit' not in db['features'],'Security actual production feature graph differs')


def archive_private_absent(folder,packet):
    hashes=set(load(packet/'credential-bindings.json')['identities'].values());owner=packet.name.removeprefix('gnu-tcc-security-');work=Path('D:/codex-builds')/('tc250-gnu-tcc-security-'+owner);keys=[p.read_bytes() for p in (work/'mysql-server-tls').glob('*') if p.is_file() and '.key.' in p.name]
    def check(raw):
        need(not any(hashlib.sha256(p).hexdigest() in hashes for p in re.findall(rb'(?<![a-fA-F0-9])[a-f0-9]{48}(?![a-fA-F0-9])',raw)),'Private actual credential leaked into security publication');need(not any(key in raw for key in keys),'Private actual PKI leaked into security publication')
    for path in folder.rglob('*'):
        if path.is_file():
            check(path.read_bytes())
            if path.suffix=='.zip':
                with zipfile.ZipFile(path) as archive:
                    for name in archive.namelist():check(archive.read(name))


def audit(folder,recheck=False):
    folder=Path(folder).resolve();need(folder.parent==(ROOT/'docs/phase-4/evidence/tc-version-matrix').resolve(),'Security publication escaped owner');catalog=load(folder/'catalog.json');names={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and p.name!='catalog.json'};need(len(catalog)==len(names) and {r['path'] for r in catalog}==names,'Security publication catalog coverage differs')
    for row in catalog:
        path=(folder/row['path']).resolve();need(path.is_relative_to(folder) and sha(path)==row['sha256'],'Security publication digest differs')
    sources=load(folder/'checker-sources.json');need(len(sources)==len(POST) and {r['path'] for r in sources}==set(POST),'Security actual checker inventory differs')
    for row in sources:need(sha(ROOT/row['path'])==row['sha256']==sha(folder/'checkers'/row['path']),'Security executed checker source changed')
    result=load(folder/'independent-validation.json');packet=(ROOT/result['packet']).resolve();need(packet.parent==folder.parent and folder.name=='audit-'+packet.name,'Security publication belongs to another packet');positive=verify(packet);normal_graphs(packet)
    need(result['status']=='TC250_GNU_TCC_SECURITY_INCREMENT_VERIFIED' and result['recovery']==positive and result['control_recheck'] is True and result['production_unchanged']==production(folder)==897 and all(result[k] is False for k in ['full_security_gate','full_matrix_complete','whole_plan_complete']),'Security published scope differs');need(load(folder/'identity-ledger.json')==identities(packet) and load(folder/'toolchain-inputs.json')==toolchain_inputs(packet),'Security original identity/toolchain binding differs')
    original=load(folder/'runtime-original-catalog.json');expected={p.relative_to(packet).as_posix() for p in packet.rglob('*') if p.is_file() and p!=packet/'catalog.json' and not p.is_relative_to(packet/'independent-observer')};need({r['path'] for r in original}==expected and len(original)==len(expected),'Security original runtime catalog append inventory differs')
    for row in original:need(sha(packet/row['path'])==row['sha256'],'Security runtime bytes changed while independent observations were appended')
    observer=Path('D:/codex-builds')/('tc250-gnu-tcc-security-observer-'+packet.name.removeprefix('gnu-tcc-security-'));need(sha(folder/'runtime-original-catalog.json')==sha(observer/'runtime-original-catalog.json'),'Security original controller catalog not retained')
    proof=load(folder/'counterexamples.json');work=Path('D:/codex-builds')/('tc250-gnu-tcc-security-controls-'+packet.name);expected_controls={name for name,changes in mutations(packet)};need(result['retained_controls']==str(work) and proof==load(work/'result.json') and proof['base']['positive']==positive and proof['base']['catalog_sha256']==sha(packet/'catalog.json') and proof['full_counterexamples_instantiated'] is True and proof['workers']==4 and len(expected_controls)==447==len(proof['controls'])==proof['rejected']==result['counterexamples'] and expected_controls=={r['name'] for r in proof['controls']},'Security retained complete counterexamples differ')
    for name,digest in proof['base']['sources'].items():need(sha(ROOT/'tools/formal-source-junit'/name)==digest,'Security actual counterexample source changed')
    for row in proof['controls']:need(row['rejected'] is row['catalog_recomputed'] is True and row['worker'] in range(4) and sha(work/'deltas'/(row['name']+'.json'))==row['delta_sha256'],'Security complete instantiated delta differs')
    if recheck:need(controls(packet,work,True)==proof,'Security actual complete counterexample replay differs')
    for version in ['1.99','1.85']:
        name='tc250-gnu-tcc-security-clippy-'+version;record=load(folder/(name+'.json'));text=(folder/(name+'.log')).read_text(encoding='utf-8');need(record['exit_code']==0 and record['environment']==load(packet/'artifacts.json')[version+'-live_tcc_host']['environment'] and record['argv']==['cargo','+'+('stable' if version=='1.99' else '1.85.0'),'clippy','--offline','--locked','--target','x86_64-unknown-linux-gnu','-p','seata-mysql-rm-host','--features','tcc','--test','live_tcc_host','--test','live_tcc_journal_replay','--','-D','warnings'] and 'Finished `dev` profile' in text and '\nerror' not in text,'Security actual strict target failed')
    regression=load(folder/'redaction-regression.json');need(regression==dict(red_exit_code=1,red_failures=2,green_exit_code=0,green_tests=3,old_command_sha256=sha(ROOT/'tools/formal-source-junit/tc250_owned_service.py'),test_source_sha256=sha(ROOT/'tools/formal-source-junit/test_tc250_gnu_tcc_security_redaction.py')) and 'FAILED (failures=2)' in (folder/'tc250-gnu-tcc-security-redaction-red.log').read_text() and 'Ran 3 tests' in (folder/'tc250-gnu-tcc-security-redaction-green.log').read_text() and 'OK' in (folder/'tc250-gnu-tcc-security-redaction-green.log').read_text(),'Security before-write redaction RED/GREEN missing')
    absence=load(folder/'independent-cleanup.json');last=absence['observations'][-1];need(last['exit_code']==0 and not last['stdout'].strip() and absence['argv']==['docker','--config','D:/Temp/seata-docker-config','ps','-a','--filter','label=seata.tc250.recovery.owner='+packet.name.removeprefix('gnu-tcc-security-'),'--format','{{.ID}}'],'Security actual owned resources not independently proved absent');need(load(folder/'master-scope.json')['whole_plan_complete'] is False,'Security whole plan overstated');archive_private_absent(folder,packet)
    return dict(status='verified',recovery=positive,counterexamples=447,controls_replayed=recheck,production_unchanged=897,owned_containers=79,full_security_gate=False,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args();print(json.dumps(audit(args.audit,args.controls),sort_keys=True))
