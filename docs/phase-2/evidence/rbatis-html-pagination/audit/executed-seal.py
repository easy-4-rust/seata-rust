import hashlib,json,shutil
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');A=R/'docs/phase-2/evidence/rbatis-html-pagination/audit'
for name in ['audit.stdout','audit.stderr','sdk-review.stdout','sdk-review.stderr','tc-validation.stdout','tc-validation.stderr','compat-validation.stdout','compat-validation.stderr','core.stdout','core.stderr']:
    path=Path('D:/Temp')/('seata-html-page-'+name)
    if path.exists():shutil.copyfile(path,A/name)
shutil.copyfile(__file__,A/'executed-seal.py')
(A/'catalog.json').write_text(json.dumps({p.relative_to(A).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(A.rglob('*')) if p.is_file() and p.name!='catalog.json'},indent=2)+'\n',encoding='utf-8')
