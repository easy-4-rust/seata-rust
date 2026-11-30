"""Join dual-password handover to real fresh TLS authentication and original XA Pending."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from validate_linux_xa_original_tc import load, need, verify
from validate_linux_xa_environment import environment


def secret(state):
    values = [v.split('=', 1)[1] for v in state['Config']['Env'] if v.startswith('SEATA_HOST_PASSWORD=')]
    need(len(values) == 1 and values[0], 'XA credential process secret input missing')
    return values[0]


def credentials(out):
    result = load(out / 'result.json')
    need(result.get('database_credentials') is True and result.get('credential_refusal_containers') == 4
         and result['xa_access'] and result['least_privilege'] and result['database_tls'] and result['tc_mtls'],
         'XA credential rotation scope differs')
    commands = load(out / 'commands.json')
    database = load(out / 'mysql-started.json')['Name'].removeprefix('/')
    count = 0
    denials = 0
    for version in ['1.99', '1.85']:
        for direction in ['commit', 'rollback']:
            case = out / (version + '-recover-' + direction)
            old = secret(load(case / 'host-1-started.json'))
            new = secret(load(case / 'host-2-started.json'))
            need(old != new, 'XA replacement retained retired credential')
            proof = load(case / 'credential-refusal.json')
            need(proof['old_sha256'] == hashlib.sha256(old.encode()).hexdigest()
                 and proof['new_sha256'] == hashlib.sha256(new.encode()).hexdigest(), 'XA credential fingerprints differ')
            identity = (out / (case.name + '-credential-physical-identity.stdout')).read_text().strip().split('\t')
            need(len(identity) == 2 and identity[1] == 'admission', 'XA credential database identity missing')
            probes = load(case / 'credential-auth-probes.json')
            expected = {(stage, user, which): (stage == 'overlap' or (stage == 'retired' and which == 'new') or (stage == 'restored' and which == 'old'))
                        for stage in ['overlap', 'retired', 'restored'] for user in ['host_tls_one', 'host_tls_two'] for which in ['old', 'new']}
            need(len(probes) == 12 and {(r['stage'], r['user'], r['credential']) for r in probes} == set(expected),
                 'XA fresh authentication coverage differs')
            for row in probes:
                key = row['stage'], row['user'], row['credential']
                accepted = expected[key]
                argv = row['argv']
                password = old if row['credential'] == 'old' else new
                need(argv[:3] == ['docker', 'exec', '-e'] and argv[3:6] == ['MYSQL_PWD=' + password, database, 'mysql']
                     and argv[6:] == ['--ssl-mode=VERIFY_IDENTITY', '--ssl-ca=/seata-tls/ca.pem',
                         '--ssl-cert=/seata-tls/client.pem', '--ssl-key=/seata-tls/client.key.pem',
                         '-h127.0.0.1', '-u' + row['user'], '-r', '-N', '-B', 'admission', '-e',
                         "SELECT CURRENT_USER(),@@server_uuid,DATABASE(); SHOW SESSION STATUS LIKE 'Ssl_version'"],
                     'XA fresh authentication identity/TLS input differs')
                label = case.name + '-credential-' + row['stage'] + '-' + row['user'] + '-' + row['credential']
                need((case / (label + '.stdout')).read_text() == row['stdout'] and (case / (label + '.stderr')).read_text() == row['stderr'],
                     'XA raw authentication observation differs')
                need(row['expected_accepted'] == accepted, 'XA credential acceptance expectation differs')
                if accepted:
                    need(row['exit_code'] == 0 and row['stderr'] == '' and row['stdout'].splitlines() == [
                         row['user'] + '@%\t' + identity[0] + '\tadmission', 'Ssl_version\tTLSv1.3'],
                         'XA new TLS authentication was not accepted')
                else:
                    need(row['exit_code'] != 0 and row['stdout'] == '' and re.search(r'ERROR 1045\b', row['stderr']),
                         'XA retired credential was not actually rejected')
                    denials += 1
                count += 1
            for user in ['host_tls_one', 'host_tls_two']:
                for suffix, statement in [
                    ('retain-', "ALTER USER '" + user + "'@'%' IDENTIFIED BY '" + new + "' RETAIN CURRENT PASSWORD"),
                    ('discard-', "ALTER USER '" + user + "'@'%' DISCARD OLD PASSWORD"),
                    ('reset-', "ALTER USER '" + user + "'@'%' IDENTIFIED BY '" + old + "'; ALTER USER '" + user + "'@'%' DISCARD OLD PASSWORD")]:
                    need(any(r['label'] == case.name + '-credential-' + suffix + user and r['argv'][-1] == statement and r['exit_code'] == 0 for r in commands),
                         'XA real credential retain/discard/reset command missing')
                before = (out / (case.name + '-credential-before-grants-' + user + '.stdout')).read_bytes()
                after = (out / (case.name + '-credential-final-grants-' + user + '.stdout')).read_bytes()
                need(before == after and before, 'XA rotation changed runtime grants')
            need(load(case / 'credential-restored.json') == dict(grants_unchanged=True, fixture_accounts_restored=True),
                 'XA fixture credential reset missing')
            refusal(out, case, proof, old)
    return dict(status='verified', globals=8, credential_takeovers=4, fresh_tls_authentications=count,
                real_authentication_denials=denials, old_credential_host_refusals=4, whole_plan_complete=False)


def refusal(out, case, proof, old):
    result = load(out / 'result.json')
    ended = load(case / 'credential-refusal-ended.json')
    started = load(case / 'credential-refusal-started.json')
    expected = dict(schema_version=1, event='error', stage='database_connect', exit_code=1,
                    client_cleanup_failed=False, database_cleanup_failed=False, metrics_cleanup_failed=False)
    need(ended['Id'] == started['Id'] and not ended['State']['Running'] and ended['State']['ExitCode'] == 1
         and ended['Image'] == load(case / 'host-2-started.json')['Image']
         and ended['Config']['Cmd'][0] == '/artifacts/host-' + case.name.split('-')[0]
         and ended['Config']['Labels']['seata.xa-linux.owner'] == result['owner'] and secret(ended) == old,
         'XA retired credential normal host process differs')
    need(ended['Config']['User'] == '65532:65532' and ended['HostConfig']['ReadonlyRootfs']
         and ended['HostConfig']['CapDrop'] == ['ALL'] and 'no-new-privileges' in ended['HostConfig']['SecurityOpt'],
         'XA retired credential host isolation differs')
    config = load(case / 'credential-refusal-host.json')
    need(config['transaction_mode'] == 'xa' and config['database']['user'] == 'host_tls_two'
         and config['database']['tls'] == (load(case / 'host-2-configuration.json')['database']['tls'] | ({'ca_pem': '/seata-tls/ca.pem'} if result.get('database_certificates') else {}))
         and config['xa_permissions'] == {'check_timeout_ms': 2000}, 'XA credential refusal configuration differs')
    need(proof['error'] == expected and load(out / (case.name + '-credential-refusal-logs.stderr')) == expected
         and (out / (case.name + '-credential-refusal-logs.stdout')).read_bytes() == b'',
         'XA retired credential host failure stage differs')
    work = Path(result['work']) / case.name
    need(load(work / 'credential-refusal-config/host.json') == config, 'XA credential refusal actual configuration missing')
    journal = next(m for m in ended['Mounts'] if m['Destination'] == '/journal')
    need(Path(journal['Source']).as_posix().lower() == (work / 'host-journal').as_posix().lower(),
         'XA retired credential host did not receive original journal')
    before = load(case / 'credential-tc-before.json')
    after = load(case / 'credential-tc-after.json')
    events = [json.loads(row) for row in (case / 'observations/tc-tls/native-events.jsonl').read_bytes().splitlines()]
    need(events[:len(before)] == before and events[:len(after)] == after and after[:len(before)] == before
         and {r['connection'] for r in before if r['event'] == 'connected'} == {r['connection'] for r in after if r['event'] == 'connected'}
         and proof['tc_contacted'] is False, 'XA retired credential host contacted TC')
    pending = (case / 'credential-pending-after-refusal.bin').read_bytes()
    need(pending == (case / 'pending-before-kill.bin').read_bytes() and hashlib.sha256(pending).hexdigest() == proof['pending_sha256']
         and (case / 'observations/host-journal/branches.log').read_bytes().startswith(pending), 'XA credential refusal changed original Pending')
    checkpoint = load(case / 'checkpoint.json')
    control = (out / (case.name + '-credential-control.stdout')).read_text().strip().split('\t')
    need(control == [checkpoint['xid'].encode().hex().upper(), checkpoint['branch_id'], '0', '0']
         and proof['control_phase'] == proof['control_completed'] == 0 and proof['business_rows'] == 0
         and (out / (case.name + '-credential-business.stdout')).read_bytes() == b'', 'XA credential refusal advanced original branch')
    xid, qualifier = checkpoint['xid'].encode(), ('-' + checkpoint['branch_id']).encode()
    expected_prepared = f'9752\t{len(xid)}\t{len(qualifier)}\t0x{(xid+qualifier).hex()}'
    need(proof['prepared_preserved'] and (out / (case.name + '-credential-prepared.stdout')).read_text().strip().lower() == expected_prepared.lower(),
         'XA credential refusal lost original Prepared')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet', type=Path)
    args = parser.parse_args()
    verify(args.packet)
    environment(args.packet)
    print(credentials(args.packet))
