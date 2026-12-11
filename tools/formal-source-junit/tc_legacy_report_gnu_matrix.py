"""Build existing GNU toolchains; own Linux TC cases, SIGKILL recovery and PID-1 signals."""
import hashlib,json,os,re,shutil,subprocess,time,uuid,zipfile
from pathlib import Path
from tc250_runtime import MYSQL
ROOT=Path(__file__).resolve().parents[2]
UBUNTU='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
LABEL='seata.tc-legacy-report.gnu'
PASSWORD='tc-store-owned-fixture-only'
CASES=['mysql_transaction_store','mysql_commit_unknown','mysql_global_locks','mysql_lock_commit_unknown','mysql_recovery_engine','mysql_retry_scheduler','mysql_native_rm_channels','mysql_tc_request_service','mysql_tc_async_registration','mysql_tc_shared_identity','mysql_tc_merged_requests','mysql_tc_tls_service','mysql_tc_host','mysql_tc_certificate_auth','mysql_tc_legacy_report','mysql_tc_linux_crash']
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,value):path.write_bytes((json.dumps(value,indent=2)+'\n').encode())
def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8];out=ROOT/'docs/phase-5/evidence'/('gnu-tc-legacy-report-'+token);work=Path('D:/codex-builds')/('gnu-tc-legacy-report-'+token);out.mkdir(parents=True);work.mkdir();runtime=work/'runtime';runtime.mkdir();(runtime/'test-root').mkdir();(runtime/'tmp').mkdir();(work/'data').mkdir();commands=[];owned=[];removed=[];runs=[];suites=[];signals=[];artifacts={}
    env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config',TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    def command(label,argv,extra=None,expected=0,timeout=300):
        result=subprocess.run(list(map(str,argv)),cwd=ROOT,env=env|(extra or {}),capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW);(out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr);commands.append(dict(label=label,argv=list(map(str,argv)),exit_code=result.returncode,environment=extra or {}));save(out/'commands.json',commands)
        if expected is not None and result.returncode!=expected:raise RuntimeError(label+': '+(result.stdout+result.stderr)[-1800:].decode(errors='replace'))
        return result
    def state(name,image):
        value=json.loads(command('inspect-'+str(len(commands)),['docker','inspect',name]).stdout)[0];assert value['Image']==image and value['Config']['Labels'][LABEL]==token;return value
    def create(name,image,options,args):
        command('create-'+str(len(owned)),['docker','create','--pull=never','--name',name,'--label',LABEL+'='+token,*options,image,*args]);owned.append((name,image));state(name,image)
    def remove(name,image):
        value=state(name,image)
        if value['State']['Running']:command('stop-'+str(len(removed)),['docker','stop','--time','3',name],expected=None)
        command('remove-'+str(len(removed)),['docker','rm','-f',name]);missing=command('absence-'+str(len(removed)),['docker','inspect',name],expected=None);assert missing.returncode and b'no such object' in missing.stderr.lower();removed.append(name)
    files=[ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__),ROOT/'tools/formal-source-junit/tc250_runtime.py',ROOT/'docs/phase-5/tc-host-linux-contract.md',ROOT/'docs/phase-5/tc-certificate-auth-contract.md',ROOT/'docs/phase-5/tc-merged-dispatch-contract.md',ROOT/'docs/phase-5/go-native-registration-contract.md',ROOT/'docs/phase-5/go-rm-shared-channel-contract.md',ROOT/'docs/phase-5/tc-legacy-report-contract.md']
    for name in ['server/seata_server','crates/seata_protocol','crates/seata_transport','crates/seata_tm','crates/seata_rm','third_party/sqlx_mysql','third_party/time']:files += [p for p in (ROOT/name).rglob('*') if p.is_file()]
    source=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in sorted(files)];save(out/'source-inputs.json',source)
    with zipfile.ZipFile(out/'source-inputs.zip','w',zipfile.ZIP_DEFLATED) as z:
        for row in source:z.write(ROOT/row['path'],row['path'])
    print('TC_GNU_MATRIX '+str(out),flush=True)
    try:
        for image in [UBUNTU,MYSQL]:assert json.loads(command('image-'+image[7:19],['docker','image','inspect',image]).stdout)[0]['Id']==image
        for version,alias in [('1.99','stable'),('1.85','1.85.0')]:
            parent=ROOT.parent;flags=dict(CARGO_TARGET_DIR=str(parent/('.seata-linux-runtime-target' if version=='1.99' else '.seata-linux-runtime-target-185')),CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER='D:/Temp/seata-linux-cc.cmd',CC_x86_64_unknown_linux_gnu='D:/Temp/seata-linux-cc.cmd',AR_x86_64_unknown_linux_gnu=str(parent/'.seata-node-linux/zig-ar.cmd'),ZIG_GLOBAL_CACHE_DIR=str(parent/'.seata-node-linux/zig-global'),ZIG_LOCAL_CACHE_DIR=str(parent/'.seata-node-linux/zig-local'))
            if version=='1.85':
                inputs=parent/'.seata-linux-185-inputs';record=json.loads((inputs/'verified-component.json').read_bytes());sysroot=parent/'.seata-linux-185-sysroot';assert sha(inputs/'rust-std-1.85.0-x86_64-unknown-linux-gnu.tar.xz')==record['component_sha256'];assert all(sha(sysroot/p)==digest for p,digest in record['files'].items());save(out/'gnu-185-stdlib.json',record);flags['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS']='--sysroot='+sysroot.as_posix()
            command(version+'-rustc',['rustc','+'+alias,'-Vv']);command(version+'-sysroot',['rustc','+'+alias,'--print','sysroot']);tool_files=[Path('D:/Temp/seata-linux-cc.cmd'),Path('D:/Temp/seata-linux-cc.py'),parent/'.seata-node-linux/zig-ar.cmd'];save(out/(version+'-link-tools.json'),[dict(path=str(p),sha256=sha(p),text=p.read_text()) for p in tool_files])
            args=['cargo','+'+alias,'test','--offline','--locked','--target','x86_64-unknown-linux-gnu','-p','seata-server','--features','tls','--no-run','--message-format=json']
            result=command(version+'-build',args,extra=flags,timeout=900);rows=[json.loads(line) for line in result.stdout.splitlines() if line.startswith(b'{')];folder=work/'artifacts'/version;folder.mkdir(parents=True);built={}
            for row in rows:
                if not row.get('executable'):continue
                original=Path(row['executable']);name=row['target']['name'];key=name if row['profile']['test'] else 'host';target=folder/(original.name if key!='host' else 'seata-server');shutil.copyfile(original,target);raw=target.read_bytes();assert raw[:6]==b'\x7fELF\x02\x01' and raw[18:20]==b'\x3e\x00';markers=sorted(set(re.findall(rb'rustc version[^\x00\n]*',raw)));assert len(markers)==1 and markers[0].startswith(('rustc version '+version+'.0 ').encode());built[key]=dict(path=str(target),sha256=sha(target),test=row['profile']['test'],target=row['target'],compiler_marker=markers[0].decode())
            assert set(CASES)<=set(built) and 'host' in built;artifacts[version]=built;save(out/'artifacts.json',artifacts)
            command(version+'-clippy',['cargo','+'+alias,'clippy','--offline','--locked','--target','x86_64-unknown-linux-gnu','-p','seata-server','--features','tls','--all-targets','--','-D','warnings'],extra=flags,timeout=900);print('TC_GNU_BUILD_PASS '+version,flush=True)
        db='tc-gnu-db-'+token.replace('_','-');create(db,MYSQL,['--mount',f'type=bind,source={work/"data"},target=/var/lib/mysql','-e','MYSQL_ROOT_PASSWORD='+PASSWORD,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=tc_store'],[]);command('mysql-start',['docker','start',db]);command('mysql-ready',['docker','exec',db,'mysqladmin','-h127.0.0.1','-uroot','-p'+PASSWORD,'--wait=60','ping'],timeout=150)
        def sql(label,value):return command(label,['docker','exec',db,'mysql','-uroot','-p'+PASSWORD,'--batch','--raw','--skip-column-names','-e',value]).stdout
        def run_test(version,key,ignored=False):
            label=version+'-'+key+('-live' if ignored else '-default');name='tc-gnu-test-'+str(len(commands))+'-'+token.replace('_','-');binary=Path(artifacts[version][key]['path']);export=runtime/('export-'+version);export.mkdir(exist_ok=True)
            options=['--network','container:'+db,'--read-only','--pids-limit','128','--memory','1g','--mount',f'type=bind,source={binary.parent},target=/b,readonly','--mount',f'type=bind,source={runtime},target=/runtime','--workdir','/runtime','-e','TMPDIR=/runtime/tmp','-e','SEATA_TC_HOST_TEST_ROOT=/runtime/test-root','-e','SEATA_TC_HOST_EXECUTABLE=/b/seata-server','-e','SEATA_TC_HOST_RUNTIME_EXPORT=/runtime/export-'+version,'-e','SEATA_TC_STORE_MYSQL_PORT=3306','-e','SEATA_TC_STORE_PASSWORD='+PASSWORD,'-e','SEATA_TC_RM_JOURNAL=/runtime/'+version+'-'+key+'.journal','--entrypoint','/b/'+binary.name]
            create(name,UBUNTU,options,['--test-threads=1','--nocapture']+(['--ignored'] if ignored else []));command(label+'-start',['docker','start',name]);assert command(label+'-wait',['docker','wait',name],timeout=180).stdout.strip()==b'0';logs=command(label,['docker','logs',name]);text=(logs.stdout+logs.stderr).decode();assert 'test result: ok.' in text and '0 failed' in text
            if ignored:assert 'test result: ok. 1 passed;' in text
            remove(name,UBUNTU);return dict(version=version,test=key,label=label,passed=True)
        for version in ['1.99','1.85']:
            for key,artifact in artifacts[version].items():
                if artifact['test']:suites.append(run_test(version,key))
            for key in CASES:
                sql(version+'-'+key+'-reset','DROP DATABASE tc_store; CREATE DATABASE tc_store');runs.append(run_test(version,key,True));print('TC_GNU_CASE_PASS '+version+' '+key,flush=True)
            shutil.copyfile(runtime/(version+'-mysql_tc_linux_crash.journal'),out/(version+'-rm.journal'))
            sql(version+'-physical',"SELECT g.transaction_id,g.status,r.revision,HEX(g.xid),HEX(payload),HEX(checksum) FROM tc_store.seata_rs_tc_global_v1 g JOIN tc_store.seata_rs_tc_revision_v1 r ON r.xid=g.xid ORDER BY g.transaction_id; SELECT HEX(xid),transaction_id,revision FROM tc_store.seata_rs_tc_revision_v1 ORDER BY transaction_id; SELECT HEX(operation_id),HEX(xid),HEX(digest),revision FROM tc_store.seata_rs_tc_receipt_v1 ORDER BY operation_id; SELECT COUNT(*) FROM tc_store.seata_rs_tc_branch_v1")
            for suffix,query in [('locks','SELECT HEX(row_key),HEX(owner_xid) FROM tc_store.seata_rs_tc_row_lock_v1'),('claims','SELECT HEX(row_key),branch_id,HEX(owner_xid) FROM tc_store.seata_rs_tc_lock_claim_v1'),('branches','SELECT branch_id,HEX(xid),HEX(payload),HEX(checksum) FROM tc_store.seata_rs_tc_branch_v1'),('schedule','SELECT HEX(xid),kind,state,attempts,next_attempt_ms,last_revision FROM tc_store.seata_rs_tc_retry_v1'),('ids','SELECT next_id FROM tc_store.seata_rs_tc_id_v1 WHERE slot=1; SELECT HEX(operation_id),HEX(request_hash),allocated_id FROM tc_store.seata_rs_tc_id_receipt_v1 ORDER BY allocated_id'),('schema','SELECT version,HEX(migration_digest) FROM tc_store.seata_rs_tc_host_schema_v1 WHERE singleton=1; SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=\'tc_store\' AND engine=\'InnoDB\'')]:sql(version+'-'+suffix,query)
            for signal in ['SIGTERM','SIGINT']:
                name='tc-gnu-pid1-'+version.replace('.','')+'-'+signal.lower()+'-'+token.replace('_','-');folder=Path(artifacts[version]['host']['path']).parent
                create(name,UBUNTU,['--network','container:'+db,'--read-only','--pids-limit','64','--memory','512m','--mount',f'type=bind,source={folder},target=/b,readonly','--mount',f'type=bind,source={runtime},target=/runtime,readonly','--entrypoint','/b/seata-server'],['run','/runtime/export-'+version+'/config.json']);command(version+'-'+signal+'-start',['docker','start',name]);deadline=time.monotonic()+15
                while True:
                    current=state(name,UBUNTU);assert current['State']['Running'];logs=command(version+'-'+signal+'-ready-'+str(len(commands)),['docker','logs',name]);events=[json.loads(line) for line in logs.stdout.splitlines() if line.startswith(b'{')]
                    if events and events[0].get('event')=='ready':break
                    assert time.monotonic()<deadline;time.sleep(.05)
                assert events[0]['pid']==1 and events[0]['address']=='127.0.0.1:8091';command(version+'-'+signal+'-deliver',['docker','kill','--signal',signal,name]);assert command(version+'-'+signal+'-wait',['docker','wait',name],timeout=15).stdout.strip()==b'0';final=command(version+'-'+signal+'-logs',['docker','logs',name]);events=[json.loads(line) for line in final.stdout.splitlines() if line.startswith(b'{')];assert [event['event'] for event in events]==['ready','stopped'];signals.append(dict(version=version,signal=signal,pid=1,exit_code=0,events=events));remove(name,UBUNTU);print('TC_GNU_PID1_SIGNAL_PASS '+version+' '+signal,flush=True)
        assert all(sha(ROOT/row['path'])==row['sha256'] for row in source),'executed source changed';save(out/'result.json',dict(status='TC_GNU_LEGACY_REPORT_EXECUTED',runs=runs,suites=suites,signals=signals,whole_plan_complete=False,standalone_tc_complete=False))
    except BaseException as error:save(out/'failure.json',dict(type=type(error).__name__,message=str(error)));raise
    finally:
        for name,image in reversed(owned):
            if name not in removed:remove(name,image)
        save(out/'cleanup.json',dict(owner=token,created=len(owned),removed=len(removed),all_removed=len(owned)==len(removed)))
        save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'])
    print('TC_GNU_EVIDENCE '+str(out),flush=True)
if __name__=='__main__':main()
