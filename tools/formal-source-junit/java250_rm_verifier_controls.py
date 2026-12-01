"""Offline corruptions of copied evidence; never mutate a live Java RM or database."""
import json
from pathlib import Path
import shutil
import sys
import uuid
from java250_rm_wire_verify import verify, frame


def main():
    original = Path(sys.argv[1]).resolve()
    work = Path('D:/codex-builds') / ('java250-rm-verifier-controls-' + uuid.uuid4().hex[:12])
    work.mkdir()
    shutil.copytree(original / 'actor', work / 'actor')
    for path in original.glob('*.stdout'):
        shutil.copyfile(path, work / path.name)
    verify(work)
    controls = []

    def rejected(name, changes):
        originals = {path: path.read_bytes() for path, change in changes}
        try:
            for path, change in changes: path.write_bytes(change(originals[path]))
            try: verify(work)
            except AssertionError: controls.append(name)
            else: raise AssertionError('corruption escaped the verifier: ' + name)
        finally:
            for path, raw in originals.items(): path.write_bytes(raw)

    wire = work / 'actor/wire'
    reply = next(path for path in wire.glob('*-server-*.bin') if frame(path)['envelope'] == 1 and frame(path)['kind'] == 60)
    rejected('wrong_parent_reply', [(reply, lambda raw: raw[:12] + (999).to_bytes(4, 'big', signed=True) + raw[16:])])
    callback = next(path for path in wire.glob('*-client-*.bin') if frame(path)['kind'] == 4)
    rejected('wrong_callback_branch', [(callback, lambda raw: raw[:-9] + (999).to_bytes(8, 'big', signed=True) + raw[-1:])])

    def checksum(raw):
        lines = raw.splitlines(); row = lines[0].split(b'\t'); row[-1] = b'0' * 64
        lines[0] = b'\t'.join(row)
        return b'\n'.join(lines) + b'\n'

    rejected('physical_checksum', [(work / 'commit-phase-one-globals.stdout', checksum)])
    phase_path = work / 'actor/commit-phase-one.json'
    phase = json.loads(phase_path.read_bytes()); undo = json.loads(bytes.fromhex(phase['undo_hex']))
    fields = undo['sqlUndoLogs'][1][0]['beforeImage']['rows'][1][0]['fields'][1]
    next(field for field in fields if field['name'] == 'amount')['value'] = 999
    mutated = json.dumps(undo, separators=(',', ':')).encode().hex()

    def phase_mutation(raw):
        value = json.loads(raw); value['undo_hex'] = mutated
        return json.dumps(value).encode()

    def sql_mutation(raw):
        lines = raw.splitlines()
        for index, line in enumerate(lines):
            row = line.split(b'\t')
            if len(row) == 5:
                row[3] = mutated.upper().encode(); lines[index] = b'\t'.join(row)
        return b'\n'.join(lines) + b'\n'

    rejected('coherent_undo_before_image', [(phase_path, phase_mutation), (work / 'commit-phase-one-business.stdout', sql_mutation)])
    assert len(controls) == 4
    verify(work)
    (original / 'verifier-negative-controls.json').write_bytes((json.dumps(dict(all_rejected=True, controls=controls,
        kind='offline verifier controls; not a Java RM tamper-protection claim'), indent=2) + '\n').encode())
    print('RM_VERIFIER_NEGATIVE_CONTROLS_PASS', controls)


if __name__ == '__main__':
    main()
