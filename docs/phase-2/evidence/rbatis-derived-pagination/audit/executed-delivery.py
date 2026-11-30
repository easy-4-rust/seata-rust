import hashlib,json,shutil,subprocess
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');G=R/'docs/phase-2/evidence/rbatis-derived-pagination';A=G/'audit'
for name,link in [('README.md','docs/phase-2/evidence/rbatis-derived-pagination/README.md'),('docs/delivery-progress.md','phase-2/evidence/rbatis-derived-pagination/README.md'),('docs/phase-0/v1-implementation-acceptance-checklist.md','../phase-2/evidence/rbatis-derived-pagination/README.md'),('docs/phase-2/v1-feature-matrix-and-recovery-guide.md','evidence/rbatis-derived-pagination/README.md')]:
    p=R/name;raw=p.read_bytes();at=raw.index(b'\n')+1
    note=('\n[单层派生 COUNT 逗号分页]('+link+')已补齐：保留派生结果集的内层窗口，正确重排原 offset/count 占位符，字符串中的括号/关键词不参与词法匹配。双 Rust 原 TC 十二笔事务中的四十八次模板调用、Windows/隔离基线/GNU 各十次数据库测试通过，十八项编译源码反例和八项证据反例拒绝。完整默认工作区各 937 passed / 281 ignored、双平台严格检查与搬迁 SDK 四配置通过；SDK 数据库事务数为零。新 TC 夹具工作目录使用 E 盘，原 D 盘现场保留。未改普通 COUNT 边界、依赖、默认 COMMIT 或 Undo/SHA 格式；完整模板/插件、GNU 原 TC、WP05–07 及后续全计划继续。\n').encode();p.write_bytes(raw[:at]+note+raw[at:])
p=R/'docs/phase-2/evidence/rbatis-html-pagination/README.md';raw=p.read_bytes();at=raw.index(b'\n')+1
note='\n后续[单层派生 COUNT 逗号分页](../rbatis-derived-pagination/README.md)已补齐该受限形状并重新验证原 TC、双平台、参数顺序和 SDK。下文剩余范围中的单层派生项由此更新；进一步嵌套、更多 SQL 形状和完整生态仍开放。\n'.encode();p.write_bytes(raw[:at]+note+raw[at:])
head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=R).decode().strip()
assert not subprocess.check_output(['git','diff','--name-only',head+'^',head,'--','Cargo.toml','Cargo.lock','crates/**/Cargo.toml'],cwd=R)
(A/'source-bindings.json').write_text(json.dumps(dict(source_commit=head,no_manifest_or_lock_changes=True,whole_plan_complete=False),indent=2)+'\n',encoding='utf-8')
for name in ['red.stdout','red.stderr','green.stdout','green.stderr','tc-validation.stdout','tc-validation.stderr','audit-final.stdout','audit-final.stderr','sdk-review.stdout','sdk-review.stderr']:
    path=Path('D:/Temp')/('seata-derived-page-'+name)
    if path.exists():shutil.copyfile(path,A/name)
shutil.copyfile(__file__,A/'executed-delivery.py')
(A/'catalog.json').write_text(json.dumps({p.relative_to(A).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(A.rglob('*')) if p.is_file() and p.name!='catalog.json'},indent=2)+'\n',encoding='utf-8')
