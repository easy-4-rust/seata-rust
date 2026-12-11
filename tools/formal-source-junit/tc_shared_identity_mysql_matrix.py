"""Own actual MySQL and dual-toolchain coordinator store runtime evidence."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
import uuid
import zipfile

ROOT=Path(__file__).resolve().parents[2]
from tc250_runtime import MYSQL
assert len(MYSQL)==71
PASSWORD='tc-store-owned-fixture-only'


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8];out=ROOT/'docs/phase-5/evidence'/('mysql-tc-shared-identity-'+token);work=Path('D:/codex-builds')/('tc-shared-identity-'+token);out.mkdir(parents=True);(work/'data').mkdir(parents=True);commands=[];created=False;name='tc-shared-identity-'+token.replace('_','-')
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),DOCKER_CONFIG='D:/Temp/seata-docker-config',CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    def command(label,argv,expected=0,extra=None,timeout=300):
        result=subprocess.run(list(map(str,argv)),cwd=ROOT,env=env|(extra or {}),capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW);(out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr);commands.append(dict(label=label,argv=list(map(str,argv)),exit_code=result.returncode,environment=extra or {}));save(out/'commands.json',commands)
        if expected is not None and result.returncode!=expected:raise RuntimeError(label+': '+(result.stdout+result.stderr)[-1800:].decode(errors='replace'))
        return result
    def inspect():return json.loads(command('inspect-'+str(len(commands)),['docker','inspect',name]).stdout)[0]
    sources=[p for p in (ROOT/'crates/seata_tm').rglob('*') if p.is_file()]+[p for p in (ROOT/'crates/seata_rm').rglob('*') if p.is_file()]+[p for p in (ROOT/'crates/seata_transport').rglob('*') if p.is_file()]+[ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__),Path(__file__).with_name('tc250_runtime.py'),ROOT/'docs/phase-5/transaction-store-contract.md',ROOT/'docs/phase-5/global-lock-contract.md',ROOT/'docs/phase-5/recovery-engine-contract.md',ROOT/'docs/phase-5/retry-scheduler-contract.md',ROOT/'docs/phase-5/native-rm-channel-contract.md',ROOT/'docs/phase-5/tc-host-contract.md',ROOT/'docs/phase-5/tc-certificate-auth-contract.md',ROOT/'docs/phase-5/tc-merged-dispatch-contract.md',ROOT/'docs/phase-5/go-native-registration-contract.md',ROOT/'docs/phase-5/go-rm-shared-channel-contract.md']+[p for p in (ROOT/'server/seata_server').rglob('*') if p.is_file()]+[p for p in (ROOT/'crates/seata_protocol').rglob('*') if p.is_file()];rows=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in sorted(sources)];save(out/'source-inputs.json',rows)
    with zipfile.ZipFile(out/'source-inputs.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for row in rows:archive.writestr(row['path'],(ROOT/row['path']).read_bytes())
    print('TC_STORE_MYSQL_MATRIX '+str(out),flush=True)
    try:
        with socket.socket() as listener:listener.bind(('127.0.0.1',0));port=listener.getsockname()[1]
        command('create',['docker','create','--pull=never','--name',name,'--label','seata.tc-store.owner='+token,'--mount',f'type=bind,source={work/"data"},target=/var/lib/mysql','-p',f'127.0.0.1:{port}:3306','-e','MYSQL_ROOT_PASSWORD='+PASSWORD,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=tc_store',MYSQL]);created=True;command('start',['docker','start',name]);save(out/'mysql-started.json',inspect());command('ready',['docker','exec',name,'mysqladmin','-h127.0.0.1','-uroot','-p'+PASSWORD,'--connect-timeout=2','--wait=60','ping'],timeout=150)
        sql=['docker','exec','-e','MYSQL_PWD='+PASSWORD,name,'mysql','-uroot','-r','-N','-B','tc_store','-e'];runs=[]
        for version,alias,target in [('1.99','stable','.seata-target-nodebug'),('1.85','1.85.0','.seata-target-nodebug-185')]:
            flags=dict(CARGO_TARGET_DIR=str(ROOT.parent/target),SEATA_TC_STORE_MYSQL_PORT=str(port),SEATA_TC_STORE_PASSWORD=PASSWORD,SEATA_TC_RM_JOURNAL=str(work/('rm-'+version+'-mysql_tc_request_service.journal')));command('rustc-'+version,['rustc','+'+alias,'-Vv']);command(version+'-reset',sql+['DROP DATABASE tc_store; CREATE DATABASE tc_store'])
            for test in ['mysql_transaction_store','mysql_commit_unknown','mysql_global_locks','mysql_lock_commit_unknown','mysql_recovery_engine','mysql_retry_scheduler','mysql_native_rm_channels','mysql_tc_request_service','mysql_tc_async_registration','mysql_tc_shared_identity','mysql_tc_merged_requests','mysql_tc_tls_service','mysql_tc_host','mysql_tc_certificate_auth']:
                command(version+'-'+test+'-reset',sql+['DROP DATABASE tc_store; CREATE DATABASE tc_store'])
                result=command(version+'-'+test,['cargo','+'+alias,'test','--offline','--locked','-p','seata-server','--features','tls','--test',test,'--','--ignored','--nocapture','--test-threads=1'],extra=flags|dict(SEATA_TC_RM_JOURNAL=str(work/("rm-"+version+"-"+test+".journal"))),timeout=300);assert b'test result: ok. 1 passed;' in result.stdout;runs.append(dict(version=version,test=test,passed=True));print('TC_STORE_CASE_PASS '+version+' '+test,flush=True)
            shutil.copyfile(work/('rm-'+version+'-mysql_tc_certificate_auth.journal'),out/(version+'-rm.journal'))
            command(version+'-physical',sql+["SELECT g.transaction_id,g.status,r.revision,HEX(g.xid),HEX(payload),HEX(checksum) FROM seata_rs_tc_global_v1 g JOIN seata_rs_tc_revision_v1 r ON r.xid=g.xid ORDER BY g.transaction_id; SELECT HEX(xid),transaction_id,revision FROM seata_rs_tc_revision_v1 ORDER BY transaction_id; SELECT HEX(operation_id),HEX(xid),HEX(digest),revision FROM seata_rs_tc_receipt_v1 ORDER BY operation_id; SELECT COUNT(*) FROM seata_rs_tc_branch_v1"])
            command(version+'-locks',sql+["SELECT HEX(row_key),HEX(resource_id),HEX(table_name),HEX(primary_key),HEX(owner_xid) FROM seata_rs_tc_row_lock_v1 ORDER BY row_key"])
            command(version+'-claims',sql+["SELECT HEX(row_key),branch_id,HEX(owner_xid) FROM seata_rs_tc_lock_claim_v1 ORDER BY row_key,branch_id"])
            command(version+'-branches',sql+["SELECT branch_id,HEX(xid),HEX(payload),HEX(checksum) FROM seata_rs_tc_branch_v1 ORDER BY branch_id"])
            command(version+'-schedule',sql+["SELECT HEX(xid),kind,state,attempts,next_attempt_ms,last_revision FROM seata_rs_tc_retry_v1 ORDER BY xid"])
            command(version+'-ids',sql+["SELECT next_id FROM seata_rs_tc_id_v1 WHERE slot=1; SELECT HEX(operation_id),HEX(request_hash),allocated_id FROM seata_rs_tc_id_receipt_v1 ORDER BY allocated_id"])
            command(version+'-host-schema',sql+["SELECT version,HEX(migration_digest) FROM seata_rs_tc_host_schema_v1 WHERE singleton=1; SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND engine='InnoDB'"])
        for row in rows:assert sha(ROOT/row['path'])==row['sha256'],'Executed TC store source changed'
        save(out/'result.json',dict(status='TC_STORE_MYSQL_EXECUTED',runs=runs,toolchains=['1.99','1.85'],standalone_tc_complete=False,whole_plan_complete=False))
    except BaseException as error:save(out/'failure.json',dict(type=type(error).__name__,message=str(error),whole_plan_complete=False));raise
    finally:
        if created:
            state=inspect();assert state['Image']==MYSQL and state['Config']['Labels']['seata.tc-store.owner']==token;command('logs',['docker','logs',name],expected=None);command('stop',['docker','stop','--time','10',name],expected=None);command('remove',['docker','rm',name]);missing=command('absence',['docker','inspect',name],expected=None);save(out/'cleanup.json',dict(name=name,owner=token,removed=missing.returncode!=0 and b'no such object' in missing.stderr.lower()))
        save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']);print('TC_STORE_EVIDENCE '+str(out),flush=True)


if __name__=='__main__':main()
