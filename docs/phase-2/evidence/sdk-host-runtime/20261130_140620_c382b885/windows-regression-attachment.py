import hashlib,json
from pathlib import Path
ROOT=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
for name in ['20261130_140620_c382b885','20261130_140630_cc39600b']:
    packet=ROOT/'docs/phase-2/evidence/sdk-host-runtime'/name
    for version in ['1.99.0','1.85.0']:
        a=Path('D:/Temp/seata-sdk-host-runtime-'+version+'-tls.stdout').read_bytes()
        b=Path('D:/Temp/seata-sdk-host-runtime-'+version+'-sidecar.stdout').read_bytes()
        assert b'9 passed; 0 failed; 3 ignored;' in a and b'0 passed; 0 failed; 2 ignored;' in b
        (packet/('windows-'+version+'-tests.log')).write_bytes(a+b'\n'+b)
        raw=Path('D:/Temp/seata-sdk-host-runtime-'+version+'-combined-clippy.stderr').read_bytes()
        assert b'Finished' in raw
        (packet/('windows-'+version+'-clippy.stderr.log')).write_bytes(raw)
    (packet/'windows-regression-attachment.py').write_bytes(Path(__file__).read_bytes())
    catalog={p.relative_to(packet).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in packet.rglob('*') if p.is_file() and p.name!='catalog.json'}
    (packet/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n',encoding='utf-8')
print('WINDOWS_ACTUAL_LOGS_ATTACHED')
