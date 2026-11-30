from pathlib import Path
root=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
packet=root/'docs/phase-2/evidence/sdk-host-deployment/20261130_134303_02d02a04'
for short,version in [('199','1.99'),('185','1.85')]:
    streams=[packet/('gnu-'+version+'-build.stdout'),Path('D:/Temp/seata-sdk-host-runtime-'+short+'-producer.jsonl'),Path('D:/Temp/seata-sdk-host-runtime-'+short+'-sidecar.jsonl')]
    (Path('D:/Temp')/('seata-sdk-host-runtime-'+short+'-combined.jsonl')).write_bytes(b'\n'.join(p.read_bytes().rstrip() for p in streams)+b'\n')
    logs=[packet/('gnu-'+version+'-build.stderr'),Path('D:/Temp/seata-sdk-host-runtime-'+short+'-producer.stderr'),Path('D:/Temp/seata-sdk-host-runtime-'+short+'-sidecar.stderr')]
    (Path('D:/Temp')/('seata-sdk-host-runtime-'+short+'-combined.stderr')).write_bytes(b'\n'.join(p.read_bytes().rstrip() for p in logs)+b'\n')
