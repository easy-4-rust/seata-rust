"""Recompute the catalog after each evidence weakening; acceptance must still fail."""
import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil

from validate_rbatis_mysql import verify


def save(path, value):
    # Copies use hard links to immutable evidence; replace only the changed member.
    path.unlink(missing_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def catalog(packet):
    save(packet / 'catalog.json', dict(members=[dict(path=path.relative_to(packet).as_posix(),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest()) for path in sorted(packet.rglob('*'))
        if path.is_file() and path.name != 'catalog.json']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet', type=Path)
    parser.add_argument('scratch', type=Path)
    args = parser.parse_args()
    if args.scratch.exists(): raise ValueError('Use a new scratch directory; retained evidence is never deleted')
    if args.scratch.resolve().drive.upper() not in ('D:', 'E:'): raise ValueError('Scratch must be on D or E')
    args.scratch.mkdir(parents=True)
    with contextlib.redirect_stdout(io.StringIO()): verify(args.packet, True)
    baseline = args.scratch / 'relocated-baseline'
    shutil.copytree(args.packet, baseline, copy_function=os.link)
    for version in ['1.99', '1.85']:
        for direction in ['commit', 'rollback']:
            folder = baseline / (version + '-' + direction)
            state = json.loads((folder / 'gnu-live.json').read_bytes())
            next(mount for mount in state['Mounts'] if mount['Destination'] == '/w')['Source'] = str(folder)
            save(folder / 'gnu-live.json', state)
    catalog(baseline)
    with contextlib.redirect_stdout(io.StringIO()): verify(baseline, True)
    cases = ['windows_identity', 'wrong_image', 'no_kernel_pid', 'writable_root', 'wrong_network',
             'different_binary_mount', 'skip_derived', 'wrong_direction', 'cleanup_not_done']
    rows = []
    for name in cases:
        target = args.scratch / name
        shutil.copytree(args.packet, target, copy_function=os.link)
        # The witness mount intentionally names the original physical evidence folder.
        # The baseline verifier accepts a copy only when its mount identity is adjusted
        # to that copy. This alteration is present in every control and is not the defect.
        for version in ['1.99', '1.85']:
            for direction in ['commit', 'rollback']:
                folder = target / (version + '-' + direction)
                state = json.loads((folder / 'gnu-live.json').read_bytes())
                next(mount for mount in state['Mounts'] if mount['Destination'] == '/w')['Source'] = str(folder)
                if version == '1.99' and direction == 'commit':
                    if name == 'windows_identity': state['Config']['Entrypoint'] = ['C:/test.exe']
                    if name == 'wrong_image': state['Image'] = 'sha256:' + '0' * 64
                    if name == 'no_kernel_pid': state['State']['Pid'] = 0
                    if name == 'writable_root': state['HostConfig']['ReadonlyRootfs'] = False
                    if name == 'wrong_network': state['HostConfig']['NetworkMode'] = 'bridge'
                    if name == 'different_binary_mount': next(m for m in state['Mounts'] if m['Destination'] == '/test')['Source'] = 'E:/another/test'
                    if name in ('skip_derived', 'wrong_direction'):
                        key = 'SEATA_RBATIS_DERIVED_PAGE' if name == 'skip_derived' else 'SEATA_SQL_MATRIX_DIRECTION'
                        state['Config']['Env'] = [key + '=0' if value.startswith(key + '=') else value for value in state['Config']['Env']]
                    if name == 'cleanup_not_done':
                        cleanup = json.loads((folder / 'gnu-cleanup.json').read_bytes()); cleanup['removed'] = False
                        save(folder / 'gnu-cleanup.json', cleanup)
                save(folder / 'gnu-live.json', state)
        catalog(target)
        try:
            with contextlib.redirect_stdout(io.StringIO()): verify(target, True)
        except ValueError as error:
            reason = str(error)
            if not reason.startswith('GNU '): raise AssertionError('Control rejected outside GNU identity: ' + reason) from error
            rows.append(dict(case=name, rejected=True, reason=reason))
        else: raise AssertionError('Evidence weakening accepted: ' + name)
    with contextlib.redirect_stdout(io.StringIO()): verify(args.packet, True)
    save(args.scratch / 'result.json', dict(baseline_before_after=True, relocated_baseline=True, controls=rows, whole_plan_complete=False))
    print(json.dumps(dict(status='passed', controls=len(rows), report=str(args.scratch / 'result.json'))))


if __name__ == '__main__': main()
