import hashlib,json,shutil,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_at_sustained as v
def load(p):return json.loads(p.read_bytes())
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
source=R/'docs/phase-2/evidence/at-concurrent-load/java_20261130_083434_8c176564'
work=Path('D:/Temp/seata-peer-sustained-negative-v1');assert not work.exists()
shutil.copytree(source,work)
v.verify(work,sha(work/'catalog.json'))
case=work/'1.99-c8';results=[]
def mutate(name,rel,change):
 p=case/rel;original=p.read_bytes();obj=load(p);change(obj);save(p,obj)
 save(work/'catalog.json',[dict(path=f.relative_to(work).as_posix(),sha256=sha(f)) for f in sorted(work.rglob('*')) if f.is_file() and f.name!='catalog.json'])
 try:v.verify(work,sha(work/'catalog.json'))
 except (AssertionError,ValueError) as e:results.append(dict(name=name,recomputed_catalog=True,rejected=True,reason=str(e)))
 else:raise AssertionError('Sustained weakening accepted: '+name)
 p.write_bytes(original)
 print(name,'rejected',flush=True)
mutate('missing_resource_sample','resource-samples.json',lambda x:x.pop())
mutate('resource_clock_reversed','resource-samples.json',lambda x:x[1].update(monotonic_ns=x[0]['monotonic_ns']))
mutate('load_progress_absent','resource-samples.json',lambda x:[r.update(completed_rounds=0) for r in x])
mutate('pid_recycled','resource-samples.json',lambda x:x[-1]['processes'][0].update(StartTime='different'))
mutate('zero_native_resource','resource-samples.json',lambda x:x[1]['processes'][0].update(WorkingSet64=0))
mutate('cpu_clock_reversed','resource-samples.json',lambda x:x[-1]['processes'][0].update(CpuMs=-1))
mutate('native_artifact_hash_changed','client-command.json',lambda x:x.update(sha256='0'*64))
mutate('native_exit_failed','owned-client-exit.json',lambda x:x.update(exit_code=101))
A=R/'docs/phase-2/evidence/mysql-metadata-peer-close/audit'
save(A/'sustained-negative-controls.json',dict(baseline_copy_passed=True,cases=results,rejected=len(results)))
shutil.copyfile(__file__,A/'executed-sustained-negative.py')
print('SUSTAINED_NEGATIVES_PASSED',flush=True)
