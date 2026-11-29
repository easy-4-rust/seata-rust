import json,hashlib,shutil,sys,re
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_linux_host_log_supervision as audit
P=R/'docs/phase-2/evidence/linux-host-log-supervision'
leaves=['20261130_060457_adf937e1','20261130_060508_f236c054']
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
def cat(p):write(p/'catalog.json',{str(f.relative_to(p)).replace('\\','/'):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'})
def read(p):return p.read_text(encoding='utf-16' if p.read_bytes().startswith(b'\xff\xfe') else 'utf-8-sig')
source=R/'docs/phase-2/evidence/host-early-signals/windows-checks-20261130'
for leaf in leaves:
 p=P/leaf;assert json.loads((p/'result.json').read_text())['status']=='passed';copied={}
 for v in ['1.99.0','1.85.0']:
  for suffix in ['tests.log','tests.stderr.log','clippy.log','clippy.stderr.log']:
   f=source/(v+'-transport-'+suffix);d=p/('windows-'+v+'-'+suffix);shutil.copyfile(f,d);copied[d.name]=hashlib.sha256(f.read_bytes()).hexdigest()
 write(p/'shared-windows-checks.json',dict(executed_once=True,source=str(source),members=copied))
 a=p/'audit';a.mkdir(exist_ok=True)
 for name in ['validate_linux_host_log_supervision.py','validate_linux_rm_host_recovery.py','validate_linux_rm_host_isolation.py','validate_linux_tc_mtls.py','linux_host_log_capacity.py']:
  shutil.copyfile(R/'tools/formal-source-junit'/name,a/name)
 cat(p);result=audit.verify(p);write(a/'independent-validation.json',result);cat(p);print(leaf,json.dumps(result),flush=True)
A=P/'audit';A.mkdir(exist_ok=True)
write(A/'old-red-validation.json',audit.verify_red_archive(P/'20261130_055934_39ddce01'))
for v in ['1.99.0','1.85.0']:
 for suffix in ['tests.stdout','tests.stderr','clippy.stdout','clippy.stderr']:
  shutil.copyfile(Path('D:/Temp')/f'seata-log-supervision-{v}-{suffix}',A/(v+'-'+suffix))
 counts=re.findall(r'test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;',read(A/(v+'-tests.stdout')))
 assert sum(int(p) for p,i in counts)==10 and sum(int(i) for p,i in counts)==1
 assert 'Finished' in read(A/(v+'-clippy.stderr'))
for cohort in ['199','185']:
 for suffix in ['build.jsonl','build.log','linux-clippy.stdout','linux-clippy.stderr','producer-clippy.stdout','producer-clippy.stderr']:
  shutil.copyfile(Path('D:/Temp')/f'seata-log-supervision-{cohort}-{suffix}',A/(cohort+'-'+suffix))
 assert all('Finished' in read(A/(cohort+'-'+s)) for s in ['linux-clippy.stderr','producer-clippy.stderr'])
for name in ['seata-log-supervision-checks.ps1','seata-log-supervision-build-error.jsonl','seata-log-supervision-build-error-admin.jsonl']:
 shutil.copyfile(Path('D:/Temp')/name,A/name)
for name in ['examples/mysql_rm_host/src/main.rs','examples/mysql_rm_host/src/host_log.rs','examples/mysql_rm_host/tests/logging.rs','crates/seata_client/tests/live_rm_host_recovery.rs']:
 dest=A/'source'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(R/name,dest)
 for leaf in leaves:assert hashlib.sha256(dest.read_bytes()).hexdigest()==json.loads((P/leaf/'source-inputs.json').read_text())[name]
scratch=Path('D:/Temp/seata-log-supervision-negative');scratch.mkdir(exist_ok=True);negative=[]
for name in ['external_signal','wrong_worker_stage','false_clean_stop','advanced_terminal','modified_undo','changed_journal','wrong_pid','written_probe_file']:
 t=scratch/name;assert not t.exists();shutil.copytree(P/leaves[0],t);assert audit.verify(t)['status']=='passed'
 if name=='external_signal':
  p=t/'commands.json';v=json.loads(p.read_text());host=json.loads((t/'commit/probe-running.json').read_text())['Name'].lstrip('/');v.append(dict(label='forged-probe-signal',argv=['docker','kill','--signal','SIGTERM',host],exit_code=0));write(p,v)
 elif name=='wrong_worker_stage':
  p=t/'commit-probe-logs.stderr';v=json.loads(p.read_text());v['stage']='structured_log_shutdown';write(p,v)
 elif name=='false_clean_stop':
  p=t/'commit-probe-logs.stdout';p.write_text(p.read_text()+json.dumps(dict(schema_version=1,event='stopped',clean=True))+'\n')
 elif name=='advanced_terminal':
  p=t/'commit-probe-control.stdout';v=p.read_text().strip().split('\t');v[1]='1';p.write_text('\t'.join(v)+'\n')
 elif name=='modified_undo':
  p=t/'commit-probe-undo.stdout';p.write_text(p.read_text().strip()+'20\n')
 elif name=='changed_journal':
  p=t/'commit/probe-pending-journal.bin';p.write_bytes(p.read_bytes()+b'changed')
 elif name=='wrong_pid':
  p=t/'commit/probe-result.json';v=json.loads(p.read_text());v['pid']+=1;write(p,v)
 else:(t/'commit/probe-events.jsonl').write_bytes(b'not empty\n')
 cat(t)
 try:audit.verify(t)
 except AssertionError:negative.append(dict(name=name,recomputed_catalog=True,baseline_copy_passed=True,rejected=True))
 else:raise AssertionError(name)
write(A/'negative-controls.json',negative)
write(A/'final-catalogs.json',{leaf:hashlib.sha256((P/leaf/'catalog.json').read_bytes()).hexdigest() for leaf in leaves})
write(A/'checks.json',dict(windows_host_each_passed=10,windows_host_each_ignored=1,logging_child_cases_each=5,
 linux_host_and_producer_strict_clippy_versions=2,green_original_tc_globals=4,red_original_tc_globals=2,
 green_automatic_exits=4,red_manual_exits=2))
shutil.copyfile(Path(__file__),A/'executed-audit.py');cat(A);print('eight recomputed-catalog evidence mutations rejected',flush=True)
