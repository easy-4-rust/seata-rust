import hashlib,json,shutil
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');P=R/'docs/phase-2/evidence/rbatis-native-pagination/sequence_20261130_110247_b525a391';A=P/'audit'
for name in ['audit-mounted.stdout','audit-mounted.stderr','mount-review.stdout','mount-review.stderr','audit.stderr']:
    shutil.copyfile(Path('D:/Temp')/('seata-page-sequence-'+name),A/name)
(A/'audit-attempt-review.json').write_text(json.dumps(dict(reason='Initial audit expected seven affected-crate tests; actual raw output sums to eight including the existing library unit test. Corrected audit independently verifies eight passed and five ignored per compiler.',product_test_failure=False,raw_attempt_retained='audit.stderr'),indent=2)+'\n',encoding='utf-8')
shutil.copyfile(__file__,A/'executed-seal.py')
for folder in [A,P]:
    (folder/'catalog.json').write_text(json.dumps({p.relative_to(folder).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob('*')) if p.is_file() and p.name!='catalog.json'},indent=2)+'\n',encoding='utf-8')
