import hashlib,json,shutil
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');A=R/'docs/phase-2/evidence/rbatis-native-pagination/audit'
for name in ['tc-validation.stdout','tc-validation.stderr','sdk-review.stdout','sdk-review.stderr']:
    shutil.copyfile(Path('D:/Temp/seata-rbatis-page-'+name),A/name)
shutil.copyfile(__file__,A/'executed-seal.py')
(A/'catalog.json').write_text(json.dumps(dict(members=[dict(path=p.relative_to(A).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(A.rglob('*')) if p.is_file() and p.name!='catalog.json']),indent=2)+'\n',encoding='utf-8')
