import hashlib,json,re,shutil,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_linux_rm_host_logging as v
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_bytes())
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def text(p):return p.read_text(encoding='utf-16' if p.read_bytes().startswith(b'\xff\xfe') else 'utf-8-sig')
def cat(p):save(p/'catalog.json',{f.relative_to(p).as_posix():sha(f) for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'})
A=R/'docs/phase-2/evidence/mysql-metadata-peer-close/audit';results=[]
for leaf in ['20261130_085811_5123a73a','20261130_085811_40ade4ea']:
 out=R/'docs/phase-2/evidence/linux-rm-host-logging'/leaf
 for ver in ['1.99.0','1.85.0']:
  for source,target in [('tests.stdout','tests.log'),('clippy.stderr','clippy.stderr.log')]:
   (out/('windows-'+ver+'-'+target)).write_text(text(Path('D:/Temp')/('seata-peer-host-'+ver+'-'+source)),encoding='utf-8')
 audit=out/'audit';audit.mkdir(exist_ok=True)
 for name in ['validate_linux_rm_host_logging.py','validate_linux_rm_host_privileges.py','validate_linux_rm_host_isolation.py','validate_linux_tc_mtls.py','validate_linux_rm_host_database_tls.py','validate_linux_rm_host_recovery.py']:
  shutil.copyfile(R/'tools/formal-source-junit'/name,audit/name)
 shutil.copyfile('D:/Temp/seata-peer-host-checks.ps1',audit/'executed-windows-host-checks.ps1')
 for ver in ['199','185']:
  assert 'Finished' in text(Path('D:/Temp')/('seata-peer-linux-'+ver+'-clippy.stderr'))
  shutil.copyfile(Path('D:/Temp')/('seata-peer-linux-'+ver+'-clippy.stderr'),audit/('linux-'+ver+'-clippy.stderr'))
  shutil.copyfile(Path('D:/Temp')/('seata-host-signal-'+ver+'-clippy.ps1'),audit/('executed-linux-'+ver+'-clippy.ps1'))
 cat(out);result=v.verify(out);save(audit/'independent-validation.json',result);cat(out);v.verify(out)
 results.append(dict(packet=str(out.relative_to(R)),**result));print(leaf,'verified',flush=True)
save(A/'linux-regression.json',dict(status='passed',globals=4,profiles=results,whole_plan_complete=False))
for n in ['seata-peer-linux-199-validation.stderr','seata-peer-linux-185-validation.stderr','seata-peer-linux-final-a-validation.stderr','seata-peer-linux-final-b-validation.stderr']:
 shutil.copyfile(Path('D:/Temp')/n,A/n)
shutil.copyfile(__file__,A/'executed-linux-audit.py');cat(A)
print('LINUX_REGRESSION_VERIFIED',flush=True)
