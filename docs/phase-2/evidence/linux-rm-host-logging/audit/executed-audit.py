import json,hashlib,shutil,sys,re
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_linux_rm_host_logging as audit
import validate_linux_rm_host_privileges as baseline
P=R/'docs/phase-2/evidence/linux-rm-host-logging'
leaves=['20261130_054930_a3f1a063','20261130_054940_94ceff47']
if '--intermediate' in sys.argv:leaves=['20261130_054629_8404abfd','20261130_054639_34cc75db']
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
def read(p):return p.read_text(encoding='utf-16' if p.read_bytes().startswith(b'\xff\xfe') else 'utf-8-sig')
def cat(p):write(p/'catalog.json',{str(f.relative_to(p)).replace('\\','/'):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'})
source=R/'docs/phase-2/evidence/host-early-signals/windows-checks-20261130'
def shared(p):
 copied={}
 for v in ['1.99.0','1.85.0']:
  for suffix in ['tests.log','tests.stderr.log','clippy.log','clippy.stderr.log']:
   f=source/(v+'-transport-'+suffix);d=p/('windows-'+v+'-'+suffix);shutil.copyfile(f,d);copied[d.name]=hashlib.sha256(f.read_bytes()).hexdigest()
 write(p/'shared-windows-checks.json',dict(executed_once=True,source=str(source),members=copied))
for leaf in leaves:
 p=P/leaf;assert json.loads((p/'result.json').read_text())['status']=='passed';shared(p)
 a=p/'audit';a.mkdir(exist_ok=True)
 for name in ['validate_linux_rm_host_logging.py','validate_linux_rm_host_privileges.py','validate_linux_rm_host_recovery.py']:
  shutil.copyfile(R/'tools/formal-source-junit'/name,a/name)
 cat(p);result=audit.verify(p);write(a/'independent-validation.json',result);cat(p)
 print(leaf,json.dumps(result),flush=True)
if '--intermediate' in sys.argv:sys.exit(0)
control=P/'audit';control.mkdir(exist_ok=True)
for v in ['1.99.0','1.85.0']:
 for kind in ['tests.stdout','tests.stderr','clippy.stdout','clippy.stderr']:
  f=Path('D:/Temp')/f'seata-host-logging-{v}-{kind}';shutil.copyfile(f,control/(v+'-'+kind))
 text=read(control/(v+'-tests.stdout'))
 counts=re.findall(r'test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;',text)
 assert sum(int(p) for p,i in counts)==10 and sum(int(i) for p,i in counts)==1
 assert 'Finished' in read(control/(v+'-clippy.stderr'))
for cohort in ['199','185']:
 for kind in ['build.jsonl','build.log','linux-clippy.stdout','linux-clippy.stderr']:
  f=Path('D:/Temp')/f'seata-host-logging-{cohort}-{kind}';shutil.copyfile(f,control/(cohort+'-'+kind))
 assert 'Finished' in read(control/(cohort+'-linux-clippy.stderr'))
for name in ['seata-host-logging-red.stdout','seata-host-logging-red.stderr','seata-host-logging-checks.ps1']:
 shutil.copyfile(Path('D:/Temp')/name,control/name)
assert 'String("host_document")' in (control/'seata-host-logging-red.stdout').read_text()
b=R/'docs/phase-2/evidence/linux-rm-host-privileges/20261130_054755_28a66d18';shared(b);cat(b)
value=baseline.verify(b);assert json.loads((b/'result.json').read_text())['structured_logs'] is False
for d in ['commit','rollback']:
 assert not any(l.startswith('seata_structured_logs_') for l in (b/d/'completed.metrics').read_text().splitlines())
 assert 'structured_logs' not in json.loads((b/(d+'-second-logs.stdout')).read_bytes().splitlines()[-1])
write(control/'default-profile-validation.json',value)
scratch=Path('D:/Temp/seata-host-logging-negative');scratch.mkdir(exist_ok=True)
negative=[]
for name in ['unsynchronized','wrong_byte_count','wrong_identity','credential_leak','wrong_file_mode','missing_checksum_event','missing_metrics']:
 t=scratch/name;assert not t.exists();shutil.copytree(P/leaves[0],t);assert audit.verify(t)['status']=='passed'
 if name in ['unsynchronized','wrong_byte_count']:
  p=t/'commit-second-logs.stdout';lines=p.read_text().splitlines();v=json.loads(lines[-1]);key='synchronized_records' if name=='unsynchronized' else 'written_bytes';v['structured_logs'][key]+=1;lines[-1]=json.dumps(v);p.write_text('\n'.join(lines)+'\n')
 elif name=='wrong_file_mode':(t/'commit-two-log-permissions.stdout').write_text('644 65532 65532\n')
 elif name=='missing_metrics':
  p=t/'commit/completed.metrics';p.write_text('\n'.join(l for l in p.read_text().splitlines() if not l.startswith('seata_structured_logs_received_total'))+'\n')
 else:
  p=t/'commit/two-events.jsonl';rows=[json.loads(l) for l in p.read_text().splitlines()]
  if name=='wrong_identity':rows[0]['fields']['xid']='wrong:xid'
  elif name=='credential_leak':rows[0]['fields']['secret']='seata-mysql-fixture-only'
  else:rows=[r for r in rows if r['fields']['message']!='mysql_undo_checksum_rejected']
  p.write_text(''.join(json.dumps(r)+'\n' for r in rows))
 cat(t)
 try:audit.verify(t)
 except AssertionError:negative.append(dict(name=name,recomputed_catalog=True,baseline_copy_passed=True,rejected=True))
 else:raise AssertionError(name)
write(control/'negative-controls.json',negative)
write(control/'final-catalogs.json',{leaf:hashlib.sha256((P/leaf/'catalog.json').read_bytes()).hexdigest() for leaf in leaves})
write(control/'checks.json',dict(windows_host_each_passed=10,windows_host_each_ignored=1,
 linux_strict_clippy_versions=2,logging_child_cases_each=4,old_config_rejected_logging=True,
 default_original_tc_globals=2,logging_original_tc_globals=4))
shutil.copyfile(Path(__file__),control/'executed-audit.py');cat(control)
print('seven recomputed-catalog evidence mutations rejected',flush=True)
