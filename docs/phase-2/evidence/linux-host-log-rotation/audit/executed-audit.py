import hashlib,json,re,shutil,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_linux_host_log_rotation as native_host
import validate_native_log_rotation as native_tests
G=R/'docs/phase-2/evidence/linux-host-log-rotation';A=G/'audit';A.mkdir(exist_ok=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def read(p):return p.read_text(encoding='utf-16' if p.read_bytes().startswith(b'\xff\xfe') else 'utf-8-sig')
def cat(p):save(p/'catalog.json',{f.relative_to(p).as_posix():sha(f) for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'})
results=[]
for leaf in ['20261130_092103_3a26193f','20261130_092103_1490e8f3']:
 out=G/leaf
 for version in ['1.99.0','1.85.0']:
  for source,target in [('host-tests.stdout','tests.log'),('host-clippy.stderr','clippy.stderr.log')]:
   (out/('windows-'+version+'-'+target)).write_text(read(Path('D:/Temp')/('seata-rotation-'+version+'-'+source)),encoding='utf-8')
 cat(out);value=native_host.verify(out);results.append(dict(packet=leaf,**value))
 audit=out/'audit';audit.mkdir(exist_ok=True)
 for name in ['validate_linux_host_log_rotation.py','validate_linux_rm_host_privileges.py','validate_linux_rm_host_isolation.py','validate_linux_tc_mtls.py','validate_linux_rm_host_database_tls.py','validate_linux_rm_host_recovery.py']:
  shutil.copyfile(R/'tools/formal-source-junit'/name,audit/name)
 save(audit/'independent-validation.json',value);cat(out);native_host.verify(out)
 print(leaf,'original TC rotation verified',flush=True)
native=[]
for leaf in ['native_20261130_092247_d65199cc','native_20261130_092247_7688722c']:
 out=G/leaf;value=native_tests.verify(out);native.append(dict(packet=leaf,**value))
 audit=out/'audit';audit.mkdir(exist_ok=True);shutil.copyfile(R/'tools/formal-source-junit/validate_native_log_rotation.py',audit/'validate_native_log_rotation.py')
 save(audit/'independent-validation.json',value);cat(out);native_tests.verify(out)
 print(leaf,'native filesystem verified',flush=True)
counts={}
for version in ['1.99.0','1.85.0']:
 counts[version]={}
 for scope in ['observability','host']:
  for suffix in ['tests.stdout','tests.stderr','clippy.stdout','clippy.stderr']:
   name='seata-rotation-'+version+'-'+scope+'-'+suffix;shutil.copyfile(Path('D:/Temp')/name,A/name)
  text=read(A/('seata-rotation-'+version+'-'+scope+'-tests.stdout'))
  rows=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',text)
  counts[version][scope]=[sum(int(row[i]) for row in rows) for i in range(3)]
  assert counts[version][scope]==([60,0,5] if scope=='observability' else [11,0,2])
  assert 'Finished' in read(A/('seata-rotation-'+version+'-'+scope+'-clippy.stderr'))
for short in ['199','185']:
 assert 'Finished' in read(Path('D:/Temp')/('seata-rotation-gnu-'+short+'-clippy.stderr'))
 for ext in ['stdout','stderr']:shutil.copyfile(Path('D:/Temp')/('seata-rotation-gnu-'+short+'-clippy.'+ext),A/('gnu-'+short+'-clippy.'+ext))
for name in ['seata-rotation-checks.ps1','seata-rotation-host-checks.ps1','seata-rotation-gnu-199.ps1','seata-rotation-gnu-185.ps1','seata-rotation-gnu-199-clippy.ps1','seata-rotation-gnu-185-clippy.ps1','seata-rotation-red.stdout','seata-rotation-red.stderr','seata-rotation-green.stdout','seata-rotation-green.stderr','seata-rotation-observer-tests.stdout','seata-rotation-observer-tests.stderr']:
 shutil.copyfile(Path('D:/Temp')/name,A/name)
assert 'no `StructuredLogRotationConfig` in the root' in read(A/'seata-rotation-red.stderr')
save(A/'validation.json',dict(status='passed',normal_host_globals=4,profiles=results,native_filesystem_tests=16,native_profiles=native,windows=counts,whole_plan_complete=False,production_capacity_certified=False))
shutil.copyfile(__file__,A/'executed-audit.py');cat(A)
print('ROTATION_INCREMENT_VERIFIED',flush=True)
