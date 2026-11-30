"""Recompute evidence catalogs after deliberate semantic corruption; require refusal."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import struct
import uuid
import zlib
from verify_tcc_host import verify


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def controls(evidence):
    root = Path('E:/codex-builds') / ('tcc-host-controls-' + uuid.uuid4().hex[:12])
    root.mkdir(parents=True)
    baseline = verify(evidence)
    rows = []

    def change_json(case, name, change):
        path = case / name
        value = json.loads(path.read_bytes())
        change(value)
        save(path, value)

    def change_wire(case):
        path = case / 'proxy-events.json'
        rows = json.loads(path.read_bytes())
        row = next(r for r in rows if r.get('direction') == 'tc-to-sdk' and r.get('payload_type') == 3)
        raw = bytearray.fromhex(row['frame_hex'])
        head = int.from_bytes(raw[7:9], 'big')
        xid_length = int.from_bytes(raw[head+2:head+4], 'big')
        raw[head+4+xid_length+8] = 2
        row['frame_hex'] = raw.hex()
        row['sha256'] = hashlib.sha256(raw).hexdigest()
        save(path, rows)

    def replay_begin(case):
        path = case / 'proxy-events.json'
        rows = json.loads(path.read_bytes())
        row = copy.deepcopy(next(r for r in rows if r.get('direction') == 'sdk-to-tc' and r.get('payload_type') == 1))
        row['sequence'] = len(rows) + 1
        rows.append(row)
        save(path, rows)

    def change_journal(case):
        path = case / 'host.log'
        data = bytearray(path.read_bytes())
        at = 8
        while at < len(data):
            length = struct.unpack('>I', data[at:at+4])[0]
            start = at + 4
            if data[start+8] == 3:
                data[start+8] = 1
                data[start+length-4:start+length] = struct.pack('>I', zlib.crc32(data[start:start+length-4]))
                path.write_bytes(data)
                return
            at = start + length
        raise RuntimeError('Missing completed journal record')

    normal = '199-commit-normal'
    recover = '199-commit-recover'
    cases = [
        ('branch-receipt', lambda p: change_json(p / normal, 'tried.json', lambda v: v['branches'][0].update(branch_id='1')), 'Original branch receipts differ'),
        ('callback-mode', lambda p: change_wire(p / normal), 'Callback identity/data changed'),
        ('readiness', lambda p: change_json(p / normal, 'health.json', lambda v: v['checks'][2]['observations'][-1].update(status=503)), 'Same host schema readiness did not recover'),
        ('process-takeover', lambda p: change_json(p / recover, 'recovery.json', lambda v: v.update(recovered_pid=v['first_pid'])), 'Actual process takeover missing'),
        ('business-observation', lambda p: change_json(p / normal, 'completed.json', lambda v: v.update(business=[])), 'Producer business terminal differs'),
        ('physical-business', lambda p: (p / (normal + '-business.stdout')).write_text('1\t14\n'), 'Physical business terminal differs'),
        ('journal-state-valid-crc', lambda p: change_journal(p / normal), 'Durable Pending/Completed history differs'),
        ('replayed-begin', lambda p: replay_begin(p / normal), 'Try registration/global Begin/End replayed'),
        ('pending-replaced', lambda p: (p / recover / 'pending-journal.bin').write_bytes((p / recover / 'host.log').read_bytes()), 'Original journal replaced'),
        ('scope-overstatement', lambda p: change_json(p, 'result.json', lambda v: v.update(full_host_gate=True)), 'Scope overstated'),
        ('cleanup', lambda p: change_json(p, 'cleanup.json', lambda v: v.update(owned_container_removed=False)), 'MySQL remains'),
    ]
    for name, mutate, reason in cases:
        target = root / name
        shutil.copytree(evidence, target)
        mutate(target)
        save(target / 'catalog.json', [dict(path=p.relative_to(target).as_posix(), sha256=hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(target.rglob('*')) if p.is_file() and p.name != 'catalog.json'])
        try:
            verify(target)
        except ValueError as error:
            if str(error) != reason:
                raise RuntimeError(name + ' failed for unexpected reason: ' + str(error)) from error
            rows.append(dict(name=name, rejected=True, reason=str(error), catalog_recomputed=True))
        else:
            raise RuntimeError('Corrupt evidence accepted: ' + name)
    result = dict(baseline=baseline, rejected=len(rows), controls=rows, retained_work=str(root))
    save(root / 'result.json', result)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('evidence', type=Path)
    print(json.dumps(controls(parser.parse_args().evidence), sort_keys=True))
