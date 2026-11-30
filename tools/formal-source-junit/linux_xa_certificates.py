"""Owned MySQL server certificate/root handover while retaining original XA Pending."""
import hashlib
import json
import re
import subprocess
from pathlib import Path


class XaCertificates:
    def __init__(self, host):
        self.host = host
        self.probes = []
        self.before = (host.case / 'host-journal/branches.log').read_bytes()

    def probe(self, stage, ca, accepted, client="client"):
        h = self.host
        label = stage + '-' + ca.removesuffix('.pem')
        query = "SELECT CURRENT_USER(),@@server_uuid,DATABASE(); SHOW SESSION STATUS LIKE 'Ssl_version'"
        argv = ['docker', 'exec', '-e', 'MYSQL_PWD=' + h.database_password, h.db, 'mysql',
                '--ssl-mode=VERIFY_IDENTITY', '--ssl-ca=/seata-tls/' + ca,
                '--ssl-cert=/seata-tls/' + client + '.pem', '--ssl-key=/seata-tls/' + client + '.key.pem',
                '-h127.0.0.1', '-uhost_tls_two', '-r', '-N', '-B', 'admission', '-e', query]
        result = subprocess.run(argv, env=h.env, capture_output=True, timeout=15)
        (h.out / ('certificate-' + label + '.stdout')).write_bytes(result.stdout)
        (h.out / ('certificate-' + label + '.stderr')).write_bytes(result.stderr)
        self.probes.append(dict(stage=stage, ca=ca, client=client, expected_accepted=accepted, argv=argv, exit_code=result.returncode,
                               stdout=result.stdout.decode(), stderr=result.stderr.decode()))
        h.save(h.out / 'certificate-auth-probes.json', self.probes)
        if accepted:
            assert result.returncode == 0 and result.stderr == b''
            rows = result.stdout.decode().splitlines()
            assert len(rows) == 2 and rows[0].split('\t')[0] == 'host_tls_two@%' and rows[1] == 'Ssl_version\tTLSv1.3'
        else:
            assert result.returncode != 0 and result.stdout == b'' and re.search(rb'ERROR 1045\b' if client == 'other-client' else rb'ERROR 2026\b', result.stderr)

    def rotate(self):
        h = self.host
        h.sql(h.case.name + '-certificate-physical-identity', 'SELECT @@server_uuid,DATABASE()')
        bad = "SET GLOBAL ssl_cert='/seata-tls/other-server.pem'; SET GLOBAL ssl_key='/seata-tls/server.key.pem'; ALTER INSTANCE RELOAD TLS"
        argv = ['docker', 'exec', '-e', 'MYSQL_PWD=' + h.password, h.db, 'mysql', '-h127.0.0.1', '-uroot', '-r', '-N', '-B', 'admission', '-e', bad]
        failed = subprocess.run(argv, env=h.env, capture_output=True, timeout=15)
        h.save(h.out / 'certificate-failed-reload.json', dict(argv=argv, exit_code=failed.returncode,
               stdout=failed.stdout.decode(), stderr=failed.stderr.decode()))
        (h.out / 'certificate-failed-reload.stdout').write_bytes(failed.stdout)
        (h.out / 'certificate-failed-reload.stderr').write_bytes(failed.stderr)
        assert failed.returncode != 0 and b'ERROR ' in failed.stderr
        self.probe('failed-reload', 'ca.pem', True)
        self.probe('failed-reload', 'other-ca.pem', False)
        artifact = json.loads((h.out.parent / 'certificate-jdbc-artifact.json').read_bytes())
        for user in ['host_tls_one', 'host_tls_two', 'xa_tls_writer']:
            h.sql(h.case.name + '-certificate-pin-issuer-' + user, "ALTER USER '" + user + "'@'%' REQUIRE ISSUER '" + artifact['client_issuer'] + "'")
        h.sql(h.case.name + '-certificate-client-policy', "SELECT User,ssl_type,CAST(x509_issuer AS CHAR) FROM mysql.user WHERE User IN ('host_tls_one','host_tls_two','xa_tls_writer') ORDER BY User")
        h.sql(h.case.name + '-certificate-reload-b', "SET GLOBAL ssl_ca='/seata-tls/ca-bundle.pem'; SET GLOBAL ssl_cert='/seata-tls/other-server.pem'; SET GLOBAL ssl_key='/seata-tls/other-server.key.pem'; ALTER INSTANCE RELOAD TLS")
        self.probe('switched', 'ca.pem', False)
        self.probe('switched', 'other-ca.pem', True)
        self.probe('switched', 'ca-bundle.pem', True)
        self.probe('switched-client-b', 'other-ca.pem', False, 'other-client')
        self.jdbc('old', False)
        self.jdbc('overlap', True)
        self.refused_host()
        h.database_ca = '/seata-tls/other-ca.pem'

    def jdbc(self, trust, accepted):
        h = self.host
        artifact = json.loads((h.out.parent / 'certificate-jdbc-artifact.json').read_bytes())
        config = (h.out.parent / 'application.yml').read_text()
        matches = re.findall(r'^\s*url:\s*(jdbc:mysql:[^\r\n]+)', config, re.M)
        assert len(matches) == 1
        url = matches[0] if trust == 'overlap' else matches[0].replace('/trust.p12', '/trust-old.p12')
        name = 'xa-certificate-jdbc-' + h.case.name.replace('.', '-') + '-' + trust + '-' + h.owner.lower()
        h.create(name, 'sha256:541b08fc7f494edf14e436ff6bfb55767e4a115c87bfc547b8c5de957b58737f', [
                 '--network', 'container:' + h.namespace, '--read-only', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--user', '65532:65532', '--tmpfs', '/tmp:rw,noexec,nosuid,size=16m',
                 '--mount', f'type=bind,source={Path(artifact["path"]).parent},target=/probe,readonly',
                 '--mount', f'type=bind,source={artifact["driver"]},target=/mysql-driver.jar,readonly',
                 '--mount', f'type=bind,source={h.database_tls.material},target=/runtime/mysql-tls,readonly', '--entrypoint', 'java'],
                 ['-cp', '/probe:/mysql-driver.jar', 'XaCertificateJdbcProbe', url, 'root', h.password])
        assert h.command(h.case.name + '-certificate-jdbc-wait-' + trust, ['docker', 'wait', name], timeout=25).stdout.strip() == (b'0' if accepted else b'2')
        state = h.inspect(name)
        h.save(h.out / ('certificate-jdbc-' + trust + '-ended.json'), state)
        logs = h.command(h.case.name + '-certificate-jdbc-logs-' + trust, ['docker', 'logs', name])
        proof = json.loads(logs.stdout)
        assert logs.stderr == b''
        if accepted:
            assert proof['status'] == 'accepted' and proof['tls'] == 'TLSv1.3' and proof['server_sha256'] == artifact['server_b_sha256']
            assert proof['database'] == 'admission' and proof['account'].startswith('root@') and '8.0.27' in proof['driver']
        else:
            assert proof['status'] == 'refused' and proof['tls_error'] and proof['sqlstate'].startswith('08')
        h.save(h.out / ('certificate-jdbc-' + trust + '.json'), proof)

    def refused_host(self):
        h = self.host
        folder = h.case / 'certificate-refusal-config'
        folder.mkdir()
        document = json.loads((h.config / 'host.json').read_bytes())
        document['database']['user'] = 'host_tls_two'
        h.save(folder / 'host.json', document)
        h.save(folder / 'client.json', json.loads((h.config / 'client.json').read_bytes()))
        h.save(h.out / 'certificate-refusal-host.json', document)
        before = h.tc_mtls.events()
        h.save(h.out / 'certificate-tc-before.json', before)
        name = 'xa-certificate-refusal-' + h.case.name.replace('.', '-') + '-' + h.owner.lower()
        h.create(name, h.image, ['--network', 'container:' + h.namespace, '--read-only', '--cap-drop', 'ALL',
                 '--security-opt', 'no-new-privileges', '--user', '65532:65532',
                 '--mount', f'type=bind,source={h.case.parent/"artifacts"},target=/artifacts,readonly',
                 '--mount', f'type=bind,source={folder},target=/runtime,readonly', *h.database_tls.mount(), *h.tc_mtls.owner.mount(),
                 '--mount', f'type=bind,source={h.case/"host-journal"},target=/journal',
                 '-e', 'SEATA_HOST_PASSWORD=' + h.database_password, '-e', 'SEATA_HOST_TOKEN=xa-normal-host-probe-token-1234567890'],
                 ['/artifacts/host-' + h.version, '--client-config', '/runtime/client.json', '--host-config', '/runtime/host.json'])
        h.wait(lambda: not h.inspect(name)['State']['Running'], h.db, 20)
        state = h.inspect(name)
        h.save(h.out / 'certificate-refusal-ended.json', state)
        logs = h.command(h.case.name + '-certificate-refusal-logs', ['docker', 'logs', name])
        expected = dict(schema_version=1, event='error', stage='database_connect', exit_code=1,
                        client_cleanup_failed=False, database_cleanup_failed=False, metrics_cleanup_failed=False)
        assert state['State']['ExitCode'] == 1 and logs.stdout == b'' and json.loads(logs.stderr) == expected
        after = h.tc_mtls.events()
        h.save(h.out / 'certificate-tc-after.json', after)
        assert {r['connection'] for r in before if r['event'] == 'connected'} == {r['connection'] for r in after if r['event'] == 'connected'}
        pending = (h.case / 'host-journal/branches.log').read_bytes()
        assert pending == self.before
        (h.out / 'certificate-pending-after-refusal.bin').write_bytes(pending)
        checkpoint = json.loads((h.case / 'proof/platform-prepared.json').read_bytes())
        xid, branch = checkpoint['xid'], int(checkpoint['branch_id'])
        control = h.sql(h.case.name + '-certificate-control', f"SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_branch_v1 WHERE xid=X'{xid.encode().hex()}' AND branch_id={branch}")
        assert control.strip().decode().split('\t') == [xid.encode().hex().upper(), str(branch), '0', '0']
        assert h.sql(h.case.name + '-certificate-business', 'SELECT id,v FROM xa_managed ORDER BY id') == b''
        qualifier = ('-' + str(branch)).encode()
        prepared = h.sql(h.case.name + '-certificate-prepared', 'XA RECOVER CONVERT XID')
        assert prepared.decode().strip().lower() == f'9752\t{len(xid.encode())}\t{len(qualifier)}\t0x{(xid.encode()+qualifier).hex()}'.lower()
        h.save(h.out / 'certificate-refusal.json', dict(error=expected, tc_contacted=False,
               pending_sha256=hashlib.sha256(pending).hexdigest(), prepared_preserved=True, business_rows=0, control_phase=0, control_completed=0))

    def restore(self):
        h = self.host
        h.sql(h.case.name + '-certificate-restore-a', "SET GLOBAL ssl_ca='/seata-tls/ca.pem'; SET GLOBAL ssl_cert='/seata-tls/server.pem'; SET GLOBAL ssl_key='/seata-tls/server.key.pem'; ALTER INSTANCE RELOAD TLS")
        for user in ['host_tls_one', 'host_tls_two', 'xa_tls_writer']:
            h.sql(h.case.name + '-certificate-unpin-issuer-' + user, "ALTER USER '" + user + "'@'%' REQUIRE X509")
        self.probe('restored', 'ca.pem', True)
        self.probe('restored', 'other-ca.pem', False)
        policy = h.sql(h.case.name + '-certificate-tls-policy', 'SELECT @@require_secure_transport,@@tls_version,@@ssl_ca')
        assert policy.strip() == b'1\tTLSv1.3\t/seata-tls/ca.pem'
        h.save(h.out / 'certificate-restored.json', dict(server_a_restored=True, original_account_requirements_restored=True, client_issuer_enforced=True, tls_required=True))
