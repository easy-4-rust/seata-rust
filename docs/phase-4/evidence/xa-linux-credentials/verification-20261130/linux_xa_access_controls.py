"""Reject weakened XA access evidence after a verified positive runtime packet."""
import argparse
import json
import os
from pathlib import Path
import shutil
from linux_xa_evidence_controls import load, save, write
from validate_linux_xa_access import access


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet', type=Path)
    parser.add_argument('scratch', type=Path)
    args = parser.parse_args()
    assert not args.scratch.exists()
    assert args.scratch.resolve().drive.upper() in ['D:', 'E:']
    assert args.scratch.resolve().drive == args.packet.resolve().drive
    access(args.packet)
    args.scratch.mkdir(parents=True)
    cases = {
        'scope': 'XA access runtime scope differs',
        'accepted_revocation': 'XA permission loss/restoration matrix differs',
        'missing_permission': 'XA permission loss/restoration matrix differs',
        'budget_accepted': 'XA permission loss/restoration matrix differs',
        'reused_connection': 'XA access cancellation/deadline retirement differs',
        'live_connection': 'XA access cancellation/deadline retirement differs',
        'executed_probe': 'XA access sampling executed control/business DML',
        'native_xa_probe': 'XA access sampling sent native XA/COMMIT',
        'missing_rollback': 'XA access cancelled/timed-out MySQL transaction did not roll back',
        'disabled_host': 'Actual XA host did not enable permission readiness',
        'replaced_process': 'Permission readiness replaced original XA host',
        'health_error_only': 'Real XA callback control privilege failure missing',
        'advanced_branch': 'Permission failure advanced original XA state',
        'pending_replaced': 'Permission loss replaced original Pending bytes',
        'restore_missing': 'Actual XA runtime revoke/restore differs',
    }
    observations = []
    for name, expected in cases.items():
        packet = args.scratch / name
        shutil.copytree(args.packet, packet, copy_function=os.link)
        case = packet / '1.99-recover-commit'
        if name == 'scope':
            path = packet / 'result.json'; value = load(path); value['xa_access'] = False; save(path, value)
        elif name in ['accepted_revocation', 'missing_permission', 'budget_accepted']:
            path = packet / 'access-1.99-observations/proof/xa-rm-access.json'; value = load(path)
            if name == 'accepted_revocation': value['cases'][0]['access_rejected'] = False
            elif name == 'missing_permission': value['cases'].pop()
            else: value['invalid_budgets_rejected'] = 0
            save(path, value)
        elif name in ['reused_connection', 'live_connection', 'missing_rollback']:
            path = packet / 'access-1.99-observations/proof/xa-access-retirement.json'; value = load(path)
            if name == 'reused_connection': value['timed_out_connection'] = value['cancelled_connection']; save(path, value)
            elif name == 'live_connection': value['active_host_sessions'] = 1; save(path, value)
            else:
                path = packet / 'access-1.99-commands.stdout'
                rows = [r for r in path.read_bytes().splitlines() if not r.startswith(str(value['cancelled_connection']).encode()+b'\t') or bytes.fromhex(r.split(b'\t', 2)[2].decode()) != b'ROLLBACK']
                write(path, b'\n'.join(rows)+b'\n')
        elif name in ['executed_probe', 'native_xa_probe']:
            path = packet / 'access-1.99-commands.stdout'; raw = path.read_bytes()
            connection = next(r.split(b'\t', 1)[0] for r in raw.splitlines() if b'\tConnect\t' in r and bytes.fromhex(r.split(b'\t', 2)[2].decode()).startswith(b'host_tls_two@'))
            sql = b'UPDATE seata_rs_xa_branch_v1 SET phase=1' if name == 'executed_probe' else b'XA RECOVER'
            write(path, raw+connection+b'\tQuery\t'+sql.hex().encode()+b'\n')
        elif name == 'disabled_host':
            path = packet / '1.99-commit/host-1-configuration.json'; value = load(path); value['xa_permissions'] = None; save(path, value)
        elif name == 'replaced_process':
            path = case / 'permission-host-restored.json'; value = load(path); value['State']['Pid'] += 1; save(path, value)
        elif name in ['health_error_only', 'advanced_branch']:
            path = case / 'permission-denied.json'; value = load(path)
            if name == 'health_error_only':
                for row in value['errors']: row[9] = 'SELECT @@server_uuid,DATABASE()'
            else: value['control'][-2] = '1'
            save(path, value)
        elif name == 'pending_replaced':
            write(case / 'permission-pending.bin', b'wrong pending bytes')
        else:
            path = packet / 'commands.json'; value = load(path)
            save(path, [r for r in value if r['label'] != '1.99-recover-commit-permission-restore'])
        try:
            access(packet)
        except ValueError as error:
            assert str(error) == expected, (name, str(error), expected)
            observations.append(dict(case=name, rejected=True, reason=str(error)))
        else:
            raise AssertionError('Weakened evidence accepted: '+name)
    access(args.packet)
    result = dict(status='passed', baseline_before_after=True, controls=observations, whole_plan_complete=False)
    (args.scratch / 'result.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
