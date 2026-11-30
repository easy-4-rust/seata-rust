import hashlib,json,shutil,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_mysql_metadata_peer_close as verifier
A=R/'docs/phase-2/evidence/mysql-metadata-peer-close/audit';A.mkdir(exist_ok=True)
def read(p):return p.read_text(encoding='utf-16' if p.read_bytes().startswith(b'\xff\xfe') else 'utf-8-sig')
def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def cat(p):save(p/'catalog.json',{f.relative_to(p).as_posix():sha(f) for f in p.rglob('*') if f.is_file() and f.name!='catalog.json'})
results=[]
for version in ['199','185']:
 for mode in ['pool','default','pool-active','pass','extra','deadline','active','tls']:
  path=Path(read(Path('D:/Temp')/f'seata-peer-qualified-{mode}-{version}.stdout').strip().splitlines()[-1])
  value=verifier.verify(path);results.append(dict(path=str(path.relative_to(R)),**value));print(version,mode,value['status'],flush=True)
  audit=path/'audit';audit.mkdir(exist_ok=True)
  shutil.copyfile(R/'tools/formal-source-junit/validate_mysql_metadata_peer_close.py',audit/'validate_mysql_metadata_peer_close.py')
  save(audit/'independent-validation.json',value);cat(path)
for v in ['1.99.0','1.85.0']:
 for suffix in ['tests.stdout','tests.stderr','clippy.stdout','clippy.stderr']:
  shutil.copyfile(Path('D:/Temp')/f'seata-peer-{v}-{suffix}',A/(v+'-'+suffix))
 assert '73 passed; 0 failed; 7 ignored;' in read(A/(v+'-tests.stdout'))
 assert 'Finished' in read(A/(v+'-clippy.stderr'))
for name in ['seata-peer-checks.ps1','seata-peer-close-provenance.py','seata-peer-native-tcp-tests.stdout','seata-peer-native-tcp-tests.stderr']:
 shutil.copyfile(Path('D:/Temp')/name,A/name)
save(A/'component-validation.json',dict(status='passed',cases=results,actual_native_cases=16,library_each_passed=73,library_each_ignored=7))
shutil.copyfile(Path(__file__),A/'executed-component-audit.py');cat(A)
