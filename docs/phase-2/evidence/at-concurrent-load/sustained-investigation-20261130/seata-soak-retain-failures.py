import hashlib,json,shutil
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
P=R/'docs/phase-2/evidence/at-concurrent-load'
rows=[('java_20261130_072122_43901ddf','red','requested_nine_observed_eight'),
      ('java_20261130_072240_28bcf7c4','199','legacy_proxy_50_second_deadline'),
      ('java_20261130_072300_5b9798c9','185','legacy_proxy_50_second_deadline'),
      ('java_20261130_072607_ba4bb020','199-v2','legacy_256_callback_limit'),
      ('java_20261130_072627_6df7b06c','185-v2','legacy_256_callback_limit')]
for leaf,suffix,reason in rows:
 p=P/leaf
 for kind in ['stdout','stderr']:
  shutil.copyfile(Path('D:/Temp')/('seata-soak-'+suffix+'.'+kind),p/('controller.'+kind))
 assert json.loads((p/'cleanup.json').read_bytes())['owned_container_removed']
 (p/'incomplete-evidence.json').write_text(json.dumps(dict(status='not_accepted',reason=reason,
     counted_as_success=False,cleanup_observed=True),indent=2)+'\n')
 (p/'catalog.json').write_text(json.dumps([dict(path=f.relative_to(p).as_posix(),sha256=hashlib.sha256(f.read_bytes()).hexdigest())
     for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'],indent=2)+'\n')
 print(leaf,reason)
