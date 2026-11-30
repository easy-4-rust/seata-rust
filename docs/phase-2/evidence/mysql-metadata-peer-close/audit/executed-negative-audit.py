import hashlib,json,shutil,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_mysql_metadata_peer_close as v
P=R/'docs/phase-2/evidence/mysql-metadata-peer-close';A=P/'audit'
S=Path('D:/Temp/seata-peer-negative-evidence-v1');S.mkdir(exist_ok=True)
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
def cat(p):save(p/'catalog.json',{f.relative_to(p).as_posix():hashlib.sha256(f.read_bytes()).hexdigest() for f in p.rglob('*') if f.is_file() and f.name!='catalog.json'})
pool=P/'20261130_083136_7a06fa86';active=P/'20261130_083215_deb8e20d';results=[]
for name in ['early_completion','session_still_live','wrong_native_pid','changed_quit','client_time_wait','compiler_mismatch','missing_dependency_input','business_not_rolled_back']:
 t=S/name;assert not t.exists();shutil.copytree(active if name=='business_not_rolled_back' else pool,t);assert v.verify(t)['status']=='passed'
 if name in ['early_completion','session_still_live','changed_quit']:
  file='closed' if name=='session_still_live' else 'held';p=t/'observations'/(file+'.json');x=json.loads(p.read_bytes())
  x[{'early_completion':'completed_before_release','session_still_live':'server_session_remaining','changed_quit':'quit_hex'}[name]]={'early_completion':True,'session_still_live':1,'changed_quit':'0100000002'}[name]
  save(p,x);r=json.loads((t/'result.json').read_bytes());r[file]=x;save(t/'result.json',r)
 elif name=='wrong_native_pid':
  x=json.loads((t/'original-tuple.json').read_bytes());x['OwningProcess']+=1;save(t/'original-tuple.json',x);save(t/'tcp-established.stdout',[x]);r=json.loads((t/'native-tcp-api.json').read_bytes());r['established']=[x];save(t/'native-tcp-api.json',r)
 elif name=='client_time_wait':
  x=json.loads((t/'original-tuple.json').read_bytes());x.update(State=11,StateName='TimeWait',OwningProcess=0);save(t/'tcp-after-close.stdout',[x]);r=json.loads((t/'native-tcp-api.json').read_bytes());r['after_close']=[x];save(t/'native-tcp-api.json',r)
 elif name=='compiler_mismatch':
  p=t/'compiler.stdout';p.write_bytes(p.read_bytes().replace(b'rustc 1.99.0',b'rustc 1.85.0'))
 elif name=='missing_dependency_input':
  p=t/'source-inputs.json';x=json.loads(p.read_bytes());del x['third_party/sqlx_mysql/peer-close.patch'];save(p,x)
 else:
  save(t/'observations/business.json',dict(rows=1));(t/'independent-business-rollback.stdout').write_bytes(b'1\n')
 cat(t)
 try:v.verify(t)
 except AssertionError:results.append(dict(name=name,recomputed_catalog=True,baseline_copy_passed=True,rejected=True))
 else:raise AssertionError(name)
save(A/'negative-controls.json',results);shutil.copyfile(Path(__file__),A/'executed-negative-audit.py');cat(A);print('eight recomputed-catalog mutations rejected')
