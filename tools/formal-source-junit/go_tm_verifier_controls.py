"""Offline mutations of copied Go TM evidence; no live service or SDK mutation."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import uuid
from go_tm_wire_verify import verify
from java250_rm_wire_verify import frame


def main():
    original = Path(sys.argv[1]).resolve()
    work = Path('D:/codex-builds') / ('go-tm-verifier-controls-' + uuid.uuid4().hex[:12])
    work.mkdir()
    for name in ['actor', 'bridge']: shutil.copytree(original / name, work / name)
    for name in ['original-go.tar.gz', 'registration-barrier.json', 'physical.stdout']: shutil.copyfile(original / name, work / name)
    verify(work); controls = []

    def rejected(name, path, change):
        raw = path.read_bytes()
        try:
            path.write_bytes(change(raw))
            try: verify(work)
            except AssertionError: controls.append(name)
            else: raise AssertionError('evidence corruption escaped: ' + name)
        finally: path.write_bytes(raw)

    wire = work / 'bridge/wire'
    registration = next(path for path in wire.glob('*-server-*.bin') if frame(path)['kind'] == 102)
    rejected('wrong_registration_response_id', registration, lambda raw: raw[:12] + (999).to_bytes(4, 'big', signed=True) + raw[16:])
    response = next(path for path in wire.glob('*-server-*.bin') if frame(path)['kind'] == 8)
    rejected('wrong_response_family', response, lambda raw: raw[:16] + (10).to_bytes(2, 'big') + raw[18:])

    def checksum(raw):
        lines = raw.splitlines(); row = lines[0].split(b'\t'); row[-1] = b'0' * 64
        lines[0] = b'\t'.join(row); return b'\n'.join(lines) + b'\n'

    rejected('physical_checksum', work / 'physical.stdout', checksum)

    def status(raw):
        lines = raw.splitlines(); row = lines[0].split(b'\t')
        payload = json.loads(bytes.fromhex(row[4].decode())); payload['status'] = 1
        changed = json.dumps(payload, separators=(',', ':')).encode()
        row[1] = b'1'; row[4] = changed.hex().upper().encode(); row[5] = hashlib.sha256(changed).hexdigest().upper().encode()
        lines[0] = b'\t'.join(row); return b'\n'.join(lines) + b'\n'

    rejected('coherent_status_index_payload', work / 'physical.stdout', status)
    verify(work); assert len(controls) == 4
    (original / 'verifier-negative-controls.json').write_bytes((json.dumps(dict(all_rejected=True, controls=controls,
        kind='offline evidence-checker controls'), indent=2) + '\n').encode())
    print('GO_TM_VERIFIER_CONTROLS_PASS', controls)


if __name__ == '__main__': main()
