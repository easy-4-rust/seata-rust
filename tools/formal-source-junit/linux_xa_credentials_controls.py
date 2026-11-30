"""Reject altered credential handover claims with the positive packet valid before/after."""
import argparse
import json
import os
from pathlib import Path
import shutil
from linux_xa_evidence_controls import load, save, write
from validate_linux_xa_credentials import credentials, secret


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet', type=Path)
    parser.add_argument('scratch', type=Path)
    args = parser.parse_args()
    assert not args.scratch.exists() and args.scratch.resolve().drive.upper() in ['D:', 'E:']
    assert args.scratch.resolve().drive == args.packet.resolve().drive
    credentials(args.packet)
    args.scratch.mkdir(parents=True)
    cases = {
        'scope': 'XA credential rotation scope differs',
        'old_secret_reused': 'XA replacement retained retired credential',
        'retired_auth_accepted': 'XA retired credential was not actually rejected',
        'wrong_auth_error': 'XA retired credential was not actually rejected',
        'missing_overlap': 'XA fresh authentication coverage differs',
        'plaintext_probe': 'XA fresh authentication identity/TLS input differs',
        'wrong_probe_secret': 'XA fresh authentication identity/TLS input differs',
        'discard_missing': 'XA real credential retain/discard/reset command missing',
        'reset_missing': 'XA real credential retain/discard/reset command missing',
        'grants_changed': 'XA rotation changed runtime grants',
        'wrong_failure_stage': 'XA retired credential host failure stage differs',
        'tc_contacted': 'XA retired credential host contacted TC',
        'pending_changed': 'XA credential refusal changed original Pending',
        'branch_advanced': 'XA credential refusal advanced original branch',
        'prepared_missing': 'XA credential refusal lost original Prepared',
    }
    observations = []
    for name, expected in cases.items():
        packet = args.scratch / name
        shutil.copytree(args.packet, packet, copy_function=os.link)
        case = packet / '1.99-recover-commit'
        if name == 'scope':
            path = packet / 'result.json'; value = load(path); value['database_credentials'] = False; save(path, value)
        elif name == 'old_secret_reused':
            old = secret(load(case / 'host-1-started.json'))
            path = case / 'host-2-started.json'; value = load(path)
            value['Config']['Env'] = ['SEATA_HOST_PASSWORD=' + old if v.startswith('SEATA_HOST_PASSWORD=') else v for v in value['Config']['Env']]
            save(path, value)
        elif name in ['retired_auth_accepted', 'wrong_auth_error', 'missing_overlap', 'plaintext_probe', 'wrong_probe_secret']:
            path = case / 'credential-auth-probes.json'; rows = load(path)
            row = next(r for r in rows if r['stage'] == 'retired' and r['credential'] == 'old')
            if name == 'retired_auth_accepted': row['exit_code'] = 0
            elif name == 'wrong_auth_error':
                row['stderr'] = row['stderr'].replace('1045', '1044')
                label = case.name + '-credential-' + row['stage'] + '-' + row['user'] + '-' + row['credential']
                write(case / (label + '.stderr'), row['stderr'].encode())
            elif name == 'missing_overlap': rows.remove(next(r for r in rows if r['stage'] == 'overlap'))
            elif name == 'plaintext_probe': row['argv'] = [a.replace('VERIFY_IDENTITY', 'DISABLED') for a in row['argv']]
            else: row['argv'][3] = 'MYSQL_PWD=unrelated-secret'
            save(path, rows)
        elif name in ['discard_missing', 'reset_missing']:
            path = packet / 'commands.json'; rows = load(path)
            suffix = '-credential-' + ('discard-' if name == 'discard_missing' else 'reset-') + 'host_tls_one'
            save(path, [r for r in rows if r['label'] != case.name + suffix])
        elif name == 'grants_changed':
            path = packet / (case.name + '-credential-final-grants-host_tls_one.stdout')
            write(path, path.read_bytes() + b'GRANT PROCESS ON *.* TO `host_tls_one`@`%`\n')
        elif name in ['wrong_failure_stage', 'tc_contacted']:
            path = case / 'credential-refusal.json'; value = load(path)
            if name == 'wrong_failure_stage': value['error']['stage'] = 'journal_open'
            else: value['tc_contacted'] = True
            save(path, value)
        elif name == 'pending_changed':
            path = case / 'credential-pending-after-refusal.bin'; raw = bytearray(path.read_bytes()); raw[-1] ^= 1; write(path, raw)
        elif name == 'branch_advanced':
            path = packet / (case.name + '-credential-control.stdout'); fields = path.read_bytes().strip().split(b'\t'); fields[-2] = b'1'; write(path, b'\t'.join(fields) + b'\n')
        else:
            write(packet / (case.name + '-credential-prepared.stdout'), b'')
        try:
            credentials(packet)
        except ValueError as error:
            assert str(error) == expected, (name, str(error), expected)
            observations.append(dict(case=name, rejected=True, reason=str(error)))
        else:
            raise AssertionError('Weakened credential evidence accepted: ' + name)
    credentials(args.packet)
    report = dict(status='passed', baseline_before_after=True, controls=observations, whole_plan_complete=False)
    (args.scratch / 'result.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(status='passed', controls=len(observations))))


if __name__ == '__main__':
    main()
