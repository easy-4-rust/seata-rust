"""Owned GNU TCC actors, unmodified Java TC and MySQL; no protocol substitutions."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import uuid
import zipfile
from native_rm_host_recovery import reg, BASE, port
from rm_host_recovery_proxy import RecoveryWireProxy
from tcc_binding_runtime import ROOT, IMAGE
from verify_tcc_host import journal

UBUNTU = 'sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
JRE = 'sha256:541b08fc7f494edf14e436ff6bfb55767e4a115c87bfc547b8c5de957b58737f'
TOKEN = 'normal-tcc-host-token-12345678901234567890'
PASSWORD = 'seata-mysql-fixture-only'
PREP = Path('E:/codex-builds/tcc-linux-preparation-20261130')
DYNAMIC_PREP = Path('E:/codex-builds/tcc-dynamic-preparation-20261130')


def need(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def main(versions, directions, modes, context_report=None, report_lost=False, fault=None, work_root=Path("E:/codex-builds"), secure=False, tc_mtls=False, credential_rotation=False, certificate_rotation=False):
    need(not tc_mtls or secure,'TC mTLS requires database security')
    need(not secure or context_report in ['delayed','immediate'],'Secure TCC requires explicit report policy')
    report_fault = fault or ('report_lost' if report_lost else None)
    need(report_fault in [None,'report_lost','report_cancel','report_reject'], 'Unknown report fault')
    need(not credential_rotation or (secure and tc_mtls and not report_fault),'Credential rotation requires secure TCC and TC mTLS without report fault')
    need(not certificate_rotation or credential_rotation,'Certificate rotation requires explicit credential rotation')
    report_lost = bool(report_fault)
    need(not report_lost or (context_report in ['delayed','immediate'] and directions == ['rollback']), 'Report faults require context-report rollback matrix')
    token = time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:8]
    out = ROOT / 'docs/phase-4/evidence' / ('mysql-rm-host-tcc-certificates' if certificate_rotation else 'mysql-rm-host-tcc-credentials' if credential_rotation else 'mysql-rm-host-tcc-tc-mtls-faults' if tc_mtls and report_fault else 'mysql-rm-host-tcc-tc-mtls' if tc_mtls else 'mysql-rm-host-tcc-security-faults' if secure and report_fault else 'mysql-rm-host-tcc-security' if secure else 'mysql-rm-host-tcc-report-reject' if report_fault == 'report_reject' else 'mysql-rm-host-tcc-report-faults' if fault else 'mysql-rm-host-tcc-report-loss' if report_lost else 'mysql-rm-host-tcc-dynamic' if context_report else 'mysql-rm-host-tcc-linux') / token
    work_root=Path(work_root).resolve()
    need(work_root.drive.upper() in ['D:','E:'],'Runtime work root must stay on development drives')
    work = work_root / (('linux-tcc-dynamic-' if context_report else 'linux-tcc-') + token)
    preparation = DYNAMIC_PREP if context_report else PREP
    for path in [out, work / 'data', work / 'runtime/tmp', work / 'artifacts']:
        path.mkdir(parents=True)
    # 新建独占目录先启用无损压缩，子文件继承；不触碰历史证据。
    for folder in [work,work/'data',work/'artifacts']:
        value=subprocess.run(['compact','/C','/I','/Q',str(folder)],capture_output=True)
        need(value.returncode==0 and folder.stat().st_file_attributes & 0x800,'Owned runtime compression unavailable')
    save(out/'runtime-storage.json',dict(ntfs_compression=True,logical_bytes_unchanged=True,work=str(work)))
    env = os.environ | dict(DOCKER_CONFIG='D:/Temp/seata-docker-config', TEMP=str(work / 'runtime/tmp'), TMP=str(work / 'runtime/tmp'))
    for key in ['JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS', 'SEATA_JAVA_MYSQL_TLS']:
        env.pop(key, None)
    commands, containers, gates = [], [], []
    relay = None
    security = None
    mtls = None

    def command(label, argv, data=None, expected=0, timeout=120, extra_env=None):
        value = subprocess.run(list(map(str, argv)), cwd=ROOT, env=env | (extra_env or {}), input=data, capture_output=True,
                               timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
        public=lambda raw:security.redact_bytes(raw) if security else raw
        (out / (label + '.stdout')).write_bytes(public(value.stdout))
        (out / (label + '.stderr')).write_bytes(public(value.stderr))
        commands.append(dict(label=label, argv=[security.redact(str(arg)) if security else str(arg) for arg in argv], exit_code=value.returncode))
        save(out / 'commands.json', commands)
        reason=label + ': ' + (value.stdout + value.stderr)[-2500:].decode(errors='replace')
        need(expected is None or value.returncode == expected, security.redact(reason) if security else reason)
        return value

    def inspect(name):
        raw=command('inspect-' + str(len(commands)), ['docker', 'inspect', name]).stdout
        return json.loads(security.redact(raw.decode()) if security else raw)[0]

    def create(name, image, options, argv):
        command('create-' + name, ['docker', 'create', '--pull=never', '--name', name, '--label', 'seata.tcc.linux.owner=' + token, *options, image, *argv])
        containers.append((name, image))
        command('start-' + name, ['docker', 'start', name])
        return inspect(name)

    def wait_file(path, name, seconds=45):
        deadline = time.monotonic() + seconds
        while not path.is_file():
            need(time.monotonic() < deadline, 'Owned actor deadline: ' + path.name)
            if not inspect(name)['State']['Running']:
                # 终态观察可能晚于标记落盘；再次读真实文件后才能判定缺失。
                need(path.is_file(), 'Owned actor stopped before marker: ' + path.name)
                break
            time.sleep(.15)

    def stop_result(name, expected=0):
        result = int(command('wait-' + name, ['docker', 'wait', name], timeout=100).stdout)
        command('logs-' + name, ['docker', 'logs', name])
        need(result == expected, 'Actor exit differs: ' + name + '=' + str(result))
        return inspect(name)

    def actor(name, binary, case, extra, test, ignored=True):
        options = ['--network', 'container:' + database, '--read-only', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
                   '--user', '65532:65532', '--mount', 'type=bind,source=' + (work / 'artifacts').as_posix() + ',target=/artifacts,readonly',
                   '--mount', 'type=bind,source=' + case.as_posix() + ',target=/seata-owned-runtime']
        if security:
            if test == 'serve_normal_tcc_host':
                principal='tcc_rm_two' if extra['SEATA_TCC_HOST_ROLE']=='host-recovered' else 'tcc_rm_one'
                extra={key:value for key,value in extra.items() if key not in ['SEATA_TCC_WRITER_USER','SEATA_TCC_WRITER_PASSWORD']}
                extra['SEATA_MYSQL_PASSWORD']=security.active_passwords[principal]
            options += security.client_options(refusal='SEATA_TCC_TLS_REFUSAL' in extra,renewed=certificate_rotation and extra.get('SEATA_TCC_HOST_ROLE')=='host-recovered')
        if extra.get('SEATA_TCC_CREDENTIAL_REFUSAL') or extra.get('SEATA_TCC_CERTIFICATE_REFUSAL'):
            options += ['--mount',f'type=bind,source={case.parent/"host.log"},target=/seata-pending/host.log,readonly']
        if mtls:options += mtls.client_options(extra)
        for key, value in extra.items():
            options += ['-e', key + '=' + str(value)]
        return create(name, UBUNTU, options, ['/artifacts/' + binary, *(['--ignored'] if ignored else []), '--exact', test, '--nocapture'])

    def probe(name, address, path):
        number = int(address.rsplit(':', 1)[1])
        script = f"exec 3<>/dev/tcp/127.0.0.1/{number}; printf 'GET {path} HTTP/1.1\\r\\nHost: localhost\\r\\nAuthorization: Bearer {TOKEN}\\r\\nConnection: close\\r\\n\\r\\n' >&3; cat <&3"
        raw = command('probe-' + str(len(commands)), ['docker', 'exec', name, '/bin/bash', '-c', script]).stdout
        head, separator, body = raw.partition(b'\r\n\r\n')
        need(separator and head.startswith(b'HTTP/1.1 '), 'Invalid actual HTTP response')
        return dict(status=int(head.split(b' ')[1]), body=body.decode())

    def ready(name, address, expected):
        deadline, observations = time.monotonic() + 15, []
        while True:
            observations.append(probe(name, address, '/readyz'))
            if observations[-1]['status'] == expected:
                return observations
            need(time.monotonic() < deadline and inspect(name)['State']['Running'], 'Schema readiness did not become ' + str(expected))
            time.sleep(.2)

    sources = sorted([p for folder in ['crates', 'examples/mysql_rm_host'] for p in (ROOT / folder).rglob('*') if p.is_file() and p.suffix in ['.rs', '.toml', '.sql']]
                     + [ROOT / 'Cargo.toml', ROOT / 'Cargo.lock', Path(__file__).resolve(), ROOT / 'tools/formal-source-junit/verify_tcc_host.py',
                        ROOT / 'tools/formal-source-junit/verify_linux_tcc_host.py',
                        ROOT / 'tools/formal-source-junit/rm_host_recovery_proxy.py', ROOT / 'tools/java-go-at-shared-lock/proxy.py'])
    if report_lost:
        sources += [ROOT / 'tools/formal-source-junit/tcc_report_loss_proxy.py', ROOT / 'tools/formal-rm-java/tcc_dynamic_proxy.py', ROOT / 'tools/formal-rm-java/rm_proxy.py', ROOT / 'tools/formal-source-junit/verify_linux_tcc_report_loss_host.py']
    if fault:
        sources += [ROOT / 'tools/formal-source-junit/tcc_report_faults_matrix.py',ROOT / 'tools/formal-source-junit/tcc_report_loss_host_controls.py']
    if report_fault == 'report_reject':
        sources += [ROOT / 'tools/formal-source-junit/tcc_report_gate_proxy.py',ROOT / 'tools/formal-source-junit/tcc_report_reject_matrix.py']
    if secure:
        sources += [ROOT / path for path in ['tools/formal-source-junit/linux_tcc_security.py','tools/formal-source-junit/tcc_security_grants.py','tools/formal-source-junit/linux_rm_host_mysql_tls.py','deploy/mysql/tcc_writer_grants.sql.in','deploy/mysql/tcc_rm_grants.sql.in','deploy/mysql/at_metadata_grants.sql.in','docs/phase-4/mysql-rm-host-tcc-security-contract.md','tools/formal-source-junit/verify_linux_tcc_security.py','tools/formal-source-junit/tcc_security_controls.py','tools/formal-source-junit/tcc_security_matrix.py','tools/formal-source-junit/tcc_report_reject_matrix.py']]
    if secure and report_fault:
        sources += [ROOT/path for path in ['docs/phase-4/mysql-rm-host-tcc-security-faults-contract.md','tools/formal-source-junit/tcc_security_fault_controls.py','tools/formal-source-junit/tcc_security_fault_matrix.py']]
    if tc_mtls and report_fault:
        sources += [ROOT/'docs/phase-4/mysql-rm-host-tcc-tc-mtls-faults-contract.md']
    if tc_mtls:
        sources += [ROOT/path for path in ['docs/phase-4/mysql-rm-host-tcc-tc-mtls-contract.md','tools/formal-source-junit/linux_tcc_tc_mtls.py','tools/formal-source-junit/linux_tc_mtls.py','tools/formal-source-junit/verify_linux_tcc_tc_mtls.py','tools/formal-source-junit/tcc_tc_mtls_controls.py','tools/formal-source-junit/tcc_tc_mtls_matrix.py','tools/formal-source-junit/test_tcc_tls_readiness.py']]
    if credential_rotation:
        sources += [ROOT/path for path in ['docs/phase-4/mysql-rm-host-tcc-credentials-contract.md','tools/formal-source-junit/linux_tcc_credentials.py','tools/formal-source-junit/test_tcc_credential_redaction.py']]
    if certificate_rotation:
        sources += [ROOT/path for path in ['docs/phase-4/mysql-rm-host-tcc-certificates-contract.md','tools/formal-source-junit/linux_tcc_certificates.py','tools/formal-source-junit/linux_xa_certificate_material.py','tools/formal-source-junit/XaCertificateJdbcProbe.java','tools/formal-source-junit/test_tcc_certificate_material.py']]
    sources=list(dict.fromkeys(sources))
    source_rows = [dict(path=p.relative_to(ROOT).as_posix(), sha256=sha(p)) for p in sources]
    save(out / 'source-inputs.json', source_rows)
    with zipfile.ZipFile(out / 'source-inputs.zip', 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sources:
            archive.writestr(path.relative_to(ROOT).as_posix(), path.read_bytes())
    artifacts = {}
    for version in versions:
        for label, manifest, target in [('actor', preparation / f'host-{version}.jsonl', 'live_tcc_host'),
                                        ('preflight', preparation / f'host-{version}.jsonl', 'tcc_preflight'),
                                        ('mode', preparation / f'host-{version}.jsonl', 'tcc_mode'),
                                        ('binding', preparation / f'binding-{version}.jsonl', 'live_tcc_binding')]:
            rows = [json.loads(line) for line in manifest.read_bytes().splitlines() if line.startswith(b'{')]
            matches = [r for r in rows if r.get('executable') and r['target']['name'] == target]
            need(len(matches) == 1, 'Unique GNU artifact missing')
            original = Path(matches[0]['executable'])
            header = original.read_bytes()[:64]
            need(header[:6] == b'\x7fELF\x02\x01' and int.from_bytes(header[18:20], 'little') == 62, 'Expected x86_64 GNU ELF')
            path = work / 'artifacts' / (label + '-' + version)
            shutil.copyfile(original, path)
            artifacts[label + '-' + version] = dict(path=str(path), sha256=sha(path), compiler_artifact=matches[0])
    if tc_mtls:
        for version in versions:
            manifest=Path('E:/codex-builds/tcc-tc-mtls-fault-preparation-20261201')/('sidecar-'+version+'.jsonl')
            raw=manifest.read_bytes();text=raw.decode('utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8')
            rows=[json.loads(line) for line in text.splitlines() if line.startswith('{')]
            matched=[r for r in rows if r.get('executable') and r['target']['name']=='live_tc_tls_sidecar'];need(len(matched)==1,'Unique TLS sidecar executable missing')
            original=Path(matched[0]['executable']);path=work/'artifacts'/('sidecar-'+version);shutil.copyfile(original,path)
            artifacts['sidecar-'+version]=dict(path=str(path),sha256=sha(path),compiler_artifact=matched[0])
            (out/('sidecar-build-'+version+'.jsonl')).write_text(text,encoding='utf-8')
            units=[r for r in rows if r.get('executable') and r['target']['name']=='native_tcc_report_fault'];need(len(units)==1,'Unique report-fault component executable missing')
            unit=work/'artifacts'/('fault-unit-'+version);shutil.copyfile(units[0]['executable'],unit)
            artifacts['fault-unit-'+version]=dict(path=str(unit),sha256=sha(unit),compiler_artifact=units[0])
    save(out / 'artifacts.json', artifacts)
    try:
        jar = reg.ORACLE / 'server/target/seata-server.jar'
        need(sha(jar) == reg.JAR_SHA, 'Pinned original TC differs')
        need(command('java-pin', ['git', '-C', reg.ORACLE, 'rev-parse', 'HEAD']).stdout.decode().strip() == reg.PIN, 'Original source pin differs')
        driver_row = next(r for r in json.loads((BASE / 'dependencies.json').read_bytes()) if Path(r['path']).name == 'mysql-connector-java-8.0.27.jar')
        driver = Path(driver_row['path'])
        need(sha(driver) == driver_row['sha256'], 'Pinned JDBC differs')
        save(out / 'original-java.json', dict(pin=reg.PIN, jar_sha256=sha(jar), driver_sha256=sha(driver), test_overlay=False))
        if secure:
            import native_rm_host_recovery as prior
            from linux_tcc_security import LinuxTccSecurity
            security = LinuxTccSecurity(ROOT,work,out,command,prior,token,UBUNTU,save)
            security.prepare()
            need(b'test result: ok. 1 passed;' in (out/'generate-mysql-pki.stdout').read_bytes(),'MySQL certificate export test did not execute')
            if certificate_rotation:
                from linux_tcc_certificates import prepare as prepare_certificates
                prepare_certificates(ROOT,work,out,security,driver_row,jar,command,prior,save)
        if tc_mtls:
            from linux_tcc_tc_mtls import TccTcMtls
            mtls=TccTcMtls(ROOT,work,out,command,prior,token,UBUNTU,save,create,inspect,stop_result,actor,wait_file)
            mtls.prepare()
        tc_port = port()
        database = 'tcc-linux-db-' + token.replace('_', '-')
        save(out / 'mysql-started.json', create(database, IMAGE, ['--mount', 'type=bind,source=' + (work / 'data').as_posix() + ',target=/var/lib/mysql',
               *([] if tc_mtls else ['-p', f'127.0.0.1:{tc_port}:8091']), '-e', 'MYSQL_ROOT_PASSWORD=' + PASSWORD, '-e', 'MYSQL_ROOT_HOST=%', '-e', 'MYSQL_DATABASE=admission',*(security.mount() if security else [])], security.server_options() if security else []))
        mysql = ['docker', 'exec', '-e', 'MYSQL_PWD=' + PASSWORD, database, 'mysql', '-h127.0.0.1', '-uroot', '-r', '-N', '-B', 'admission', '-e']
        deadline = time.monotonic() + 120
        while subprocess.run(mysql + ['SELECT VERSION()'], env=env, capture_output=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW).returncode:
            need(inspect(database)['State']['Running'], 'Owned MySQL initialization exited')
            need(time.monotonic() < deadline, 'Owned MySQL startup deadline')
            time.sleep(.3)
        schema = command('original-server-schema', ['git', '-C', reg.ORACLE, 'show', reg.PIN + ':script/server/db/mysql.sql']).stdout
        command('apply-server-schema', ['docker', 'exec', '-i', '-e', 'MYSQL_PWD=' + PASSWORD, database, 'mysql', '-uroot', 'admission'], schema)
        if security:
            security.configure_global(lambda label,text:command(label,mysql+[text]).stdout,database)
        tc_account='tcc_tc' if secure else 'tc_report_writer'
        if report_fault == 'report_reject' and not secure:
            grants=';'.join("GRANT SELECT,INSERT,UPDATE,DELETE ON admission."+table+" TO 'tc_report_writer'@'%'" for table in ['global_table','branch_table','lock_table','distributed_lock','vgroup_table'])
            command('tc-dedicated-account',mysql+["CREATE USER 'tc_report_writer'@'%' IDENTIFIED BY '"+PASSWORD+"';"+grants])
            command('tc-initial-grants',mysql+["SHOW GRANTS FOR 'tc_report_writer'@'%'"])
        template = (ROOT / 'docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml').read_text()
        template = re.sub(r'service-port: \d+', 'service-port: 8091', template)
        template = re.sub(r'path: .*?/logs', 'path: /runtime/logs', template)
        template = re.sub(r'jdbc:mysql://127\.0\.0\.1:\d+/admission', 'jdbc:mysql://127.0.0.1:3306/admission', template)
        if report_fault == 'report_reject' and not secure:
            need(template.count('      user: root') == 1,'Original TC user configuration missing')
            template=template.replace('      user: root','      user: tc_report_writer')
        if security:
            template=template.replace('      user: root','      user: tcc_tc')
            template=template.replace('      password: '+PASSWORD,'      password: '+security.passwords['tcc_tc'])
            template=template.replace('useSSL=false','useSSL=true&sslMode=VERIFY_IDENTITY&trustCertificateKeyStoreType=PKCS12&trustCertificateKeyStoreUrl=file:/runtime/mysql-tls/trust.p12&trustCertificateKeyStorePassword='+PASSWORD)
        (work / 'runtime/application.yml').write_text(template, encoding='utf-8')
        (out / 'application.yml').write_text(security.redact(template) if security else template, encoding='utf-8')
        tc = 'tcc-linux-tc-' + token.replace('_', '-')
        save(out / 'tc-started.json', create(tc, JRE, ['--network', 'container:' + database, '--mount', f'type=bind,source={work / "runtime"},target=/runtime',
               '--mount', f'type=bind,source={jar},target=/seata-server.jar,readonly', '--mount', f'type=bind,source={driver},target=/mysql-driver.jar,readonly', '--entrypoint', 'java'],
               ['-XX:ActiveProcessorCount=2', '-Xmx384m', '-Djava.io.tmpdir=/runtime/tmp', '-Duser.home=/runtime',
                '-Dspring.config.location=file:/runtime/application.yml', '-Dloader.path=/mysql-driver.jar', '-cp', '/seata-server.jar',
                'org.springframework.boot.loader.launch.PropertiesLauncher', '-h', '127.0.0.1']))
        deadline = time.monotonic() + 60
        while b'service listen port: 8091' not in command('tc-startup-' + str(len(commands)), ['docker', 'logs', tc]).stdout:
            need(time.monotonic() < deadline and inspect(tc)['State']['Running'], 'Owned original TC startup failed')
            time.sleep(.3)
        resolver = 'tcc-linux-resolver-' + token.replace('_', '-')
        create(resolver, UBUNTU, [], ['getent', 'ahostsv4', 'host.docker.internal'])
        stop_result(resolver)
        host_ip = command('docker-host-ip', ['docker', 'logs', resolver]).stdout.decode().split()[0]
        for version in versions:
            command(version + '-rustc', ['rustc', '+' + ('stable' if version == '199' else '1.85.0'), '-Vv'])
            command(version + '-component-logging', mysql + ["SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON"])
            component_rows = []
            for binary, test, ignored in [
                ('mode', 'tcc_mode_is_an_explicit_host_resource_kind', False),
                ('preflight', 'action_names_preserve_exact_supported_identity_without_executing_business', False),
                ('preflight', 'tcc_configuration_and_binding_rejections_do_not_connect_or_open_journal', False),
                ('binding', 'static_and_reporting_binding_validate_exact_schema_without_writes', True),
                ('binding', 'cancellation_and_deadline_retire_original_tcc_binding_connections', True)]:
                component = work / ('component-' + version + '-' + str(len(component_rows)))
                component.mkdir()
                name = 'ltcc-component-' + version + '-' + str(len(component_rows)) + '-' + token[-8:]
                extra = dict(SEATA_MYSQL_PORT='3306', SEATA_MYSQL_DATABASE='admission', SEATA_MYSQL_PASSWORD=PASSWORD,
                             SEATA_TCC_BINDING_OWNED='1', SEATA_TCC_OUT='/seata-owned-runtime', SEATA_PREFLIGHT_TEST_ROOT='/seata-owned-runtime')
                started = actor(name, binary + '-' + version, component, extra, test, ignored)
                stopped = stop_result(name)
                logs = command('component-result-' + name, ['docker', 'logs', name])
                need(b'test result: ok. 1 passed;' in logs.stdout, 'GNU component did not execute exact test')
                component_rows.append(dict(name=name, binary=binary, test=test, started=started, stopped=stopped))
                for path in component.glob('*.json'):
                    shutil.copyfile(path, out / (version + '-' + path.name))
            save(out / (version + '-components.json'), component_rows)
            retired = json.loads((out / (version + '-binding-retirement.json')).read_bytes())
            failed_ids = [retired['cancelled_connection'], retired['timed_out_connection']]
            need(all(type(value) is int and value > 0 for value in failed_ids), 'Original failed connection IDs invalid')
            observed = command(version + '-component-retired-sessions', mysql + ['SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID IN (' + ','.join(map(str,failed_ids)) + ')'])
            need(observed.stdout.strip() == b'0', 'Original failed probe sessions remain active')
            command(version + '-component-logging-stop', mysql + ['SET GLOBAL general_log=OFF'])
            command(version + '-component-queries', mysql + ['SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log ORDER BY event_time,thread_id'])
            command(version + '-component-physical', mysql + ['SELECT (SELECT COUNT(*) FROM seata_rs_tcc_fence_v1),(SELECT COUNT(*) FROM seata_rs_tcc_context_v1),(SELECT COUNT(*) FROM tcc_managed)'])
            if tc_mtls:
                fault_components=[]
                for test in ['lost_response_requires_matching_original_request_and_acknowledgement','cancellation_holds_real_success_until_external_release','clear_rejection_gates_request_and_preserves_original_response']:
                    folder=work/('fault-component-'+version+'-'+str(len(fault_components)));folder.mkdir()
                    name='tcc-fault-unit-'+version+'-'+str(len(fault_components))+'-'+token[-8:]
                    started=actor(name,'fault-unit-'+version,folder,{},test,False);stopped=stop_result(name)
                    logs=command('fault-component-result-'+name,['docker','logs',name]);need(b'test result: ok. 1 passed;' in logs.stdout,'GNU report-fault unit component skipped')
                    fault_components.append(dict(test=test,name=name,started=started,stopped=stopped))
                save(out/(version+'-report-fault-components.json'),fault_components)
            for direction in directions:
                for mode in modes:
                    label = '-'.join([version, direction, mode])
                    case, evidence = work / label, out / label
                    case.mkdir(); evidence.mkdir()
                    listener = port()
                    tls_session=mtls.session(case,evidence,version,database,report_fault) if mtls else None
                    if tls_session:tls_session.start()
                    if not tls_session and report_fault == 'report_reject':
                        from tcc_report_gate_proxy import TccReportGateProxy
                        relay = TccReportGateProxy(evidence,listener,tc_port,case/'report-request-held.json',case/'release-report-request')
                    elif not tls_session and report_lost:
                        from tcc_report_loss_proxy import TccReportLossProxy
                        relay = TccReportLossProxy(evidence, listener, tc_port, mode=report_fault, hold_file=case/'report-held.json', release_file=case/'release-report')
                    elif not tls_session:
                        relay = RecoveryWireProxy(evidence, listener, tc_port)
                    if relay:relay.start()
                    extra = dict(SEATA_TCC_HOST_OUT='/seata-owned-runtime', SEATA_TCC_HOST_DIRECTION=direction,
                                 SEATA_TCC_HOST_APPLICATION_ID='ltcc-' + token[-8:] + '-' + version + '-' + direction[0] + mode[0],
                                 SEATA_MYSQL_PORT='3306', SEATA_MYSQL_DATABASE='admission', SEATA_MYSQL_PASSWORD=PASSWORD,
                                 SEATA_RM_ENDPOINT=f'{host_ip}:{listener}', SEATA_TM_ENDPOINT=f'{host_ip}:{listener}', SEATA_TCC_HOST_TOKEN=TOKEN)
                    if tls_session:
                        extra.update(SEATA_RM_ENDPOINT=tls_session.endpoint,SEATA_TM_ENDPOINT=tls_session.endpoint,SEATA_TCC_TC_MTLS='1',SEATA_TCC_TC_TLS_MATERIAL='/seata-tc-tls')
                    if context_report:
                        extra['SEATA_TCC_HOST_CONTEXT_REPORT'] = context_report
                    if security:
                        extra['SEATA_TCC_WRITER_USER']='tcc_tls_writer'
                        extra['SEATA_TCC_WRITER_PASSWORD']=security.passwords['tcc_tls_writer']
                    if report_lost:
                        extra[{'report_cancel':'SEATA_TCC_HOST_REPORT_CANCEL','report_reject':'SEATA_TCC_HOST_REPORT_REJECT','report_lost':'SEATA_TCC_HOST_REPORT_LOST'}[report_fault]] = '1'
                    command(label + '-logging', mysql + ["SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON"])
                    producer = 'ltcc-producer-' + label + '-' + token[-8:]
                    producer_started = actor(producer, 'actor-' + version, case, extra, 'original_tc_two_action_producer')
                    save(evidence / 'producer-started.json', producer_started)
                    if security:
                        wait_file(case/'schema-ready.json',producer)
                        security.configure_case(version,label,evidence)
                        if direction == directions[0] and mode == modes[0]:security.refusals(version,host_ip,actor,stop_result)
                        if tls_session and direction==directions[0] and mode==modes[0]:tls_session.refusals(security)
                        (case/'grants-ready').write_bytes(b'configured')
                    if report_fault == 'report_reject':
                        wait_file(case/'report-request-held.json',producer)
                        command(label+'-tc-revoke-update',mysql+["REVOKE UPDATE ON admission.branch_table FROM '"+tc_account+"'@'%'"])
                        command(label+'-tc-revoked-grants',mysql+["SHOW GRANTS FOR '"+tc_account+"'@'%'"])
                        tc_probe_argv=(security.probe_argv(tc_account) if security else ['docker','exec','-e','MYSQL_PWD='+PASSWORD,database,'mysql','-h127.0.0.1','-u'+tc_account,'-N','-B','admission','-e'])+["UPDATE branch_table SET status=status WHERE 1=0"]
                        denied=command(label+'-tc-write-denied',tc_probe_argv,expected=None)
                        need(denied.returncode!=0 and b'ERROR 1142' in denied.stderr,'Original TC account update not denied')
                        (case/'release-report-request').write_bytes(b'revoked-update')
                        response_path=(case if tls_session else evidence)/'report-response-observed.json'
                        wait_file(response_path,producer)
                        if tls_session:shutil.copyfile(response_path,evidence/'report-response-observed.json')
                        response=json.loads(response_path.read_bytes())
                        need(response['result']==0,'Original TC did not clearly reject report')
                        command(label+'-tc-account-sessions',mysql+["SELECT PROCESSLIST_ID,PROCESSLIST_USER FROM performance_schema.threads WHERE PROCESSLIST_USER='"+tc_account+"' ORDER BY PROCESSLIST_ID"])
                        command(label+'-tc-data-after-reject',mysql+['SELECT HEX(xid),branch_id,branch_type,status,HEX(application_data) FROM branch_table ORDER BY branch_id'])
                        command(label+'-tc-restore-update',mysql+["GRANT UPDATE ON admission.branch_table TO '"+tc_account+"'@'%'"])
                        command(label+'-tc-restored-grants',mysql+["SHOW GRANTS FOR '"+tc_account+"'@'%'"])
                        command(label+'-tc-write-restored',tc_probe_argv)
                    if report_fault == 'report_cancel':
                        wait_file(case/'report-held.json', producer)
                        # 原 TC 成功响应已在代理中持有，此时独立查看已报告参数和未提交业务。
                        for suffix,statement in [
                            ('held-tc',"SELECT HEX(xid),branch_id,branch_type,status,HEX(application_data) FROM branch_table ORDER BY branch_id"),
                            ('held-context',"SELECT HEX(xid),branch_id,revision,HEX(resource_id),HEX(registration_data),HEX(application_data),HEX(server_uuid),schema_version,HEX(checksum) FROM seata_rs_tcc_context_v1 ORDER BY revision"),
                            ('held-business',"SELECT id,v FROM tcc_managed ORDER BY id"),
                            ('held-fence',"SELECT COUNT(*) FROM seata_rs_tcc_fence_v1")]:
                            command(label+'-'+suffix,mysql+[statement])
                        threads=command(label+'-held-business-thread',mysql+["SELECT DISTINCT thread_id FROM mysql.general_log WHERE command_type='Execute' AND argument='INSERT INTO tcc_managed(id,v) VALUES(2,7)'"]).stdout.decode().splitlines()
                        need(len(threads)==1 and int(threads[0])>0,'Original pending Try connection missing')
                        original_thread=int(threads[0])
                        (case/'cancel-try').write_bytes(b'cancel-held-response')
                        wait_file(case/'try-cancelled.json',producer)
                        deadline=time.monotonic()+8
                        while True:
                            gone=command(label+'-cancelled-session-'+str(len(commands)),mysql+['SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID='+str(original_thread)])
                            if gone.stdout.strip()==b'0':break
                            need(time.monotonic()<deadline,'Cancelled original Try connection not retired');time.sleep(.05)
                        save(evidence/'cancellation-retirement.json',dict(connection_id=original_thread,remaining_sessions=0,task_cancelled_before_release=True))
                        (case/'release-report').write_bytes(b'drop-after-observed-cancellation')
                    wait_file(case / 'tried.json', producer)
                    client = json.loads((ROOT / 'crates/seata_client/tests/data/client_config.json').read_bytes())
                    client['roles'] = 'rm'; client['startup_timeout_ms'] = 10000
                    client['identity'] = dict(version='1.1.0', application_id=extra['SEATA_TCC_HOST_APPLICATION_ID'], transaction_service_group='rm-group')
                    client['network']['endpoint'] = f'{host_ip}:{listener}'
                    if tls_session:client.update(transport='mutual_tls');client['network']['endpoint']=tls_session.endpoint
                    save(case / 'client.json', client)
                    save(case / 'host.json', dict(schema_version=1, transaction_mode='tcc', database=dict(host='127.0.0.1', port=3306,
                         user='root', password_env='SEATA_MYSQL_PASSWORD', database='admission', maximum_connections=4, acquire_timeout_ms=2000,
                         operation_timeout_ms=15000 if mode == 'recover' else 5000, no_auto_value_on_zero=False, tls=dict(mode='insecure_loopback')),
                         journal=dict(path='/seata-owned-runtime/host.log', max_branches=16, max_file_bytes=1048576, max_record_bytes=65536, max_leases=16),
                         metrics=dict(address='127.0.0.1:0', token_env='SEATA_TCC_HOST_TOKEN')))
                    if security:
                        host_config=json.loads((case/'host.json').read_bytes());host_config['database'].update(user='tcc_rm_one',tls=security.host_settings())
                        if tls_session:host_config['tc_tls']=mtls.settings()
                        save(case/'host.json',host_config)
                    host = 'ltcc-host-' + label + '-' + token[-8:]
                    first_started = actor(host, 'actor-' + version, case, extra | dict(SEATA_TCC_HOST_ROLE='host'), 'serve_normal_tcc_host')
                    save(evidence / 'host-container-started.json', first_started)
                    wait_file(case / 'host-started.json', host)
                    address = json.loads((case / 'host-started.json').read_bytes())['probe']
                    checks = [dict(stage='initial', observations=ready(host, address, 200))]
                    for table, alter, restore in [('fence', 'ALTER TABLE seata_rs_tcc_fence_v1 ALTER COLUMN schema_version SET DEFAULT 2', 'ALTER TABLE seata_rs_tcc_fence_v1 ALTER COLUMN schema_version SET DEFAULT 1'),
                                                  ('context', 'ALTER TABLE seata_rs_tcc_context_v1 ADD COLUMN host_probe_extra INT NULL', 'ALTER TABLE seata_rs_tcc_context_v1 DROP COLUMN host_probe_extra')]:
                        command(label + '-' + table + '-damage', mysql + [alter])
                        checks.append(dict(stage=table + '-damaged', observations=ready(host, address, 503)))
                        command(label + '-' + table + '-restore', mysql + [restore])
                        checks.append(dict(stage=table + '-restored', observations=ready(host, address, 200)))
                    save(evidence / 'health.json', dict(kernel_pid=first_started['State']['Pid'], checks=checks))
                    gate = None
                    credentials = None
                    certificates = None
                    if mode == 'recover':
                        with (evidence / 'business-gate.stdout').open('wb') as stdout, (evidence / 'business-gate.stderr').open('wb') as stderr:
                            gate = subprocess.Popen(['docker', 'exec', '-i', '-e', 'MYSQL_PWD=' + PASSWORD, database, 'mysql', '-uroot', '-N', '-B', '--unbuffered', 'admission'], env=env,
                                                    stdin=subprocess.PIPE, stdout=stdout, stderr=stderr, creationflags=subprocess.CREATE_NO_WINDOW)
                        gates.append(gate); gate.stdin.write(b"BEGIN; SELECT id FROM tcc_managed WHERE id IN (1,2) FOR UPDATE; SELECT 'BUSINESS_GATE_READY';\n"); gate.stdin.flush()
                        deadline = time.monotonic() + 10
                        while b'BUSINESS_GATE_READY' not in (evidence / 'business-gate.stdout').read_bytes():
                            need(gate.poll() is None and time.monotonic() < deadline, 'Original business gate missing'); time.sleep(.05)
                    (case / 'end').write_text('end\n')
                    if mode == 'recover':
                        deadline = time.monotonic() + 12
                        while True:
                            metrics = probe(host, address, '/metrics')
                            if re.search(r'seata_rm_journal_branches\{phase="' + direction + r'",state="pending"\} [12](?:\n|$)', metrics['body']):
                                save(evidence / 'pending-metrics.json', metrics); break
                            need(time.monotonic() < deadline, 'Original durable Pending not observed'); time.sleep(.1)
                        deadline = time.monotonic() + 8
                        while True:
                            pending_sql = command(label + '-business-wait-' + str(len(commands)), mysql + ["SELECT DISTINCT t.PROCESSLIST_ID FROM performance_schema.data_lock_waits w JOIN performance_schema.threads t ON t.THREAD_ID=w.REQUESTING_THREAD_ID JOIN performance_schema.data_locks l ON l.ENGINE_LOCK_ID=w.REQUESTING_ENGINE_LOCK_ID AND l.ENGINE=w.ENGINE WHERE l.OBJECT_SCHEMA='admission' AND l.OBJECT_NAME='tcc_managed' AND t.PROCESSLIST_ID IS NOT NULL"]).stdout.decode().splitlines()
                            if len(pending_sql) == 1:
                                abandoned = int(pending_sql[0]); need(abandoned > 0, 'Invalid actual waiting MySQL session')
                                save(evidence / 'abandoned-mysql-session.json', dict(connection_id=abandoned, business_wait_observed=True)); break
                            need(time.monotonic() < deadline, 'Original business DML did not enter actual row-lock wait'); time.sleep(.1)
                        command(label + '-kill', ['docker', 'kill', '--signal', 'KILL', host])
                        save(evidence / 'host-killed.json', stop_result(host, 137))
                        pending = (case / 'host.log').read_bytes()
                        need(journal(pending) and (any if report_lost else all)(r['state'] == 1 for r in journal(pending)), 'Killed journal lacks original Pending')
                        (evidence / 'pending-journal.bin').write_bytes(pending)
                        command(label + '-killed-business', mysql + ['SELECT id,v FROM tcc_managed ORDER BY id'])
                        command(label + '-killed-fence', mysql + ['SELECT status FROM seata_rs_tcc_fence_v1 ORDER BY resource_id'])
                        if credential_rotation:
                            from linux_tcc_credentials import TccCredentials
                            credentials=TccCredentials(security,case,evidence,label,version,tls_session,actor,stop_result,command,save)
                            credentials.rotate()
                            if certificate_rotation:
                                from linux_tcc_certificates import TccCertificates
                                certificates=TccCertificates(credentials);certificates.rotate()
                        host = 'ltcc-recovered-' + label + '-' + token[-8:]
                        if security:
                            host_config=json.loads((case/'host.json').read_bytes());host_config['database']['user']='tcc_rm_two';save(case/'host.json',host_config)
                        recovered_started = actor(host, 'actor-' + version, case, extra | dict(SEATA_TCC_HOST_ROLE='host-recovered'), 'serve_normal_tcc_host')
                        save(evidence / 'recovered-container-started.json', recovered_started)
                        wait_file(case / 'host-recovered-started.json', host)
                        need(recovered_started['State']['Pid'] != first_started['State']['Pid'], 'Kernel PID did not change')
                        gate.stdin.write(b'ROLLBACK;\nquit\n'); gate.stdin.flush(); gate.wait(timeout=10)
                        need(gate.returncode == 0, 'Original business gate release failed')
                    wait_file(case / 'completed.json', producer, 95)
                    save(evidence / 'producer-stopped.json', stop_result(producer))
                    if mode == 'recover':
                        gone = command(label + '-abandoned-session-count', mysql + ['SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID=' + str(abandoned)])
                        need(gone.stdout.strip() == b'0', 'Killed host original SQL session remains')
                    for suffix, statement in [('fence', 'SELECT HEX(xid),branch_id,HEX(resource_id),status FROM seata_rs_tcc_fence_v1 ORDER BY resource_id'),
                                              ('business', 'SELECT id,v FROM tcc_managed ORDER BY id'), ('tc', 'SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table)'),
                                              ('context', 'SELECT HEX(xid),branch_id,revision,HEX(resource_id),HEX(registration_data),HEX(application_data),HEX(server_uuid),schema_version,HEX(checksum) FROM seata_rs_tcc_context_v1 ORDER BY branch_id,revision')]:
                        command(label + '-' + suffix, mysql + [statement])
                    (case / ('host-recovered-stop' if mode == 'recover' else 'host-stop')).write_text('stop\n')
                    save(evidence / 'host-container-stopped.json', stop_result(host))
                    if certificates:certificates.restore()
                    if credentials:credentials.restore()
                    if security:security.sessions(label,evidence,mode=='recover')
                    command(label + '-logging-stop', mysql + ['SET GLOBAL general_log=OFF'])
                    command(label + '-queries', mysql + ['SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log ORDER BY event_time,thread_id'])
                    if relay:relay.close(); relay = None
                    if tls_session:tls_session.close()
                    for path in case.glob('*.json'):
                        shutil.copyfile(path, evidence / path.name)
                    shutil.copyfile(case / 'host.log', evidence / 'host.log')
        for row in source_rows:
            need(sha(ROOT / row['path']) == row['sha256'], 'Executed source changed: ' + row['path'])
        save(out / 'result.json', dict(status='LINUX_TCC_HOST_MATRIX_PASSED', versions=versions, directions=directions, modes=modes,
             globals=len(versions)*len(directions)*len(modes), context_report=context_report, report_lost=report_fault == "report_lost", report_fault=report_fault, database_security=secure, tc_mtls=tc_mtls, credential_rotation=credential_rotation, certificate_rotation=certificate_rotation, all_linux_tc_and_actors=True, full_host_gate=False))
    finally:
        if relay:
            relay.close()
        for gate in gates:
            if gate.poll() is None:
                gate.kill()
            gate.wait(timeout=15)
        cleanup = []
        for name, image in reversed(containers):
            state = inspect(name)
            need(state['Image'] == image and state['Config']['Labels'].get('seata.tcc.linux.owner') == token, 'Owned container identity changed')
            command('cleanup-logs-' + name, ['docker', 'logs', name], expected=None)
            command('cleanup-stop-' + name, ['docker', 'stop', '--time', '5', name])
            command('cleanup-remove-' + name, ['docker', 'rm', name])
            missing = command('cleanup-missing-' + name, ['docker', 'inspect', name], expected=None)
            need(missing.returncode != 0, 'Owned container remains')
            cleanup.append(dict(name=name, image=image, removed=True))
        save(out / 'cleanup.json', cleanup)
        save(out / 'catalog.json', [dict(path=p.relative_to(out).as_posix(), sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name != 'catalog.json'])
        print(out, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--rust', choices=['199', '185'])
    parser.add_argument('--direction', choices=['commit', 'rollback'])
    parser.add_argument('--mode', choices=['normal', 'recover'])
    parser.add_argument('--context-report', choices=['immediate','delayed'])
    parser.add_argument('--report-lost', action='store_true')
    parser.add_argument('--fault',choices=['report_lost','report_cancel','report_reject'])
    parser.add_argument('--work-root',type=Path,default=Path('E:/codex-builds'))
    parser.add_argument('--secure-tcc',action='store_true')
    parser.add_argument('--tc-mtls',action='store_true')
    parser.add_argument('--credential-rotation',action='store_true')
    parser.add_argument('--certificate-rotation',action='store_true')
    args = parser.parse_args()
    main([args.rust] if args.rust else ['199', '185'], [args.direction] if args.direction else ['commit', 'rollback'], [args.mode] if args.mode else ['normal', 'recover'], args.context_report, args.report_lost, args.fault, args.work_root, args.secure_tcc, args.tc_mtls, args.credential_rotation, args.certificate_rotation)
