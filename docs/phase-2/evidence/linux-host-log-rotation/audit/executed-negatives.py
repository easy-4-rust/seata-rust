import hashlib,json,shutil,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_linux_host_log_rotation as v
G=R/'docs/phase-2/evidence/linux-host-log-rotation';source=G/'20261130_092103_3a26193f'
work=Path('D:/Temp/seata-rotation-negative-v1');assert not work.exists();shutil.copytree(source,work)
def load(p):return json.loads(p.read_bytes())
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def cat():save(work/'catalog.json',{f.relative_to(work).as_posix():sha(f) for f in sorted(work.rglob('*')) if f.is_file() and f.name!='catalog.json'})
v.verify(work);results=[]
def attempt(name,changes):
 originals={work/n:(work/n).read_bytes() for n in changes}
 for relative,change in changes.items():
  p=work/relative;changed=change(p.read_bytes());p.write_bytes(changed)
 cat()
 try:v.verify(work)
 except (AssertionError,ValueError) as error:results.append(dict(name=name,recomputed_catalog=True,rejected=True,reason=str(error)))
 else:raise AssertionError('rotation evidence weakening accepted: '+name)
 for p,original in originals.items():p.write_bytes(original)
 print(name,'rejected',flush=True)
def j(change):
 def mutate(raw):
  value=json.loads(raw);change(value);return (json.dumps(value,indent=2)+'\n').encode()
 return mutate
manifest='commit/two-rotation/manifest.json'
attempt('missing_original_prefix',{manifest:j(lambda x:x['segments'].pop('segment-00000000000000000001.jsonl'))})
attempt('wrong_retained_suffix',{manifest:j(lambda x:x['retained'].pop(0))})
attempt('observer_started_too_late',{manifest:j(lambda x:x.update(observer_started_before_native_create=False))})
attempt('native_process_still_running',{manifest:j(lambda x:x['terminal_native_identity']['State'].update(Running=True))})
attempt('non_private_directory_mode',{'commit-two-rotation-permissions.stdout':lambda raw:raw.replace(b' 700 ',b' 777 ',1)})
attempt('wrong_retention_configuration',{'commit/two-host.json':j(lambda x:x['structured_logs'].update(rotation_files=4))})
def unsynchronized(raw):
 rows=raw.splitlines();last=json.loads(rows[-1]);last['structured_logs']['synchronized_records']-=1;return b'\n'.join(rows[:-1]+[json.dumps(last).encode()])+b'\n'
attempt('false_final_sync_report',{'commit-second-logs.stdout':unsynchronized})
phase=load(work/'commit/phase-held.json');xid=phase['xid'].encode();archive=work/'commit/two-rotation'
name=next(p.name for p in sorted(archive.glob('segment-*.jsonl')) if xid in p.read_bytes())
wrong=xid[:-1]+(b'1' if xid[-1:]!=b'1' else b'2');changed=(archive/name).read_bytes().replace(xid,wrong)
digest=hashlib.sha256(changed).hexdigest()
attempt('changed_xid_with_inner_hash_recomputed',{'commit/two-rotation/'+name:lambda raw:changed,
 manifest:j(lambda x:x['segments'][name].update(sha256=digest,bytes=len(changed)))})
A=G/'audit';save(A/'negative-controls.json',dict(baseline_copy_passed=True,rejected=len(results),cases=results))
shutil.copyfile(__file__,A/'executed-negatives.py')
print('ROTATION_NEGATIVES_VERIFIED',flush=True)
