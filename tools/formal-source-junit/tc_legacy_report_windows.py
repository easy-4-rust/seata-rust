"""Run a real native TC/MySQL behavioral RED or GREEN for legacy Java branch reports."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
from java250_rust_tc_tm import ROOT, sha, save, port
from tc250_runtime import MYSQL


def main():
    phase=sys.argv[1];version=sys.argv[2];assert phase in ['red','green'] and version in ['1.99','1.85']
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-5/evidence'/('tc-legacy-report-'+phase+'-'+token);out.mkdir()
    work=Path('D:/codex-builds')/('tc-legacy-report-'+phase+'-'+token);work.mkdir();(work/'data').mkdir()
    env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config',TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_TARGET_DIR=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185')),CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    tool='stable' if version=='1.99' else '1.85.0';db='tc-legacy-report-'+token.replace('_','-');password='tc-store-owned-fixture-only';dbport=port();created=False;commands=[]
    def command(label,args,expected=0,extra=None,timeout=180):
        result=subprocess.run(list(map(str,args)),cwd=ROOT,env=env|(extra or {}),capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr);commands.append(dict(label=label,argv=list(map(str,args)),exit_code=result.returncode,environment=extra or {}));save(out/'commands.json',commands)
        if expected is not None and result.returncode!=expected:raise RuntimeError(label+': '+(result.stdout+result.stderr)[-2500:].decode(errors='replace'))
        return result
    inputs=[ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__),ROOT/'server/seata_server/src/service/tc_coordinator.rs',ROOT/'server/seata_server/tests/mysql_tc_legacy_report.rs']
    rows=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in inputs];save(out/'source-inputs.json',rows)
    with zipfile.ZipFile(out/'source-inputs.zip','w',zipfile.ZIP_DEFLATED) as snapshot:
        for p in inputs:snapshot.write(p,p.relative_to(ROOT).as_posix())
    save(out/'profile.json',dict(phase=phase,rust_version=version,platform='windows',native_tc_actual_mysql=True,whole_plan_complete=False))
    print(out,flush=True)
    try:
        command('mysql-create',['docker','create','--pull=never','--name',db,'--label','seata.tc-legacy-report='+token,'--mount',f'type=bind,source={work/"data"},target=/var/lib/mysql','-p',f'127.0.0.1:{dbport}:3306','-e','MYSQL_ROOT_PASSWORD='+password,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=tc_store',MYSQL]);created=True
        command('mysql-start',['docker','start',db]);command('mysql-ready',['docker','exec',db,'mysqladmin','-h127.0.0.1','-uroot','-p'+password,'--wait=60','ping'],timeout=150)
        result=command('behavior',['cargo','+'+tool,'test','--offline','--locked','-p','seata-server','--test','mysql_tc_legacy_report','legacy_java_report_uses_authorized_persisted_branch_identity','--','--exact','--ignored','--nocapture'],expected=None,extra=dict(SEATA_TC_STORE_MYSQL_PORT=str(dbport),SEATA_TC_STORE_PASSWORD=password),timeout=600)
        text=(result.stdout+result.stderr).decode(errors='replace')
        if phase=='red':assert result.returncode!=0 and 'legacy default-AT report must follow the authorized stored branch' in text and 'could not compile' not in text
        else:assert result.returncode==0 and 'test result: ok. 1 passed;' in text and 'LEGACY_REPORT_GUARDS accepted=6 rejected=16 modes=3' in text
        command('physical',['docker','exec','-e','MYSQL_PWD='+password,db,'mysql','-uroot','--batch','--raw','--skip-column-names','-e','SELECT g.status,r.revision,HEX(g.xid) FROM tc_store.seata_rs_tc_global_v1 g JOIN tc_store.seata_rs_tc_revision_v1 r ON r.xid=g.xid ORDER BY g.transaction_id; SELECT branch_id,HEX(payload),HEX(checksum) FROM tc_store.seata_rs_tc_branch_v1 ORDER BY branch_id; SELECT COUNT(*) FROM tc_store.seata_rs_tc_receipt_v1'])
        assert all(sha(ROOT/r['path'])==r['sha256'] for r in rows)
        save(out/'result.json',dict(status='TC_LEGACY_REPORT_BEHAVIOR_'+phase.upper(),actual_behavior_verified=True,whole_plan_complete=False))
    except BaseException as error:save(out/'failure.json',dict(type=type(error).__name__,message=str(error)));raise
    finally:
        if created:
            state=json.loads(command('mysql-inspect',['docker','inspect',db]).stdout)[0];assert state['Image']==MYSQL and state['Config']['Labels']['seata.tc-legacy-report']==token
            command('mysql-stop',['docker','stop','--time','5',db]);command('mysql-remove',['docker','rm',db]);missing=command('mysql-absence',['docker','inspect',db],expected=None);assert missing.returncode!=0 and b'no such object' in missing.stderr.lower();save(out/'cleanup.json',dict(owner=token,removed=True))
        save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'])


if __name__=='__main__':main()
