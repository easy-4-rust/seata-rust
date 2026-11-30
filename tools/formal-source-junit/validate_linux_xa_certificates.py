"""Join server-root rollover, failed reload rollback, JDBC peer DER and original Pending."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import ssl
from validate_linux_xa_original_tc import load, need, sha, verify
from validate_linux_xa_environment import environment
from validate_linux_xa_credentials import secret


def certificates(out):
    result = load(out / 'result.json')
    need(result.get('database_certificates') is True and result.get('certificate_refusal_containers') == 4
         and result.get('certificate_probe_containers') == 8 and result['database_credentials'] and result['xa_access'],
         'XA certificate rollover scope differs')
    artifact = load(out / 'certificate-jdbc-artifact.json')
    source, binary, driver = (Path(artifact[n]) for n in ['source', 'path', 'driver'])
    need(sha(source) == artifact['source_sha256'] and sha(binary) == artifact['sha256']
         and binary.read_bytes()[:4] == b'\xca\xfe\xba\xbe' and int.from_bytes(binary.read_bytes()[6:8], 'big') == artifact['java_class_major'] == 52,
         'XA JDBC certificate observer source/class differs')
    dependency = load(out / 'java-dependencies.json')[1]
    need(str(driver) == dependency['path'] and sha(driver) == artifact['driver_sha256'] == dependency['sha256'],
         'XA certificate observer changed original JDBC driver')
    public = out / 'mysql-certificates'
    expected = {'root_a_sha256': 'ca.der', 'root_b_sha256': 'other-ca.der',
                'server_a_sha256': 'server.der', 'server_b_sha256': 'other-server.der'}
    need(all(sha(public / name) == artifact[field] for field, name in expected.items())
         and artifact['root_a_sha256'] != artifact['root_b_sha256'] and artifact['server_a_sha256'] != artifact['server_b_sha256'],
         'XA certificate rollover identities differ')
    for name, roots in [('trust.p12', {artifact['root_a_sha256'], artifact['root_b_sha256']}), ('trust-old.p12', {artifact['root_a_sha256']})]:
        raw = (out / ('certificate-trust-list-' + name + '.stdout')).read_bytes()
        blocks = re.findall(rb'-----BEGIN CERTIFICATE-----\s*(.*?)\s*-----END CERTIFICATE-----', raw, re.S)
        need({hashlib.sha256(base64.b64decode(re.sub(rb'\s+', b'', b))).hexdigest() for b in blocks} == roots and len(blocks) == len(roots),
             'XA JDBC old/overlap trust roots differ')
    commands = load(out / 'commands.json')
    need(any(r['label'] == 'certificate-jdbc-compile' and '-encoding' in r['argv'] and 'UTF-8' in r['argv']
             and '--release' in r['argv'] and r['argv'][-1] == str(source) and r['exit_code'] == 0 for r in commands),
         'XA JDBC certificate observer compile missing')
    matrix = {('failed-reload', 'ca.pem'): True, ('failed-reload', 'other-ca.pem'): False,
              ('switched', 'ca.pem'): False, ('switched', 'other-ca.pem'): True, ('switched', 'ca-bundle.pem'): True, ('switched-client-b', 'other-ca.pem'): False,
              ('restored', 'ca.pem'): True, ('restored', 'other-ca.pem'): False}
    database = load(out / 'mysql-started.json')['Name'].removeprefix('/')
    for version in ['1.99', '1.85']:
        for direction in ['commit', 'rollback']:
            case = out / (version + '-recover-' + direction)
            password = secret(load(case / 'host-2-started.json'))
            identity = (out / (case.name + '-certificate-physical-identity.stdout')).read_text().strip().split('\t')
            need(len(identity) == 2 and identity[1] == 'admission', 'XA certificate physical identity missing')
            rows = load(case / 'certificate-auth-probes.json')
            need(len(rows) == 8 and {(r['stage'], r['ca']) for r in rows} == set(matrix), 'XA fresh certificate matrix differs')
            for row in rows:
                accepted = matrix[row['stage'], row['ca']]
                client = 'other-client' if row['stage'] == 'switched-client-b' else 'client'
                need(row['client'] == client and row['expected_accepted'] == accepted and row['argv'] == ['docker', 'exec', '-e', 'MYSQL_PWD=' + password, database, 'mysql',
                     '--ssl-mode=VERIFY_IDENTITY', '--ssl-ca=/seata-tls/' + row['ca'], '--ssl-cert=/seata-tls/' + client + '.pem', '--ssl-key=/seata-tls/' + client + '.key.pem',
                     '-h127.0.0.1', '-uhost_tls_two', '-r', '-N', '-B', 'admission', '-e',
                     "SELECT CURRENT_USER(),@@server_uuid,DATABASE(); SHOW SESSION STATUS LIKE 'Ssl_version'"], 'XA certificate fresh connection input differs')
                label = 'certificate-' + row['stage'] + '-' + row['ca'].removesuffix('.pem')
                need((case / (label + '.stdout')).read_text() == row['stdout'] and (case / (label + '.stderr')).read_text() == row['stderr'],
                     'XA certificate raw connection observation differs')
                if accepted:
                    need(row['exit_code'] == 0 and row['stderr'] == '' and row['stdout'].splitlines() == [
                         'host_tls_two@%\t' + identity[0] + '\tadmission', 'Ssl_version\tTLSv1.3'], 'XA certificate new TLS session missing')
                else:
                    need(row['exit_code'] != 0 and row['stdout'] == '' and re.search(r'ERROR 1045\b' if client == 'other-client' else r'ERROR 2026\b', row['stderr']),
                         'XA unapproved client issuer was not refused' if client == 'other-client' else 'XA untrusted server certificate was not refused')
            failed = load(case / 'certificate-failed-reload.json')
            statement = "SET GLOBAL ssl_cert='/seata-tls/other-server.pem'; SET GLOBAL ssl_key='/seata-tls/server.key.pem'; ALTER INSTANCE RELOAD TLS"
            need(failed['argv'] == ['docker', 'exec', '-e', 'MYSQL_PWD=' + secret(load(case / 'host-1-started.json')), database, 'mysql',
                 '-h127.0.0.1', '-uroot', '-r', '-N', '-B', 'admission', '-e', statement]
                 and failed['exit_code'] != 0 and 'ERROR ' in failed['stderr']
                 and (case / 'certificate-failed-reload.stdout').read_text() == failed['stdout']
                 and (case / 'certificate-failed-reload.stderr').read_text() == failed['stderr'], 'XA failed TLS reload rollback evidence missing')
            for suffix, cert, key in [('reload-b', 'other-server.pem', 'other-server.key.pem'), ('restore-a', 'server.pem', 'server.key.pem')]:
                statement = "SET GLOBAL ssl_ca='/seata-tls/" + ("ca-bundle.pem" if suffix == "reload-b" else "ca.pem") + "'; SET GLOBAL ssl_cert='/seata-tls/" + cert + "'; SET GLOBAL ssl_key='/seata-tls/" + key + "'; ALTER INSTANCE RELOAD TLS"
                need(any(r['label'] == case.name + '-certificate-' + suffix and r['argv'][-1] == statement and r['exit_code'] == 0 for r in commands),
                     'XA real certificate reload/restore missing')
            material = Path(result['work']) / 'runtime/mysql-tls'
            issuing = ssl._ssl._test_decode_cert(str(material / 'client.pem'))['issuer']
            need(len(issuing) == len(issuing[0]) == 1 and issuing[0][0][0] == 'commonName'
                 and artifact['client_issuer'] == '/CN=' + issuing[0][0][1], 'XA original client issuer binding differs')
            policy = (out / (case.name + '-certificate-client-policy.stdout')).read_text().splitlines()
            need(policy == [user + '\tSPECIFIED\t' + artifact['client_issuer'] for user in ['host_tls_one', 'host_tls_two', 'xa_tls_writer']],
                 'XA client issuer policy widened during server rollover')
            for user in ['host_tls_one', 'host_tls_two', 'xa_tls_writer']:
                for suffix, clause in [('pin', "ISSUER '" + artifact['client_issuer'] + "'"), ('unpin', 'X509')]:
                    statement = "ALTER USER '" + user + "'@'%' REQUIRE " + clause
                    need(any(r['label'] == case.name + '-certificate-' + suffix + '-issuer-' + user
                             and r['argv'][-1] == statement and r['exit_code'] == 0 for r in commands), 'XA real client issuer policy transition missing')
            for trust in ['old', 'overlap']:
                jdbc(out, case, artifact, trust, identity)
            refused(out, case, identity)
            need(load(case / 'host-2-configuration.json')['database']['tls']['ca_pem'] == '/seata-tls/other-ca.pem',
                 'XA replacement did not select root B only')
            need(load(case / 'certificate-restored.json') == dict(server_a_restored=True, original_account_requirements_restored=True, client_issuer_enforced=True, tls_required=True)
                 and (out / (case.name + '-certificate-tls-policy.stdout')).read_bytes().strip() == b'1\tTLSv1.3\t/seata-tls/ca.pem',
                 'XA certificate restore weakened client auth/TLS policy')
    return dict(status='verified', globals=8, server_root_takeovers=4, failed_reload_rollbacks=4,
                fresh_native_tls_probes=32, native_tls_refusals=16, new_client_issuer_refusals=4, fresh_original_JDBC_probes=8, JDBC_tls_refusals=4,
                old_trust_host_refusals=4, whole_plan_complete=False)


def jdbc(out, case, artifact, trust, identity):
    proof = load(case / ('certificate-jdbc-' + trust + '.json'))
    state = load(case / ('certificate-jdbc-' + trust + '-ended.json'))
    result = load(out / 'result.json')
    url, = re.findall(r'^\s*url:\s*(jdbc:mysql:[^\r\n]+)', (out / 'application.yml').read_text(), re.M)
    expected_url = url if trust == 'overlap' else url.replace('/trust.p12', '/trust-old.p12')
    need(state['Image'] == 'sha256:541b08fc7f494edf14e436ff6bfb55767e4a115c87bfc547b8c5de957b58737f'
         and state['Config']['Labels']['seata.xa-linux.owner'] == result['owner']
         and not state['State']['Running'] and state['State']['ExitCode'] == (0 if trust == 'overlap' else 2)
         and state['Config']['Entrypoint'] == ['java'] and state['Config']['Cmd'] == ['-cp', '/probe:/mysql-driver.jar', 'XaCertificateJdbcProbe',
             expected_url, 'root', secret(load(case / 'host-1-started.json'))], 'XA fresh JDBC certificate process differs')
    mounts = {m['Destination']: m for m in state['Mounts']}
    need(not mounts['/probe']['RW'] and Path(mounts['/probe']['Source']) == Path(artifact['path']).parent
         and not mounts['/mysql-driver.jar']['RW'] and Path(mounts['/mysql-driver.jar']['Source']) == Path(artifact['driver'])
         and not mounts['/runtime/mysql-tls']['RW'], 'XA fresh JDBC certificate artifacts not readonly')
    need(load(out / (case.name + '-certificate-jdbc-logs-' + trust + '.stdout')) == proof
         and (out / (case.name + '-certificate-jdbc-logs-' + trust + '.stderr')).read_bytes() == b'', 'XA JDBC certificate raw observation differs')
    if trust == 'overlap':
        need(proof['status'] == 'accepted' and proof['server_sha256'] == artifact['server_b_sha256'] and proof['tls'] == 'TLSv1.3'
             and proof['cipher'] in {'TLS_AES_128_GCM_SHA256', 'TLS_AES_256_GCM_SHA384', 'TLS_CHACHA20_POLY1305_SHA256'} and proof['server_uuid'] == identity[0] and proof['database'] == 'admission'
             and proof['account'].startswith('root@') and '8.0.27' in proof['driver'], 'XA original JDBC did not observe server B')
    else:
        need(proof['status'] == 'refused' and proof['tls_error'] and proof['sqlstate'].startswith('08'), 'XA old JDBC trust did not reject server B')


def refused(out, case, identity):
    result = load(out / 'result.json')
    proof = load(case / 'certificate-refusal.json')
    state = load(case / 'certificate-refusal-ended.json')
    expected = dict(schema_version=1, event='error', stage='database_connect', exit_code=1,
                    client_cleanup_failed=False, database_cleanup_failed=False, metrics_cleanup_failed=False)
    need(state['Config']['Labels']['seata.xa-linux.owner'] == result['owner'] and state['Image'] == load(case / 'host-2-started.json')['Image']
         and not state['State']['Running'] and state['State']['ExitCode'] == 1 and secret(state) == secret(load(case / 'host-2-started.json')),
         'XA old server trust host process differs')
    config = load(case / 'certificate-refusal-host.json')
    need(config['transaction_mode'] == 'xa' and config['database']['tls']['mode'] == 'verify_identity'
         and config['database']['tls']['ca_pem'] == '/seata-tls/ca.pem' and config['database']['user'] == 'host_tls_two'
         and load(Path(result['work']) / case.name / 'certificate-refusal-config/host.json') == config, 'XA old server trust host configuration differs')
    need(proof['error'] == expected and load(out / (case.name + '-certificate-refusal-logs.stderr')) == expected
         and (out / (case.name + '-certificate-refusal-logs.stdout')).read_bytes() == b'', 'XA old server trust host failure stage differs')
    before, after = (load(case / ('certificate-tc-' + phase + '.json')) for phase in ['before', 'after'])
    events = [json.loads(line) for line in (case / 'observations/tc-tls/native-events.jsonl').read_bytes().splitlines()]
    old = {r['connection'] for r in before if r['event'] == 'connected'}
    need(len(old) == 3 and events[:len(before)] == before and events[:len(after)] == after and after[:len(before)] == before
         and not any(r['event'] in ['connected', 'handshake_rejected', 'identity_rejected'] for r in after[len(before):])
         and old == {r['connection'] for r in after if r['event'] == 'connected'} and proof['tc_contacted'] is False,
         'XA old server trust host contacted TC')
    pending = (case / 'certificate-pending-after-refusal.bin').read_bytes()
    need(pending == (case / 'pending-before-kill.bin').read_bytes() and hashlib.sha256(pending).hexdigest() == proof['pending_sha256']
         and (case / 'observations/host-journal/branches.log').read_bytes().startswith(pending), 'XA certificate refusal changed original Pending')
    checkpoint = load(case / 'checkpoint.json')
    need((out / (case.name + '-certificate-control.stdout')).read_text().strip().split('\t') == [
         checkpoint['xid'].encode().hex().upper(), checkpoint['branch_id'], '0', '0']
         and proof['control_phase'] == proof['control_completed'] == 0 and proof['business_rows'] == 0
         and (out / (case.name + '-certificate-business.stdout')).read_bytes() == b'', 'XA certificate refusal advanced original branch')
    xid, qualifier = checkpoint['xid'].encode(), ('-' + checkpoint['branch_id']).encode()
    need(proof['prepared_preserved'] and (out / (case.name + '-certificate-prepared.stdout')).read_text().strip().lower() ==
         f'9752\t{len(xid)}\t{len(qualifier)}\t0x{(xid+qualifier).hex()}'.lower(), 'XA certificate refusal lost original Prepared')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet', type=Path)
    args = parser.parse_args()
    verify(args.packet)
    environment(args.packet)
    print(certificates(args.packet))
