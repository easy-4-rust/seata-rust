import collections,csv,hashlib,json,shutil
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');P=R/'docs/phase-2/evidence/at-concurrent-load';A=P/'sustained-investigation-20261130';A.mkdir(exist_ok=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
def cat(p):save(p/'catalog.json',[dict(path=f.relative_to(p).as_posix(),sha256=sha(f)) for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'])
for leaf,version in [('java_20261130_072939_895a1119','199'),('java_20261130_073001_07d8ecfc','185')]:
 p=P/leaf
 for kind in ['stdout','stderr']:shutil.copyfile(Path('D:/Temp')/f'seata-soak-{version}-v3.{kind}',p/('controller.'+kind))
 cleanup=json.loads((p/'cleanup.json').read_bytes());assert cleanup['owned_container_removed']
 raw=Path(cleanup['work'])/'data/mysql/general_log.CSV';counts=collections.Counter();connections=set();queries=collections.Counter();per_connection=collections.Counter();total=0
 with raw.open(encoding='latin-1',newline='') as stream:
  for row in csv.reader(stream,escapechar='\\',doublequote=False):
   assert len(row)==6,(len(row),row[:2]);total+=1;counts[row[4]]+=1;per_connection[row[2]]+=1
   if row[4]=='Connect':connections.add(row[2])
   if row[4]=='Query':queries[row[5].split(' ',1)[0]]+=1
 case=p/('1.99-c8' if version=='199' else '1.85-c8')
 samples=json.loads((case/'resource-samples.json').read_bytes())
 summary=dict(status='FAILED_SUSTAINED_PROFILE',requested_rounds=256,requested_transactions=2048,
     last_observed_overlap_checkpoints=samples[-1]['completed_rounds'],
     mysql_general_log=dict(path=str(raw),sha256=sha(raw),bytes=raw.stat().st_size,rows=total,commands=dict(counts),
         distinct_connected_threads=len(connections),query_verbs=dict(queries)),
     native_error=(case/'client.stderr').read_text(encoding='utf-8'),counted_as_success=False,
     confirmed_failure=('driver connection 10048' if version=='185' else 'rollback unknown after connection closed; original cause still under investigation'))
 save(p/'sustained-failure.json',summary);cat(p);print(version,summary['last_observed_overlap_checkpoints'],counts.get('Connect',0),raw.stat().st_size,flush=True)
for name in ['seata-soak-default-validation.json','seata-soak-checks.ps1','seata-soak-proxy-final.stdout','seata-soak-proxy-final.stderr','seata-soak-budget-tests.stdout','seata-soak-budget-tests.stderr']:
 shutil.copyfile(Path('D:/Temp')/name,A/name)
for version in ['1.99.0','1.85.0']:
 for suffix in ['tests.stdout','tests.stderr','clippy.stdout','clippy.stderr']:
  shutil.copyfile(Path('D:/Temp')/f'seata-soak-{version}-{suffix}',A/(version+'-'+suffix))
for name in ['validate_at_concurrent.py','validate_at_sustained.py','at_concurrent_java.py','at_load_process_observer.py']:
 shutil.copyfile(R/'tools/formal-source-junit'/name,A/name)
shutil.copyfile(Path(__file__),A/'executed-resource-audit.py');cat(A)
