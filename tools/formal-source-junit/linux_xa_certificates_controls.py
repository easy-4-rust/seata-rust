"""Reject weakened server-root rollover and JDBC observations semantically."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from linux_xa_evidence_controls import load, save, write
from validate_linux_xa_certificates import certificates
from validate_linux_xa_credentials import secret


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet', type=Path)
    parser.add_argument('scratch', type=Path)
    args = parser.parse_args()
    assert not args.scratch.exists() and args.scratch.resolve().drive.upper() in ['D:', 'E:']
    assert args.scratch.resolve().drive == args.packet.resolve().drive
    certificates(args.packet)
    args.scratch.mkdir(parents=True)
    cases = {
        'scope': 'XA certificate rollover scope differs',
        'class_digest': 'XA JDBC certificate observer source/class differs',
        'driver_digest': 'XA certificate observer changed original JDBC driver',
        'same_roots': 'XA certificate rollover identities differ',
        'missing_overlap_root': 'XA JDBC old/overlap trust roots differ',
        'untrusted_accepted': 'XA untrusted server certificate was not refused',
        'weaker_tls': 'XA certificate fresh connection input differs',
        'reload_accepted': 'XA failed TLS reload rollback evidence missing',
        'missing_probe': 'XA fresh certificate matrix differs',
        'missing_reload': 'XA real certificate reload/restore missing',
        'missing_restore': 'XA real certificate reload/restore missing',
        'wrong_jdbc_peer': 'XA original JDBC did not observe server B',
        'wrong_jdbc_failure': 'XA old JDBC trust did not reject server B',
        'writable_driver': 'XA fresh JDBC certificate artifacts not readonly',
        'old_root_replacement': 'XA replacement did not select root B only',
        'wrong_password_refusal': 'XA old server trust host process differs',
        'empty_tc_witness': 'XA old server trust host contacted TC',
        'pending_changed': 'XA certificate refusal changed original Pending',
        'branch_advanced': 'XA certificate refusal advanced original branch',
        'prepared_missing': 'XA certificate refusal lost original Prepared',
        'client_issuer_changed': 'XA original client issuer binding differs',
        'unapproved_client_accepted': 'XA unapproved client issuer was not refused',
        'tls_disabled': 'XA certificate restore weakened client auth/TLS policy',
    }
    observations = []
    for name, expected in cases.items():
        packet = args.scratch / name
        shutil.copytree(args.packet, packet, copy_function=os.link)
        case = packet / '1.99-recover-commit'
        if name == 'scope':
            path = packet / 'result.json'; value = load(path); value['database_certificates'] = False; save(path, value)
        elif name in ['class_digest', 'driver_digest', 'same_roots', 'client_issuer_changed']:
            path = packet / 'certificate-jdbc-artifact.json'; value = load(path)
            field = {'class_digest': 'sha256', 'driver_digest': 'driver_sha256', 'same_roots': 'root_b_sha256', 'client_issuer_changed': 'client_issuer'}[name]
            value[field] = value['root_a_sha256'] if name == 'same_roots' else '/CN=unapproved-client-issuer' if name == 'client_issuer_changed' else '0' * 64
            save(path, value)
        elif name == 'missing_overlap_root':
            target = load(packet / 'certificate-jdbc-artifact.json')['root_b_sha256']
            path = packet / 'certificate-trust-list-trust.p12.stdout'
            raw = path.read_bytes()
            for block in re.findall(rb'-----BEGIN CERTIFICATE-----\s*.*?\s*-----END CERTIFICATE-----', raw, re.S):
                encoded = block.replace(b'-----BEGIN CERTIFICATE-----', b'').replace(b'-----END CERTIFICATE-----', b'')
                if hashlib.sha256(base64.b64decode(re.sub(rb'\s+', b'', encoded))).hexdigest() == target:
                    raw = raw.replace(block, b'')
            write(path, raw)
        elif name in ['untrusted_accepted', 'unapproved_client_accepted', 'weaker_tls', 'missing_probe']:
            path = case / 'certificate-auth-probes.json'; rows = load(path)
            row = next(r for r in rows if r['stage'] == ('switched-client-b' if name == 'unapproved_client_accepted' else 'switched') and r['ca'] == ('other-ca.pem' if name == 'unapproved_client_accepted' else 'ca.pem'))
            if name in ['untrusted_accepted', 'unapproved_client_accepted']: row['exit_code'] = 0
            elif name == 'weaker_tls': row['argv'] = [a.replace('VERIFY_IDENTITY', 'REQUIRED') for a in row['argv']]
            else: rows.pop()
            save(path, rows)
        elif name == 'reload_accepted':
            path = case / 'certificate-failed-reload.json'; value = load(path); value['exit_code'] = 0; save(path, value)
        elif name in ['missing_reload', 'missing_restore']:
            path = packet / 'commands.json'; rows = load(path)
            label = case.name + '-certificate-' + ('reload-b' if name == 'missing_reload' else 'restore-a')
            save(path, [r for r in rows if r['label'] != label])
        elif name in ['wrong_jdbc_peer', 'wrong_jdbc_failure']:
            trust = 'overlap' if name == 'wrong_jdbc_peer' else 'old'
            path = case / ('certificate-jdbc-' + trust + '.json'); value = load(path)
            if name == 'wrong_jdbc_peer': value['server_sha256'] = load(packet / 'certificate-jdbc-artifact.json')['server_a_sha256']
            else: value['tls_error'] = False
            save(path, value)
            write(packet / (case.name + '-certificate-jdbc-logs-' + trust + '.stdout'), (json.dumps(value) + '\n').encode())
        elif name == 'writable_driver':
            path = case / 'certificate-jdbc-overlap-ended.json'; value = load(path)
            next(m for m in value['Mounts'] if m['Destination'] == '/mysql-driver.jar')['RW'] = True
            save(path, value)
        elif name == 'old_root_replacement':
            path = case / 'host-2-configuration.json'; value = load(path); value['database']['tls']['ca_pem'] = '/seata-tls/ca.pem'; save(path, value)
        elif name == 'wrong_password_refusal':
            old = secret(load(case / 'host-1-started.json'))
            path = case / 'certificate-refusal-ended.json'; value = load(path)
            value['Config']['Env'] = ['SEATA_HOST_PASSWORD=' + old if v.startswith('SEATA_HOST_PASSWORD=') else v for v in value['Config']['Env']]
            save(path, value)
        elif name == 'empty_tc_witness':
            for phase in ['before', 'after']: save(case / ('certificate-tc-' + phase + '.json'), [])
        elif name == 'pending_changed':
            path = case / 'certificate-pending-after-refusal.bin'; raw = bytearray(path.read_bytes()); raw[-1] ^= 1; write(path, raw)
        elif name == 'branch_advanced':
            path = packet / (case.name + '-certificate-control.stdout'); fields = path.read_bytes().strip().split(b'\t'); fields[-2] = b'1'; write(path, b'\t'.join(fields) + b'\n')
        elif name == 'prepared_missing':
            write(packet / (case.name + '-certificate-prepared.stdout'), b'')
        else:
            write(packet / (case.name + '-certificate-tls-policy.stdout'), b'0\tTLSv1.3\t/seata-tls/ca.pem\n')
        try:
            certificates(packet)
        except ValueError as error:
            assert str(error) == expected, (name, str(error), expected)
            observations.append(dict(case=name, rejected=True, reason=str(error)))
        else:
            raise AssertionError('Weakened certificate evidence accepted: ' + name)
    certificates(args.packet)
    report = dict(status='passed', baseline_before_after=True, controls=observations, whole_plan_complete=False)
    (args.scratch / 'result.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(status='passed', controls=len(observations))))


if __name__ == '__main__':
    main()
