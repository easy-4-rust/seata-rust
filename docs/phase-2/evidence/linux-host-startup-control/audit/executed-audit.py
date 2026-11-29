import json,hashlib,shutil,sys,re
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_linux_host_startup as startup
import validate_linux_host_log_supervision as logs
P=R/'docs/phase-2/evidence/linux-host-startup-control'
leaves=['20261130_063928_f1ceb2d8','20261130_064028_ab61e5cf']
regressions=['20261130_064038_ca50e2c7','20261130_064524_e87cc48c']
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
def cat(p):write(p/'catalog.json',{str(f.relative_to(p)).replace('\\','/'):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'})
def read(p):return p.read_text(encoding='utf-16' if p.read_bytes().startswith(b'\xff\xfe') else 'utf-8-sig')
source=R/'docs/phase-2/evidence/host-early-signals/windows-checks-20261130'
for leaf in leaves:
 p=P/leaf;a=p/'audit';a.mkdir(exist_ok=True)
 for name in ['validate_linux_host_startup.py','validate_linux_rm_host_recovery.py','linux_host_startup_tests.py']:
  shutil.copyfile(R/'tools/formal-source-junit'/name,a/name)
 cat(p);result=startup.verify(p);write(a/'independent-validation.json',result);cat(p);print(leaf,json.dumps(result),flush=True)
for leaf in regressions:
 p=R/'docs/phase-2/evidence/linux-host-log-supervision'/leaf;copied={}
 for v in ['1.99.0','1.85.0']:
  for suffix in ['tests.log','tests.stderr.log','clippy.log','clippy.stderr.log']:
   f=source/(v+'-transport-'+suffix);d=p/('windows-'+v+'-'+suffix);shutil.copyfile(f,d);copied[d.name]=hashlib.sha256(f.read_bytes()).hexdigest()
 write(p/'shared-windows-checks.json',dict(executed_once=True,source=str(source),members=copied))
 a=p/'audit';a.mkdir(exist_ok=True);shutil.copyfile(R/'tools/formal-source-junit/validate_linux_rm_host_recovery.py',a/'validate_linux_rm_host_recovery-current.py')
 cat(p);value=logs.verify(p);write(a/'startup-regression-validation.json',value);cat(p);print(leaf,json.dumps(value),flush=True)
A=P/'audit';A.mkdir(exist_ok=True)
for v in ['1.99.0','1.85.0']:
 for suffix in ['tests.stdout','tests.stderr','clippy.stdout','clippy.stderr']:
  shutil.copyfile(Path('D:/Temp')/f'seata-startup-{v}-{suffix}',A/(v+'-'+suffix))
 counts=re.findall(r'test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;',read(A/(v+'-tests.stdout')))
 assert sum(int(p) for p,i in counts)==10 and sum(int(i) for p,i in counts)==2
 assert 'Finished' in read(A/(v+'-clippy.stderr'))
for cohort in ['199','185']:
 for suffix in ['build.jsonl','build.log','linux-clippy.stdout','linux-clippy.stderr']:
  shutil.copyfile(Path('D:/Temp')/f'seata-startup-{cohort}-{suffix}',A/(cohort+'-'+suffix))
 assert 'Finished' in read(A/(cohort+'-linux-clippy.stderr'))
for name in ['seata-startup-checks.ps1','seata-startup-red.stdout','seata-startup-red.stderr']:
 shutil.copyfile(Path('D:/Temp')/name,A/name)
assert 'unresolved import' in read(A/'seata-startup-red.stderr') and 'HostStartupControl' in read(A/'seata-startup-red.stderr')
for name in ['examples/mysql_rm_host/src/host_startup_control.rs','examples/mysql_rm_host/src/mysql_rm_host.rs','examples/mysql_rm_host/src/main.rs','examples/mysql_rm_host/tests/startup_control.rs']:
 dest=A/'source'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(R/name,dest)
 for leaf in leaves:assert hashlib.sha256(dest.read_bytes()).hexdigest()==json.loads((P/leaf/'source-inputs.json').read_text())[name]
scratch=Path('D:/Temp/seata-startup-negative-evidence');scratch.mkdir(exist_ok=True);negative=[]
for name in ['not_live_runtime','runtime_session_present','missing_root_observers','wrong_registration_type','cancel_wait_not_pending','journal_not_reopened','controller_snapshot_changed','missing_product_source']:
 t=scratch/name;assert not t.exists();shutil.copytree(P/leaves[0],t);assert startup.verify(t)['status']=='passed'
 if name=='not_live_runtime':
  p=t/'startup-tests/running.json';v=json.loads(p.read_text());v['State']['Running']=False;write(p,v)
 elif name in ['runtime_session_present','missing_root_observers']:
  (t/'startup-independent-live-sessions.stdout').write_text('1\n3\n' if name=='runtime_session_present' else '0\n1\n')
 elif name=='wrong_registration_type':
  p=t/'startup-tests/verified.json';v=json.loads(p.read_text());v['registration_type']=104;write(p,v)
 elif name in ['cancel_wait_not_pending','journal_not_reopened']:
  p=t/'startup-tests/passed.json';v=json.loads(p.read_text());index=1 if name=='cancel_wait_not_pending' else 2;key='blocked_cancel_wait' if index==1 else 'journal_reopened';v['cases'][index][key]=False;write(p,v)
 elif name=='controller_snapshot_changed':
  p=t/'runner.py';p.write_bytes(p.read_bytes()+b'\n# altered snapshot\n')
 else:
  p=t/'source-inputs.json';v=json.loads(p.read_text());del v['examples/mysql_rm_host/src/host_startup_control.rs'];write(p,v)
 cat(t)
 try:startup.verify(t)
 except AssertionError:negative.append(dict(name=name,recomputed_catalog=True,baseline_copy_passed=True,rejected=True))
 else:raise AssertionError(name)
write(A/'negative-controls.json',negative)
write(A/'checks.json',dict(actual_startup_cases=8,windows_host_each_passed=10,windows_host_each_ignored=2,
 linux_strict_clippy_versions=2,plain_original_tc_globals=4,tls_log_supervision_original_tc_globals=4))
write(A/'final-catalogs.json',{str((P/leaf).relative_to(R)):hashlib.sha256((P/leaf/'catalog.json').read_bytes()).hexdigest() for leaf in leaves}|
 {str((R/'docs/phase-2/evidence/linux-host-log-supervision'/leaf).relative_to(R)):hashlib.sha256((R/'docs/phase-2/evidence/linux-host-log-supervision'/leaf/'catalog.json').read_bytes()).hexdigest() for leaf in regressions})
shutil.copyfile(Path(__file__),A/'executed-audit.py');cat(A);print('eight recomputed-catalog evidence mutations rejected',flush=True)
