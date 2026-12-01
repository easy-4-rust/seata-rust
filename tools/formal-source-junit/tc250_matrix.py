"""Original Apache 2.5.0 TC with real dual Rust AT/rbatis, TCC and XA clients."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time
import uuid
import zipfile
import tc250_runtime as runtime
from rm_host_recovery_proxy import RecoveryWireProxy
from tc250_at_observer import observe_at

ROOT=runtime.ROOT


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def port():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));return listener.getsockname()[1]


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-4/evidence/tc-version-matrix'/('runtime-'+token)
    work=Path('D:/codex-builds')/('tc250-matrix-'+token)
    for path in [out,work/'data',work/'runtime/tmp',work/'artifacts']:path.mkdir(parents=True)
    print('TC250_MATRIX '+str(out),flush=True)
    env={key:value for key,value in os.environ.items() if not key.startswith('SEATA_') and key not in ['JAVA_TOOL_OPTIONS','JDK_JAVA_OPTIONS','_JAVA_OPTIONS','RUSTC','RUSTDOC']}
    env.update(TEMP='D:/Temp',TMP='D:/Temp',PYTHONDONTWRITEBYTECODE='1',DOCKER_CONFIG='D:/Temp/seata-docker-config',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[];containers=[];client=None;relay=None;artifacts={};cases=[]
    def command(label,argv,data=None,expected=0,timeout=300,extra=None):
        label=label+'-'+str(len(commands));argv=list(map(str,argv))
        result=subprocess.run(argv,cwd=ROOT,env=env|(extra or {}),input=data,capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr)
        commands.append(dict(label=label,argv=argv,exit_code=result.returncode));save(out/'commands.json',commands)
        if expected is not None and result.returncode!=expected:raise RuntimeError(label+': '+(result.stdout+result.stderr)[-2500:].decode(errors='replace'))
        return result
    def inspect(name):return json.loads(command('inspect',['docker','inspect',name]).stdout)[0]
    def create(name,image,options,args):
        command('create',['docker','create','--pull=never','--name',name,'--label','seata.tc250.owner='+token,*options,image,*args]);containers.append((name,image))
        command('start',['docker','start',name]);return inspect(name)
    sources=sorted([p for folder in ['crates','third_party'] for p in (ROOT/folder).rglob('*') if p.is_file()]+[ROOT/'Cargo.toml',ROOT/'Cargo.lock'])
    sources += [ROOT/'tools/formal-source-junit'/name for name in ['tc250_matrix.py','tc250_runtime.py','tc250_at_observer.py','rm_host_recovery_proxy.py','java_writer_jdbc_profile_tc.py','verify_tc_250_preparation.py','tc_250_release.py','prepare_tc_250.py']]
    sources += [ROOT/'tools/java-go-at-shared-lock/proxy.py',ROOT/'docs/phase-4/tc-250-runtime-matrix-contract.md']
    source_rows=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in sources];save(out/'source-inputs.json',source_rows)
    with zipfile.ZipFile(out/'source-inputs.zip','w',compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sources:archive.writestr(path.relative_to(ROOT).as_posix(),path.read_bytes())
    try:
        profile,verified=runtime.original_profile();assert sha(runtime.DRIVER)==runtime.DRIVER_SHA
        save(out/'original-runtime.json',dict(profile=profile,preparation_verified=verified,driver_path=str(runtime.DRIVER),driver_sha256=runtime.DRIVER_SHA,overlay=False))
        for version in ['1.99','1.85']:
            target=ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185')
            extra=dict(CARGO_TARGET_DIR=str(target));command('rustc-'+version,['rustc','+'+version+'.0','-Vv'])
            for package,features,tests in [('seata-db-mysql','tcc,xa',['live_tcc_java','live_xa_java']),('seata-client','experimental_changed_commit',['live_client_mysql_java'])]:
                argv=['cargo','+'+version+'.0','test','--offline','--locked','-p',package,'--features',features]
                for test in tests:argv+=['--test',test]
                build=command('build-'+version+'-'+package,[*argv,'--no-run','--message-format=json'],extra=extra)
                rows=[json.loads(line) for line in build.stdout.splitlines() if line.startswith(b'{')]
                for test in tests:
                    row,=[row for row in rows if row.get('executable') and row['target']['name']==test]
                    binary=work/'artifacts'/(version+'-'+test+'.exe');shutil.copyfile(row['executable'],binary)
                    artifacts[version+'-'+test]=dict(path=str(binary),sha256=sha(binary),compiler_artifact=row)
        save(out/'artifacts.json',artifacts)
        db_port,tc_port=port(),port();assert db_port!=tc_port
        database='tc250-db-'+token.replace('_','-');tc='tc250-server-'+token.replace('_','-')
        save(out/'mysql-started.json',create(database,runtime.MYSQL,['--mount',f'type=bind,source={work/"data"},target=/var/lib/mysql','-p',f'127.0.0.1:{db_port}:3306','-p',f'127.0.0.1:{tc_port}:8091','-e','MYSQL_ROOT_PASSWORD='+runtime.PASSWORD,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=admission'],['--auto-increment-increment=7','--auto-increment-offset=3']))
        command('mysql-ready',['docker','exec',database,'mysqladmin','-h127.0.0.1','-uroot','-p'+runtime.PASSWORD,'--connect-timeout=2','--wait=60','ping'],timeout=150)
        sql_argv=['docker','exec','-e','MYSQL_PWD='+runtime.PASSWORD,database,'mysql','--default-character-set=utf8mb4','-h127.0.0.1','-uroot','-r','-N','-B','admission','-e']
        def sql(label,query):return command(label,sql_argv+[query]).stdout
        ddl=b''
        for label,path in [('server','script/server/db/mysql.sql'),('undo','script/client/at/db/mysql.sql')]:
            raw=runtime.schema_bytes(path);(out/('original-'+label+'.sql')).write_bytes(raw);ddl+=raw+b'\n'
        for name in ['001_seata_rs_at_branch_v1.sql','002_seata_rs_at_registration_origin.sql','003_seata_rs_at_commit_decision.sql','004_seata_rs_at_first_phase_witness.sql','005_seata_rs_at_resource_binding.sql','006_seata_rs_at_commit_attempt.sql','007_seata_rs_at_commit_report_started.sql','011_seata_rs_at_tinyint_profile_binding.sql','013_seata_rs_at_undo_checksum.sql','021_seata_rs_at_jdbc_profile_binding.sql']:
            ddl+=(ROOT/'crates/seata_db_mysql/migrations'/name).read_bytes()+b'\n'
        resource=f'jdbc:mysql://127.0.0.1:{db_port}/admission'
        ddl+=("INSERT INTO seata_rs_at_resource_binding(slot,resource_id,tinyint1_is_bit,jdbc_profile) VALUES(1,X'"+resource.encode().hex()+"',1,1);\n").encode()
        command('apply-schema',['docker','exec','-i','-e','MYSQL_PWD='+runtime.PASSWORD,database,'mysql','-uroot','admission'],ddl)
        template=ROOT/'docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml'
        config=re.sub(r'service-port: \d+','service-port: 8091',template.read_text())
        config=re.sub(r'path: .*?/logs','path: /runtime/logs',config)
        config=re.sub(r'jdbc:mysql://127\.0\.0\.1:\d+/admission','jdbc:mysql://127.0.0.1:3306/admission',config)
        (work/'runtime/application.yml').write_text(config,encoding='utf-8');(out/'application.yml').write_text(config,encoding='utf-8')
        save(out/'tc-started.json',create(tc,runtime.JRE,['--network','container:'+database,'--mount',f'type=bind,source={work/"runtime"},target=/runtime','--mount',f'type=bind,source={profile["path"]},target=/original-server,readonly','--mount',f'type=bind,source={runtime.DRIVER},target=/mysql-driver.jar,readonly','--entrypoint','java'],runtime.java_arguments()))
        deadline=time.monotonic()+75
        while b'service listen port: 8091' not in command('tc-startup',['docker','logs',tc]).stdout:
            assert time.monotonic()<deadline and inspect(tc)['State']['Running'],'Original TC 2.5 startup failed'
            time.sleep(.3)
        for version in ['1.99','1.85']:
            for branch_type,test in [('at','live_client_mysql_java'),('tcc','live_tcc_java'),('xa','live_xa_java')]:
                for direction in ['commit','rollback']:
                    label=version+'-'+branch_type+'-'+direction;folder=out/label;folder.mkdir();observations=work/label;observations.mkdir()
                    listener=port();relay=RecoveryWireProxy(folder,listener,tc_port);relay.start()
                    selected='native::original_java_tc_executes_unified_client' if branch_type=='at' else 'original_java_tc_'+('commits' if direction=='commit' else 'rolls_back')+('_original_tcc_branch' if branch_type=='tcc' else '_managed_xa_original_branch')
                    artifact=artifacts[version+'-'+test];argv=[artifact['path'],selected,'--ignored','--exact','--nocapture']
                    extra=dict(SEATA_MYSQL_PORT=str(db_port),SEATA_MYSQL_PASSWORD=runtime.PASSWORD,SEATA_MYSQL_DATABASE='admission',SEATA_RM_ENDPOINT=f'127.0.0.1:{listener}',SEATA_TM_ENDPOINT=f'127.0.0.1:{listener}',SEATA_XA_OUT=str(observations),SEATA_SQL_MATRIX_OUT=str(observations),SEATA_SQL_MATRIX_DIRECTION=direction)
                    command(label+'-enable-log',sql_argv+["SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON"])
                    with (folder/'client.stdout').open('wb') as stdout,(folder/'client.stderr').open('wb') as stderr:
                        client=subprocess.Popen(argv,cwd=ROOT,env=env|extra,stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW)
                        save(folder/'client-command.json',dict(argv=argv,sha256=artifact['sha256'],pid=client.pid,environment=extra))
                        globals_count=observe_at(observations,client,lambda name,query:sql(label+'-'+name,query),direction) if branch_type=='at' else 1
                        exit_code=client.wait(timeout=100);assert exit_code==0,'Original TC client failed: '+label
                    client=None;assert b'test result: ok. 1 passed;' in (folder/'client.stdout').read_bytes()
                    relay.close();assert not relay.errors;relay=None
                    shutil.copytree(observations,folder/'observations')
                    sql(label+'-tc-final','SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table)')
                    sql(label+'-prepared-final','XA RECOVER CONVERT XID')
                    table={'at':'orm_items','tcc':'tcc_managed','xa':'xa_managed'}[branch_type]
                    sql(label+'-business-final','SELECT * FROM '+table+' ORDER BY id')
                    sql(label+'-dml',"SELECT command_type,argument FROM mysql.general_log WHERE command_type IN ('Query','Execute') AND (argument LIKE 'INSERT INTO "+table+"%' OR argument LIKE 'UPDATE "+table+"%' OR argument LIKE 'DELETE FROM "+table+"%' OR argument LIKE 'XA %') ORDER BY event_time,thread_id")
                    if branch_type=='tcc':sql(label+'-fence-final','SELECT HEX(xid),branch_id,status,HEX(resource_id),HEX(application_data) FROM seata_rs_tcc_fence_v1')
                    if branch_type=='xa':sql(label+'-xa-final','SELECT HEX(xid),branch_id,phase,completed,HEX(resource_id) FROM seata_rs_xa_branch_v1')
                    cases.append(dict(version=version,branch_type=branch_type,direction=direction,folder=label,globals=globals_count));save(out/'cases.json',cases)
                    print('TC250_CASE_PASS '+label,flush=True)
        for row in source_rows:assert sha(ROOT/row['path'])==row['sha256'],'Executed source changed'
        save(out/'result.json',dict(status='TC250_NORMAL_MATRIX_EXECUTED',cases=len(cases),globals=sum(row['globals'] for row in cases),versions=['1.99','1.85'],platform='Windows',original_tc='2.5.0',independent_verification_pending=True,recovery_matrix_complete=False,full_matrix_complete=False,whole_plan_complete=False))
    except BaseException as error:
        save(out/'failure.json',dict(type=type(error).__name__,message=str(error),completed_cases=cases,whole_plan_complete=False));raise
    finally:
        if client is not None:
            if client.poll() is None:client.kill()
            client.wait(timeout=20)
        if relay is not None:relay.close()
        cleanup=[]
        for name,image in reversed(containers):
            state=inspect(name);assert state['Image']==image and state['Config']['Labels']['seata.tc250.owner']==token
            command('cleanup-logs-'+name,['docker','logs',name],expected=None)
            command('cleanup-stop-'+name,['docker','stop','--time','10',name]);command('cleanup-remove-'+name,['docker','rm',name])
            removed=command('cleanup-absence-'+name,['docker','inspect',name],expected=None).returncode!=0
            assert removed;cleanup.append(dict(name=name,image=image,removed=removed))
        save(out/'cleanup.json',cleanup)
        save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        print('TC250_EVIDENCE '+str(out),flush=True)


if __name__=='__main__':main()
