"""Rotate only owned fixture RM credentials before original Pending takeover."""
import hashlib
import json
import re
import subprocess


class XaCredentials:
    def __init__(self, host):
        self.host = host
        self.old = host.password
        self.new = 'xa-rotated-' + host.owner.replace('_', '-')
        assert self.old != self.new and all(re.fullmatch(r'[A-Za-z0-9_-]+', value) for value in [self.old, self.new])
        self.probes = []
        self.before = (host.case / 'host-journal/branches.log').read_bytes()

    def probe(self, stage, user, credential, accepted):
        h = self.host
        password = self.old if credential == 'old' else self.new
        label = h.case.name + '-credential-' + stage + '-' + user + '-' + credential
        sql = "SELECT CURRENT_USER(),@@server_uuid,DATABASE(); SHOW SESSION STATUS LIKE 'Ssl_version'"
        argv = ['docker', 'exec', '-e', 'MYSQL_PWD=' + password, h.db, 'mysql',
                '--ssl-mode=VERIFY_IDENTITY', '--ssl-ca=/seata-tls/ca.pem',
                '--ssl-cert=/seata-tls/client.pem', '--ssl-key=/seata-tls/client.key.pem',
                '-h127.0.0.1', '-u' + user, '-r', '-N', '-B', 'admission', '-e', sql]
        result = subprocess.run(argv, env=h.env, capture_output=True, timeout=15)
        (h.out / (label + '.stdout')).write_bytes(result.stdout)
        (h.out / (label + '.stderr')).write_bytes(result.stderr)
        row = dict(stage=stage, user=user, credential=credential, expected_accepted=accepted,
                   argv=argv, exit_code=result.returncode, stdout=result.stdout.decode(), stderr=result.stderr.decode())
        self.probes.append(row)
        h.save(h.out / 'credential-auth-probes.json', self.probes)
        if accepted:
            assert result.returncode == 0 and result.stderr == b''
            lines = result.stdout.decode().splitlines()
            assert len(lines) == 2 and lines[0].split('\t')[0] == user + '@%'
            assert lines[0].split('\t')[2] == 'admission' and lines[1] == 'Ssl_version\tTLSv1.3'
        else:
            assert result.returncode != 0 and result.stdout == b'' and re.search(rb'ERROR 1045\b', result.stderr)

    def rotate(self):
        h = self.host
        h.sql(h.case.name + '-credential-physical-identity', 'SELECT @@server_uuid,DATABASE()')
        for user in ['host_tls_one', 'host_tls_two']:
            h.sql(h.case.name + '-credential-before-grants-' + user, "SHOW GRANTS FOR '" + user + "'@'%'")
            h.sql(h.case.name + '-credential-retain-' + user,
                  "ALTER USER '" + user + "'@'%' IDENTIFIED BY '" + self.new + "' RETAIN CURRENT PASSWORD")
            self.probe('overlap', user, 'old', True)
            self.probe('overlap', user, 'new', True)
        for user in ['host_tls_one', 'host_tls_two']:
            h.sql(h.case.name + '-credential-discard-' + user, "ALTER USER '" + user + "'@'%' DISCARD OLD PASSWORD")
            self.probe('retired', user, 'old', False)
            self.probe('retired', user, 'new', True)
        self.refused_host()
        h.database_password = self.new

    def refused_host(self):
        h = self.host
        folder = h.case / 'credential-refusal-config'
        folder.mkdir()
        document = json.loads((h.config / 'host.json').read_bytes())
        document['database']['user'] = 'host_tls_two'
        h.save(folder / 'host.json', document)
        h.save(folder / 'client.json', json.loads((h.config / 'client.json').read_bytes()))
        h.save(h.out / 'credential-refusal-host.json', document)
        events = h.tc_mtls.events()
        h.save(h.out / 'credential-tc-before.json', events)
        name = 'xa-credential-refusal-' + h.case.name.replace('.', '-') + '-' + h.owner.lower()
        h.create(name, h.image, ['--network', 'container:' + h.namespace, '--read-only', '--cap-drop', 'ALL',
                 '--security-opt', 'no-new-privileges', '--user', '65532:65532',
                 '--mount', f'type=bind,source={h.case.parent/"artifacts"},target=/artifacts,readonly',
                 '--mount', f'type=bind,source={folder},target=/runtime,readonly',
                 *h.database_tls.mount(), *h.tc_mtls.owner.mount(),
                 '--mount', f'type=bind,source={h.case/"host-journal"},target=/journal',
                 '-e', 'SEATA_HOST_PASSWORD=' + self.old, '-e', 'SEATA_HOST_TOKEN=xa-normal-host-probe-token-1234567890'],
                 ['/artifacts/host-' + h.version, '--client-config', '/runtime/client.json', '--host-config', '/runtime/host.json'])
        h.save(h.out / 'credential-refusal-started.json', h.inspect(name))
        h.wait(lambda: not h.inspect(name)['State']['Running'], h.db, 20)
        ended = h.inspect(name)
        h.save(h.out / 'credential-refusal-ended.json', ended)
        logs = h.command(h.case.name + '-credential-refusal-logs', ['docker', 'logs', name])
        expected = dict(schema_version=1, event='error', stage='database_connect', exit_code=1,
                        client_cleanup_failed=False, database_cleanup_failed=False, metrics_cleanup_failed=False)
        assert ended['State']['ExitCode'] == 1 and logs.stdout == b'' and json.loads(logs.stderr) == expected
        after = h.tc_mtls.events()
        h.save(h.out / 'credential-tc-after.json', after)
        assert {r['connection'] for r in events if r['event'] == 'connected'} == {r['connection'] for r in after if r['event'] == 'connected'}
        pending = (h.case / 'host-journal/branches.log').read_bytes()
        assert pending == self.before
        (h.out / 'credential-pending-after-refusal.bin').write_bytes(pending)
        checkpoint = json.loads((h.case / 'proof/platform-prepared.json').read_bytes())
        xid, branch = checkpoint['xid'], int(checkpoint['branch_id'])
        raw = h.sql(h.case.name + '-credential-control',
                    f"SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_branch_v1 WHERE xid=X'{xid.encode().hex()}' AND branch_id={branch}")
        assert raw.strip().decode().split('\t') == [xid.encode().hex().upper(), str(branch), '0', '0']
        assert h.sql(h.case.name + '-credential-business', 'SELECT id,v FROM xa_managed ORDER BY id') == b''
        prepared = h.sql(h.case.name + '-credential-prepared', 'XA RECOVER CONVERT XID')
        qualifier = ('-' + str(branch)).encode()
        expected_prepared = f'9752\t{len(xid.encode())}\t{len(qualifier)}\t0x{(xid.encode()+qualifier).hex()}'
        assert prepared.decode().strip().lower() == expected_prepared.lower()
        h.save(h.out / 'credential-refusal.json', dict(error=expected, tc_contacted=False,
               pending_sha256=hashlib.sha256(pending).hexdigest(), prepared_preserved=True,
               business_rows=0, control_phase=0, control_completed=0,
               old_sha256=hashlib.sha256(self.old.encode()).hexdigest(), new_sha256=hashlib.sha256(self.new.encode()).hexdigest()))

    def restore(self):
        h = self.host
        for user in ['host_tls_one', 'host_tls_two']:
            before = h.sql(h.case.name + '-credential-final-grants-' + user, "SHOW GRANTS FOR '" + user + "'@'%'")
            original = (h.out.parent / (h.case.name + '-credential-before-grants-' + user + '.stdout')).read_bytes()
            assert before == original
            h.sql(h.case.name + '-credential-reset-' + user,
                  "ALTER USER '" + user + "'@'%' IDENTIFIED BY '" + self.old + "'; ALTER USER '" + user + "'@'%' DISCARD OLD PASSWORD")
            self.probe('restored', user, 'old', True)
            self.probe('restored', user, 'new', False)
        h.save(h.out / 'credential-restored.json', dict(grants_unchanged=True, fixture_accounts_restored=True))
