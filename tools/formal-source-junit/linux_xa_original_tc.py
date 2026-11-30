"""Actual GNU XA client, unmodified original TC and MySQL in owned Linux containers."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
import native_rm_host_recovery as prior
from rm_host_recovery_proxy import RecoveryWireProxy

ROOT = prior.ROOT
MYSQL = prior.IMAGE
UBUNTU = 'sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
JRE = 'sha256:541b08fc7f494edf14e436ff6bfb55767e4a115c87bfc547b8c5de957b58737f'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-199', type=Path, required=True)
    parser.add_argument('--build-185', type=Path)
    parser.add_argument('--red', action='store_true')
    parser.add_argument('--callback-faults', action='store_true')
    parser.add_argument('--database-faults', action='store_true')
    parser.add_argument('--tc-retry-guard',type=Path)
    parser.add_argument('--database-certificates',action='store_true')
    parser.add_argument('--database-credentials',action='store_true')
    parser.add_argument('--xa-access',action='store_true')
    parser.add_argument('--access-probe-only',action='store_true')
    parser.add_argument('--least-privilege',action='store_true')
    parser.add_argument('--database-tls',action='store_true')
    parser.add_argument('--tc-mtls-build-199',type=Path)
    parser.add_argument('--tc-mtls-build-185',type=Path)
    parser.add_argument('--rm-host-build-199',type=Path)
    parser.add_argument('--rm-host-build-185',type=Path)
    parser.add_argument('--typed-end-trace', action='store_true')
    parser.add_argument('--tm-request-timeout-ms',type=int,choices=[5000,15000,30000],default=15000)
    parser.add_argument('--work-root', type=Path, default=Path('E:/codex-builds'))
    args = parser.parse_args()
    normal_host=bool(args.rm_host_build_199)
    tc_mtls=bool(args.tc_mtls_build_199)
    assert tc_mtls==bool(args.tc_mtls_build_185)
    assert not tc_mtls or (normal_host and args.database_tls)
    assert not args.least_privilege or tc_mtls
    assert not args.database_certificates or args.database_credentials
    assert not args.database_credentials or args.xa_access
    assert not args.access_probe_only or args.least_privilege
    assert not args.xa_access or (args.least_privilege and not args.access_probe_only)
    assert not args.database_tls or normal_host
    assert bool(args.rm_host_build_199)==bool(args.rm_host_build_185)
    assert not normal_host or (args.typed_end_trace and args.tm_request_timeout_ms==15000 and not any([args.red,args.callback_faults,args.database_faults,args.tc_retry_guard]))
    assert args.red or args.build_185, 'Both compiler versions required'
    assert not(args.red and (args.callback_faults or args.database_faults))
    assert not(args.callback_faults and args.database_faults)
    assert not args.database_faults or args.typed_end_trace
    assert not args.tc_retry_guard or args.database_faults
    assert not args.typed_end_trace or args.callback_faults or args.database_faults or normal_host
    assert args.tm_request_timeout_ms==15000 or args.typed_end_trace
    modes=['normal','recover'] if normal_host else (['normal','restart','crash'] if args.database_faults else (['normal','duplicate','reconnect'] if args.callback_faults else ['normal']))
    token = time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    assert args.work_root.resolve() in [Path('D:/codex-builds').resolve(),Path('E:/codex-builds').resolve()]
    work = args.work_root/('linux-xa-'+token)
    out = ROOT/'docs/phase-4/evidence'/('xa-linux-certificates' if args.database_certificates else 'xa-linux-credentials' if args.database_credentials else 'xa-linux-rm-access' if args.xa_access else 'xa-linux-access-probe-red' if args.access_probe_only else 'xa-linux-normal-host-privileges' if args.least_privilege else 'xa-linux-normal-host-tc-mtls' if tc_mtls else 'xa-linux-normal-host-database-tls' if args.database_tls else 'xa-linux-normal-host' if normal_host else ('xa-linux-database-retry-guard' if args.tc_retry_guard else ('xa-linux-database-faults' if args.database_faults else ('xa-linux-typed-end' if args.typed_end_trace else ('xa-linux-callback-faults' if args.callback_faults else 'xa-linux')))))/token
    for folder in [out, work/'runtime/tmp', work/'data', work/'artifacts']:
        folder.mkdir(parents=True)
    env = os.environ | dict(TEMP=str(work/'runtime/tmp'), TMP=str(work/'runtime/tmp'),
        DOCKER_CONFIG='D:/Temp/seata-docker-config', PYTHONDONTWRITEBYTECODE='1')
    commands = []
    containers = []
    relay = None
    host_session=None

    def command(label, argv, data=None, expected=0, timeout=120, extra_env=None):
        value = subprocess.run(list(map(str, argv)), cwd=ROOT, env=env | (extra_env or {}), input=data,
            capture_output=True, timeout=timeout)
        (out/(label+'.stdout')).write_bytes(value.stdout)
        (out/(label+'.stderr')).write_bytes(value.stderr)
        commands.append(dict(label=label, argv=list(map(str, argv)), exit_code=value.returncode))
        save(out/'commands.json', commands)
        if expected is not None:
            assert value.returncode == expected, (label, (value.stdout+value.stderr)[-2500:])
        return value

    def inspect(name):
        return json.loads(command('inspect-'+str(len(commands)), ['docker','inspect',name]).stdout)[0]

    def create(name, image, options, argv):
        command('create-'+name, ['docker','create','--pull=never','--name',name,
            '--label','seata.xa-linux.owner='+token,*options,image,*argv])
        containers.append((name,image))
        command('start-'+name, ['docker','start',name])

    def wait(predicate, name, seconds=90):
        deadline = time.monotonic()+seconds
        while not predicate():
            assert time.monotonic()<deadline, ('owned XA wait timeout',name)
            assert inspect(name)['State']['Running'], ('owned process exited',name)
            time.sleep(.15)

    artifacts = {}
    for version, manifest in [('1.99',args.build_199),('1.85',args.build_185)]:
        if manifest is None:
            continue
        rows = [json.loads(line) for line in manifest.read_bytes().splitlines() if line.startswith(b'{')]
        matches = [r for r in rows if r.get('executable') and r['target']['name']==('live_xa_host_producer' if normal_host else 'live_xa_java')]
        assert len(matches)==1
        binary = Path(matches[0]['executable'])
        assert binary.read_bytes()[:4]==b'\x7fELF'
        target = work/'artifacts'/('client-'+version)
        shutil.copyfile(binary,target)
        artifacts[version] = dict(path=str(target),sha256=sha(target),compiler_artifact=matches[0])
        shutil.copyfile(manifest,out/('build-'+version+'.jsonl'))
        compiler=command('rustc-'+version,['rustc','+'+version+'.0','--version','--verbose']).stdout
        assert ('rustc '+version+'.0').encode() in compiler
    save(out/'artifacts.json',artifacts)
    if normal_host:
        host_artifacts={}
        for version,manifest in [('1.99',args.rm_host_build_199),('1.85',args.rm_host_build_185)]:
            rows=[json.loads(line) for line in manifest.read_bytes().splitlines() if line.startswith(b'{')]
            row,=[row for row in rows if row.get('executable') and row['target']['name']=='seata-mysql-rm-host']
            assert 'xa' in row['features']
            target=work/'artifacts'/('host-'+version);shutil.copyfile(row['executable'],target)
            host_artifacts[version]=dict(path=str(target),sha256=sha(target),compiler_artifact=row)
            shutil.copyfile(manifest,out/('host-build-'+version+'.jsonl'))
        save(out/'host-artifacts.json',host_artifacts)
        bindings={}
        for version,manifest in [('1.99',args.build_199),('1.85',args.build_185)]:
            rows=[json.loads(line) for line in manifest.read_bytes().splitlines() if line.startswith(b'{')]
            row,=[row for row in rows if row.get('executable') and row['target']['name']=='live_xa_binding']
            target=work/'artifacts'/('binding-'+version);shutil.copyfile(row['executable'],target)
            bindings[version]=dict(path=str(target),sha256=sha(target),compiler_artifact=row)
        save(out/'binding-artifacts.json',bindings)
    if tc_mtls:
        sidecars={}
        for version,manifest in [('1.99',args.tc_mtls_build_199),('1.85',args.tc_mtls_build_185)]:
            rows=[json.loads(line) for line in manifest.read_bytes().splitlines() if line.startswith(b'{')]
            row,=[row for row in rows if row.get('executable') and row['target']['name']=='live_tc_tls_sidecar']
            assert 'tls' in row['features'] and Path(row['executable']).read_bytes()[:4]==b'\x7fELF'
            target=work/'artifacts'/('sidecar-'+version);shutil.copyfile(row['executable'],target)
            sidecars[version]=dict(path=str(target),sha256=sha(target),compiler_artifact=row)
            shutil.copyfile(manifest,out/('sidecar-build-'+version+'.jsonl'))
        save(out/'tc-mtls-artifacts.json',sidecars)
    if args.least_privilege:
        permissions={}
        for version,manifest in [('1.99',args.build_199),('1.85',args.build_185)]:
            rows=[json.loads(line) for line in manifest.read_bytes().splitlines() if line.startswith(b'{')]
            row,=[row for row in rows if row.get('executable') and row['target']['name']==('live_xa_access' if args.access_probe_only else 'live_xa_permissions')]
            target=work/'artifacts'/('permissions-'+version);shutil.copyfile(row['executable'],target)
            permissions[version]=dict(path=str(target),sha256=sha(target),compiler_artifact=row)
        save(out/'permission-artifacts.json',permissions)
    if args.xa_access:
        accesses={}
        for version,manifest in [('1.99',args.build_199),('1.85',args.build_185)]:
            rows=[json.loads(line) for line in manifest.read_bytes().splitlines() if line.startswith(b'{')]
            row,=[row for row in rows if row.get('executable') and row['target']['name']=='live_xa_access']
            target=work/'artifacts'/('access-'+version);shutil.copyfile(row['executable'],target)
            accesses[version]=dict(path=str(target),sha256=sha(target),compiler_artifact=row)
        save(out/'access-artifacts.json',accesses)
    jar = prior.reg.ORACLE/'server/target/seata-server.jar'
    assert sha(jar)==prior.reg.JAR_SHA
    assert command('java-pin',['git','-C',prior.reg.ORACLE,'rev-parse','HEAD']).stdout.decode().strip()==prior.reg.PIN
    guard_mounts=[]
    if args.tc_retry_guard:
        from tc_retry_guard_overlay import sha as guard_sha, PATCH, ACTOR
        binding=json.loads(args.tc_retry_guard.read_bytes())
        assert binding['status']=='EXPERIMENTAL_OVERLAY_REGRESSION_VERIFIED' and binding['pin']==prior.reg.PIN
        assert binding['original_jar_sha256']==prior.reg.JAR_SHA and binding['patch_sha256']==guard_sha(PATCH) and binding['actor_sha256']==guard_sha(ACTOR)
        assert binding['test_overlay_only'] is True and binding['unmodified_TC_gate_passed'] is False
        assert Path(binding['jar']).resolve().drive.upper() in ['D:','E:'] and sha(Path(binding['jar']))==binding['jar_sha256']
        target=work/'artifacts/tc-retry-guard.jar';shutil.copyfile(binding['jar'],target)
        binding['mounted_jar']=str(target);save(out/'tc-retry-guard-binding.json',binding)
        guard_mounts=['--mount',f'type=bind,source={target},target=/tc-retry-guard.jar,readonly']
    driver = prior.BASE/'dependencies.json'
    dependencies = json.loads(driver.read_bytes())
    driver_row, = [r for r in dependencies if Path(r['path']).name=='mysql-connector-java-8.0.27.jar']
    driver = Path(driver_row['path']);assert sha(driver)==driver_row['sha256']
    if args.callback_faults or args.database_faults or normal_host:
        original=command('original-terminal-source',['git','-C',prior.reg.ORACLE,'show',prior.reg.PIN+':server/src/main/java/org/apache/seata/server/coordinator/DefaultCore.java']).stdout
        (out/'original-DefaultCore.java').write_bytes(original)
    save(out/'java-dependencies.json',[dict(path=str(jar),sha256=sha(jar)),dict(path=str(driver),sha256=sha(driver))])
    source_paths = command('git-source-inventory',['git','ls-files','--','Cargo.toml','Cargo.lock','crates','third_party']).stdout.decode().splitlines()
    source_paths += ['tools/formal-source-junit/linux_xa_original_tc.py','tools/formal-source-junit/validate_linux_xa_original_tc.py',
        'tools/formal-source-junit/rm_host_recovery_proxy.py','tools/java-go-at-shared-lock/proxy.py','tools/java-go-at-shared-lock/wire.py',
        'docs/phase-4/linux-xa-original-tc-contract.md','tools/formal-source-junit/validate_xa_maintenance_frames.py','tools/formal-source-junit/test_xa_maintenance_wire.py']
    if args.callback_faults:
        source_paths += ['tools/formal-source-junit/linux_xa_fault_relay.py','tools/formal-source-junit/validate_linux_xa_callback_faults.py','tools/formal-rm-java/rm_proxy.py','docs/phase-4/linux-xa-callback-faults-contract.md']
    if args.typed_end_trace:
        source_paths += ['tools/formal-source-junit/validate_linux_xa_end_trace.py','tools/formal-source-junit/validate_linux_xa_typed_matrix.py','tools/formal-source-junit/linux_xa_typed_end_controls.py','tools/formal-source-junit/test_xa_typed_end_causality.py','docs/phase-4/linux-xa-typed-end-contract.md']
    if normal_host:
        source_paths += command('git-host-inventory',['git','ls-files','--','examples/mysql_rm_host']).stdout.decode().splitlines()
        source_paths += ['tools/formal-source-junit/linux_xa_normal_host.py','tools/formal-source-junit/linux_xa_normal_host_controls.py','tools/formal-source-junit/linux_xa_evidence_controls.py','tools/formal-source-junit/validate_linux_xa_normal_host.py','tools/formal-source-junit/validate_linux_xa_environment.py','docs/phase-4/mysql-rm-host-xa-contract.md']
    if args.database_faults:
        source_paths += ['tools/formal-source-junit/linux_xa_database_fault.py','tools/formal-source-junit/linux_xa_database_fault_controls.py','tools/formal-source-junit/test_xa_database_fault_guard.py','tools/formal-source-junit/validate_linux_xa_database_fault.py','tools/formal-source-junit/validate_linux_xa_environment.py','docs/phase-4/linux-xa-database-faults-contract.md']
    if args.tc_retry_guard:
        source_paths += ['tools/formal-source-junit/tc_retry_guard_overlay.py','tools/formal-source-junit/linux_xa_tc_retry_guard_controls.py','tools/formal-source-junit/validate_tc_retry_guard_failure.py','compatibility/seata-java/tc-retry-guard/session_holder_retry.patch','compatibility/seata-java/tc-retry-guard/src/test/java/io/seatarust/compat/tc/TcRetryGuardActor.java']
    if args.database_tls:
        source_paths += ['tools/formal-source-junit/linux_xa_database_tls.py','tools/formal-source-junit/validate_linux_xa_database_tls.py','tools/formal-source-junit/linux_rm_host_mysql_tls.py','docs/phase-4/mysql-rm-host-xa-database-tls-contract.md']
    if tc_mtls:
        source_paths += ['tools/formal-source-junit/linux_xa_tc_mtls.py','tools/formal-source-junit/validate_linux_xa_tc_mtls.py','tools/formal-source-junit/linux_tc_mtls.py','docs/phase-4/mysql-rm-host-xa-tc-mtls-contract.md']
    if args.least_privilege:
        source_paths += ['tools/formal-source-junit/linux_xa_privileges.py','tools/formal-source-junit/validate_linux_xa_privileges.py','deploy/mysql/xa_writer_grants.sql.in','deploy/mysql/xa_rm_grants.sql.in','deploy/mysql/at_metadata_grants.sql.in','deploy/mysql/README_XA.md','docs/phase-4/mysql-rm-host-xa-privileges-contract.md','docs/phase-4/mysql-rm-host-xa-access-contract.md']
    if args.least_privilege:
        command('original-undo-cleanup-codec-source',['git','-C',prior.reg.ORACLE,'show',prior.reg.PIN+':serializer/seata-serializer-seata/src/main/java/org/apache/seata/serializer/seata/protocol/transaction/UndoLogDeleteRequestCodec.java'])
    if args.xa_access:
        source_paths += ['tools/formal-source-junit/linux_xa_access_fault.py','tools/formal-source-junit/validate_linux_xa_access.py']
    if args.database_credentials:
        source_paths += ['tools/formal-source-junit/linux_xa_credentials.py','tools/formal-source-junit/validate_linux_xa_credentials.py','tools/formal-source-junit/linux_xa_credentials_controls.py','docs/phase-4/mysql-rm-host-xa-credentials-contract.md']
    if args.database_certificates:
        source_paths += ['tools/formal-source-junit/linux_xa_certificate_material.py','tools/formal-source-junit/linux_xa_certificates.py','tools/formal-source-junit/validate_linux_xa_certificates.py','tools/formal-source-junit/XaCertificateJdbcProbe.java','docs/phase-4/mysql-rm-host-xa-certificates-contract.md']
    inputs = {name:sha(ROOT/name) for name in sorted(set(source_paths))}
    save(out/'source-inputs.json',inputs)
    with zipfile.ZipFile(out/'source.zip','w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name in inputs:archive.writestr(name,(ROOT/name).read_bytes())
    db = 'xa-linux-db-'+token.lower()
    tc = 'xa-linux-tc-'+token.lower()
    tc_port = prior.port()
    anchor='xa-linux-network-'+token.lower()
    namespace=db
    tls=None
    if args.database_tls:
        from linux_xa_database_tls import XaDatabaseTls
        tls=XaDatabaseTls(ROOT,work,out,command,prior,token,UBUNTU,save,create,inspect,wait)
        tls.prepare()
        if args.database_certificates:
            from linux_xa_certificate_material import prepare
            prepare(ROOT,work,out,tls,command,prior,save)
    mtls=None
    if tc_mtls:
        from linux_xa_tc_mtls import XaTcMtls
        mtls=XaTcMtls(ROOT,work,out,command,prior,token,UBUNTU,sidecars,save,create,inspect,wait,tls)
        mtls.prepare()
    try:
        if args.database_faults:
            create(anchor,UBUNTU,['-p',f'127.0.0.1:{tc_port}:8091','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532','--entrypoint','sleep'],['infinity'])
            namespace=anchor
            save(out/'network-anchor.json',inspect(anchor))
        create(db,MYSQL,['--mount',f'type=bind,source={work/"data"},target=/var/lib/mysql',
            *(['--network','container:'+anchor] if args.database_faults else ([] if tc_mtls else ['-p',f'127.0.0.1:{tc_port}:8091'])),'-e','MYSQL_ROOT_PASSWORD='+prior.PASSWORD,
            '-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=admission',*(tls.mount() if tls else [])],tls.server_options() if tls else [])
        sql_base = ['docker','exec','-e','MYSQL_PWD='+prior.PASSWORD,db,'mysql',
            '--default-character-set=utf8mb4','-h127.0.0.1','-uroot','-r','-N','-B','admission','-e']
        def sql(label, statement):
            return command(label,sql_base+[statement]).stdout
        auxiliary = " UNION ALL ".join(
            f"SELECT '{tag}',HEX(xid),branch_id,phase,completed,HEX(resource_id),schema_version,application_data IS NULL,BINARY server_uuid=BINARY @@server_uuid FROM {table}"
            for tag,table in [('014','seata_rs_xa_branch_v1'),('015','seata_rs_xa_commit_witness_v1'),
                ('016','seata_rs_xa_prepare_evidence_v1'),('017','seata_rs_xa_guard_enrollment_v1'),('018','seata_rs_xa_session_guard_v1')]) + " ORDER BY 1"
        def ready():
            return subprocess.run(sql_base+['SELECT VERSION()'],env=env,capture_output=True,timeout=10).returncode==0
        wait(ready,db,120)
        save(out/'mysql-started.json',inspect(db))
        ddl = command('original-server-schema',['git','-C',prior.reg.ORACLE,'show',prior.reg.PIN+':script/server/db/mysql.sql']).stdout
        command('apply-schema',['docker','exec','-i','-e','MYSQL_PWD='+prior.PASSWORD,db,'mysql','-uroot','admission'],ddl)
        template = ROOT/'docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml'
        config = re.sub(r'service-port: \d+','service-port: 8091',template.read_text())
        if tls:tls.configure(lambda label,query:sql(label,query).decode().strip())
        config = re.sub(r'path: .*?/logs','path: /runtime/logs',config)
        config = re.sub(r'jdbc:mysql://127\.0\.0\.1:\d+/admission','jdbc:mysql://127.0.0.1:3306/admission',config)
        if tls:config=config.replace('useSSL=false','useSSL=true&sslMode=VERIFY_IDENTITY&trustCertificateKeyStoreType=PKCS12&trustCertificateKeyStoreUrl=file:/runtime/mysql-tls/trust.p12&trustCertificateKeyStorePassword='+prior.PASSWORD)
        (work/'runtime/application.yml').write_text(config,encoding='utf-8')
        (out/'application.yml').write_text(config,encoding='utf-8')
        create(tc,JRE,['--network','container:'+namespace,'--mount',f'type=bind,source={work/"runtime"},target=/runtime',
            '--mount',f'type=bind,source={jar},target=/seata-server.jar,readonly',
            '--mount',f'type=bind,source={driver},target=/mysql-driver.jar,readonly',*guard_mounts,'--entrypoint','java'],
            [*(['-Xlog:class+load=info:file=/runtime/retry-class-load.log'] if args.tc_retry_guard else []),'-XX:ActiveProcessorCount=2','-Xmx512m','-Duser.timezone=UTC','-Djava.io.tmpdir=/runtime/tmp',
             '-Duser.home=/runtime','-Dspring.config.location=file:/runtime/application.yml','-Dloader.path='+('/tc-retry-guard.jar,' if args.tc_retry_guard else '')+'/mysql-driver.jar',
             '-cp','/seata-server.jar','org.springframework.boot.loader.launch.PropertiesLauncher','-h','127.0.0.1'])
        wait(lambda:b'service listen port: 8091' in command('tc-startup-'+str(len(commands)),['docker','logs',tc]).stdout,tc)
        save(out/'tc-started.json',inspect(tc))
        privileges=None
        if args.least_privilege:
            from linux_xa_privileges import XaPrivileges
            privileges=XaPrivileges(ROOT,work,out,db,command,sql,save,env,prior.PASSWORD)
        host_ip = command('docker-host-ip',['docker','run','--rm','--pull=never',UBUNTU,'getent','ahostsv4','host.docker.internal']).stdout.decode().split()[0]
        for version in artifacts:
            if tls:tls.refusals(version,db,sql,host_ip)
            if normal_host:
                folder=work/('binding-'+version);folder.mkdir();name='xa-binding-'+version.replace('.','-')+'-'+token.lower()
                sql('binding-'+version+'-log-start',"SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON")
                create(name,UBUNTU,['--network','container:'+namespace,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532',
                    '--mount',f'type=bind,source={work/"artifacts"},target=/artifacts,readonly','--mount',f'type=bind,source={folder},target=/seata-owned-runtime/xa',
                    *(tls.client_options() if tls else []),
                    *(mtls.client_options() if mtls else []),
                    '-e','SEATA_XA_OUT=/seata-owned-runtime/xa','-e','SEATA_XA_CANCEL_USER=xa_cancel_'+token[-8:]+'_'+version.replace('.',''),'-e','SEATA_MYSQL_PORT=3306','-e','SEATA_MYSQL_DATABASE=admission','-e','SEATA_MYSQL_PASSWORD='+prior.PASSWORD],
                    ['/artifacts/binding-'+version,'--ignored','--test-threads=1','--nocapture'])
                save(out/('binding-'+version+'-started.json'),inspect(name))
                wait(lambda:not inspect(name)['State']['Running'],db,90)
                ended=inspect(name);save(out/('binding-'+version+'-ended.json'),ended)
                binding_logs=command('binding-'+version+'-logs',['docker','logs',name])
                assert ended['State']['ExitCode']==0 and b'test result: ok. 2 passed;' in binding_logs.stdout,('binding',version,ended['State']['ExitCode'],binding_logs.stdout[-1500:],binding_logs.stderr[-1500:])
                shutil.copytree(folder,out/('binding-'+version+'-observations'))
                sql('binding-'+version+'-commands',"SELECT thread_id,command_type,argument FROM mysql.general_log WHERE thread_id IN (SELECT thread_id FROM mysql.general_log WHERE argument='SELECT @@server_uuid,DATABASE(),CAST(@@session.xa_detach_on_prepare AS SIGNED)') ORDER BY event_time,thread_id")
            if privileges:
                privileges.configure(version)
                if args.xa_access:
                    from linux_xa_access_fault import setup_history
                    setup_history(version,sql)
                folder=work/('permissions-'+version);folder.mkdir();name='xa-permissions-'+version.replace('.','-')+'-'+token.lower()
                sql('permissions-'+version+'-log-start',"SET GLOBAL general_log=OFF; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON")
                create(name,UBUNTU,['--network','container:'+namespace,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532',
                    '--mount',f'type=bind,source={work/"artifacts"},target=/artifacts,readonly','--mount',f'type=bind,source={folder},target=/seata-owned-runtime/xa',
                    *tls.client_options(),*privileges.client_options(),'-e','SEATA_XA_OUT=/seata-owned-runtime/xa','-e','SEATA_MYSQL_PORT=3306','-e','SEATA_MYSQL_DATABASE=admission','-e','SEATA_MYSQL_PASSWORD='+prior.PASSWORD],
                    ['/artifacts/permissions-'+version,'--ignored','--exact',('revoked_phase_update_is_rejected_without_writing_rows' if args.access_probe_only else 'restricted_roles_preserve_crud_and_reject_hidden_constraints'),'--nocapture'])
                save(out/('permissions-'+version+'-started.json'),inspect(name));wait(lambda:not inspect(name)['State']['Running'],db,90)
                ended=inspect(name);save(out/('permissions-'+version+'-ended.json'),ended);logs=command('permissions-'+version+'-logs',['docker','logs',name])
                if args.access_probe_only:
                    assert ended['State']['ExitCode']==101 and b'missing phase UPDATE passed the access check' in logs.stderr,('access red',version,logs.stdout[-1500:],logs.stderr[-1500:])
                else:
                    assert ended['State']['ExitCode']==0 and b'test result: ok. 1 passed;' in logs.stdout,('permissions',version,logs.stdout[-1500:],logs.stderr[-1500:])
                shutil.copytree(folder,out/('permissions-'+version+'-observations'))
                sql('permissions-'+version+'-commands',"SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log ORDER BY event_time,thread_id")
            if args.xa_access:
                folder=work/('access-'+version);folder.mkdir();name='xa-access-'+version.replace('.','-')+'-'+token.lower()
                sql('access-'+version+'-log-start',"SET GLOBAL general_log=OFF; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON")
                create(name,UBUNTU,['--network','container:'+namespace,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532',
                    '--mount',f'type=bind,source={work/"artifacts"},target=/artifacts,readonly','--mount',f'type=bind,source={folder},target=/seata-owned-runtime/xa',
                    *tls.client_options(),*privileges.client_options(),'-e','SEATA_XA_OUT=/seata-owned-runtime/xa','-e','SEATA_MYSQL_PORT=3306','-e','SEATA_MYSQL_DATABASE=admission','-e','SEATA_MYSQL_PASSWORD='+prior.PASSWORD],
                    ['/artifacts/access-'+version,'--ignored','--test-threads=1','--nocapture'])
                save(out/('access-'+version+'-started.json'),inspect(name));wait(lambda:not inspect(name)['State']['Running'],db,120)
                ended=inspect(name);save(out/('access-'+version+'-ended.json'),ended);logs=command('access-'+version+'-logs',['docker','logs',name])
                assert ended['State']['ExitCode']==0 and b'test result: ok. 2 passed;' in logs.stdout,('access',version,logs.stdout[-2000:],logs.stderr[-2000:])
                shutil.copytree(folder,out/('access-'+version+'-observations'))
                sql('access-'+version+'-commands',"SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log ORDER BY event_time,thread_id")
            if args.access_probe_only:continue
            for mode,direction in itertools.product(modes,(['commit'] if args.red else ['commit','rollback'])):
                label = version+'-'+(mode+'-' if mode!='normal' else '')+direction
                case = work/label;case.mkdir()
                evidence = out/label;evidence.mkdir()
                relay_port = prior.port();tm_port=relay_port
                if mtls:relay=mtls.session(case,evidence,version,db,mode)
                elif mode in ['normal','restart','crash','recover']:relay = RecoveryWireProxy(evidence,relay_port,tc_port)
                else:
                    from linux_xa_fault_relay import XaFaultRelay
                    tm_port=prior.port();assert tm_port!=relay_port
                    relay=XaFaultRelay(evidence,case,relay_port,tm_port,tc_port,mode,env)
                relay.start()
                rm_endpoint=tm_endpoint=relay.endpoint if mtls else f'{host_ip}:{relay_port}'
                if not mtls:tm_endpoint=f'{host_ip}:{tm_port}'
                if tls:sql(label+'-tls-observer-reset','TRUNCATE TABLE admission.host_tls_sessions')
                sql(label+'-general-log-start',"SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON")
                name = 'xa-linux-client-'+label.replace('.','-')+'-'+token.lower()
                test = 'original_java_tc_'+('commits' if direction=='commit' else 'rolls_back')+'_managed_xa_original_branch'
                create(name,UBUNTU,['--network','container:'+namespace,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',
                    '--user','65532:65532','--mount',f'type=bind,source={work/"artifacts"},target=/artifacts,readonly',
                    '--mount',f'type=bind,source={case},target=/seata-owned-runtime/xa',
                    *(tls.client_options() if tls else []),
                    *(mtls.client_options() if mtls else []),
                    *(privileges.client_options() if privileges else []),
                    '-e','SEATA_XA_OUT=/seata-owned-runtime/xa',
                    *([] if mode in ['restart','crash'] else ['-e','SEATA_XA_PREPARED_HANDSHAKE=1']),
                    '-e','SEATA_MYSQL_PORT=3306','-e','SEATA_MYSQL_DATABASE=admission','-e','SEATA_MYSQL_PASSWORD='+prior.PASSWORD,
                    '-e',f'SEATA_RM_ENDPOINT={rm_endpoint}','-e',f'SEATA_TM_ENDPOINT={tm_endpoint}',
                    *(['-e','SEATA_XA_JAVA_FAULT='+mode] if mode!='normal' else []),
                    *(['-e','SEATA_XA_HOST_CASE='+mode] if normal_host else []),
                    *(['-e','SEATA_XA_NATIVE_IDLE=1'] if args.callback_faults or args.database_faults or normal_host else []),
                    *(['-e','SEATA_XA_TM_REQUEST_TIMEOUT_MS='+str(args.tm_request_timeout_ms)] if args.typed_end_trace else [])],
                    ['/artifacts/client-'+version,test,'--ignored','--exact','--nocapture'])
                save(evidence/'client-started.json',inspect(name))
                if not args.red:
                    checkpoint_name='database-checkpoint-ready' if mode in ['restart','crash'] else 'platform-prepared.ready'
                    wait(lambda:(case/'proof'/checkpoint_name).is_file(),name)
                    if mode in ['duplicate','reconnect']:
                        def heartbeats_observed():
                            for role in ['RM','TM']:
                                path=evidence/(role+'-frames.jsonl')
                                try:
                                    events=[json.loads(line) for line in path.read_bytes().splitlines()]
                                except (OSError,ValueError):return False
                                if not all(any(row.get('event')=='frame' and row.get('kind') is None and row.get('request_type')==kind for row in events) for kind in [3,4]):return False
                            return True
                        wait(heartbeats_observed,name,10)
                    checkpoint = json.loads((case/'proof'/('before-database-restart.json' if mode in ['restart','crash'] else 'platform-prepared.json')).read_bytes())
                    if mode in ['restart','crash']:checkpoint.update(branch_type=3,phase='Commit' if direction=='commit' else 'Rollback')
                    save(evidence/'checkpoint.json',checkpoint)
                    sql(label+'-prepared', 'XA RECOVER CONVERT XID')
                    sql(label+'-held-business','SELECT id,v FROM xa_managed ORDER BY id')
                    sql(label+'-held-branch','SELECT xid,branch_id,branch_type,status,resource_id FROM branch_table')
                    sql(label+'-held-locks','SELECT COUNT(*) FROM lock_table')
                    sql(label+'-held-control','SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_branch_v1')
                    sql(label+'-held-auxiliary',auxiliary)
                    if mode in ['restart','crash']:
                        sql(label+'-held-global','SELECT xid,status FROM global_table ORDER BY xid')
                        from linux_xa_database_fault import restart_database
                        restart_database(evidence,case,label,mode,db,tc,name,anchor,token,MYSQL,command,inspect,sql,ready,wait,relay,auxiliary,save)
                    else:
                        if normal_host:
                            from linux_xa_normal_host import NormalXaHost
                            host_session=NormalXaHost(ROOT,evidence,case,version,mode,db,UBUNTU,namespace,host_ip,relay_port,token,command,inspect,create,wait,sql,save,env,prior.PASSWORD,database_tls=tls,tc_mtls=relay if mtls else None,xa_access=args.xa_access,database_credentials=args.database_credentials,database_certificates=args.database_certificates)
                            host_session.prepare(checkpoint)
                        (case/'proof/platform-prepared.resume').write_bytes(b'resume-original-branch\n')
                        if host_session:host_session.recover()
                wait(lambda:not inspect(name)['State']['Running'],db,90)
                ended = inspect(name);save(evidence/'client-ended.json',ended)
                logs = command(label+'-client-logs',['docker','logs',name])
                assert ended['State']['ExitCode']==(101 if args.red else 0),(label,logs.stdout[-1500:],logs.stderr[-1500:])
                if args.red:assert b'out.is_absolute()' in logs.stderr+logs.stdout
                else:assert b'test result: ok. 1 passed;' in logs.stdout
                if host_session:
                    host_session.finish();host_session=None
                if privileges:
                    sql(label+'-host-role-commands',"SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log WHERE thread_id IN (SELECT id FROM host_tls_sessions WHERE account IN ('host_tls_one','host_tls_two')) ORDER BY event_time,thread_id")
                if tls:tls.sessions(sql,label)
                shutil.copytree(case,evidence/'observations')
                sql(label+'-business','SELECT id,v FROM xa_managed ORDER BY id')
                sql(label+'-control','SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_branch_v1')
                sql(label+'-witness','SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_commit_witness_v1')
                sql(label+'-auxiliary',auxiliary)
                sql(label+'-prepared-after','XA RECOVER CONVERT XID')
                sql(label+'-tc-after','SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table)')
                sql(label+'-native-commands',"SELECT command_type,argument FROM mysql.general_log WHERE command_type='Query' AND argument LIKE 'XA %' ORDER BY event_time,thread_id")
                if mode!='normal' or normal_host:
                    branch_log=('Commit' if direction=='commit' else 'Rollback')+' branch transaction successfully, xid = '+checkpoint['xid']+' branchId = '+checkpoint['branch_id']
                    global_log=('Committing global transaction is successfully done, xid = ' if direction=='commit' else 'Rollback global transaction successfully, xid = ')+checkpoint['xid']+'.'
                    def terminal_logged():
                        logs=subprocess.run(['docker','logs',tc],env=env,capture_output=True,timeout=10).stdout
                        return branch_log.encode() in logs and global_log.encode() in logs
                    wait(terminal_logged,tc,10)
                    logs=command(label+'-tc-logs',['docker','logs',tc]).stdout
                    (evidence/'tc-stdout.log').write_bytes(logs)
                relay.close();relay=None
        command('tc-final-logs',['docker','logs',tc])
        for name,digest in inputs.items():assert sha(ROOT/name)==digest,('source drift',name)
        save(out/'result.json',dict(status='expected_access_probe_failure' if args.access_probe_only else 'expected_old_path_rejection' if args.red else 'passed',
            versions=list(artifacts),directions=[] if args.access_probe_only else ['commit'] if args.red else ['commit','rollback'],
            globals=0 if args.red or args.access_probe_only else len(artifacts)*2*len(modes),work=str(work),owner=token,modes=[] if args.access_probe_only else modes,database_certificates=args.database_certificates,certificate_refusal_containers=sum(name.startswith('xa-certificate-refusal-') for name,image in containers),certificate_probe_containers=sum(name.startswith('xa-certificate-jdbc-') for name,image in containers),database_credentials=args.database_credentials,credential_refusal_containers=sum(name.startswith('xa-credential-refusal-') for name,image in containers),normal_host=normal_host,normal_host_containers=sum(name.startswith('xa-normal-host-') for name,image in containers),binding_containers=2 if normal_host else 0,xa_access=args.xa_access,access_containers=2 if args.xa_access else 0,least_privilege=bool(privileges),permission_containers=2 if privileges else 0,tc_mtls=bool(mtls),tc_mtls_containers=sum(name.startswith('xa-tc-mtls-') for name,image in containers),tc_refusal_containers=sum(name.startswith('xa-tc-refusal-') for name,image in containers),database_tls=bool(tls),tls_refusal_containers=10 if tls else 0,database_faults=args.database_faults,tc_retry_guard=bool(args.tc_retry_guard),unmodified_TC_gate_passed=False,typed_end_trace=args.typed_end_trace,tm_request_timeout_ms=args.tm_request_timeout_ms,whole_plan_complete=False))
    finally:
        failure=sys.exc_info()[1]
        if host_session:
            try:host_session.release()
            except Exception as error:save(out/'host-release-failure.json',dict(error_type=type(error).__name__))
        relay_error=None
        if relay:
            try:relay.close()
            except Exception as error:relay_error=repr(error)
        cleanup=[]
        for name,image in reversed(containers):
            state=inspect(name)
            assert state['Config']['Labels']['seata.xa-linux.owner']==token and state['Image']==image
            command('cleanup-logs-'+name,['docker','logs',name])
            command('stop-'+name,['docker','stop','--time=10',name],timeout=30)
            command('remove-'+name,['docker','rm',name])
            cleanup.append(dict(name=name,image=image,verified_owner=token))
        save(out/'cleanup.json',cleanup)
        if args.tc_retry_guard and (work/'runtime/retry-class-load.log').exists():shutil.copyfile(work/'runtime/retry-class-load.log',out/'tc-retry-class-load.log')
        if failure is not None:
            save(out/'run-failure.json',dict(error_type=type(failure).__name__,message=str(failure),whole_plan_complete=False))
            for owned_case in work.iterdir():
                target=out/owned_case.name/'observations'
                if owned_case.is_dir() and (owned_case/'proof').is_dir() and target.parent.is_dir() and not target.exists():shutil.copytree(owned_case,target)
            save(out/'catalog.json',{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'})
        if relay_error:
            save(out/'proxy-cleanup-failure.json',dict(error=relay_error))
            raise RuntimeError('Owned fault proxy did not complete; owned containers cleaned')
    save(out/'catalog.json',{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'})
    print(out,flush=True)


if __name__=='__main__':
    main()
