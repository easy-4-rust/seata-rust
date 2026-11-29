import json,hashlib,shutil,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_linux_rm_host_privileges as audit
P=R/'docs/phase-2/evidence/linux-rm-host-privileges'
leaves=['20261130_053235_7c1a0420','20261130_053358_c4110198']
if '--one' in sys.argv:leaves=leaves[:1]
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
def cat(p):write(p/'catalog.json',{str(f.relative_to(p)).replace('\\','/'):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'})
source=R/'docs/phase-2/evidence/host-early-signals/windows-checks-20261130'
for leaf in leaves:
 p=P/leaf;assert json.loads((p/'result.json').read_text())['status']=='passed'
 copied={}
 for v in ['1.99.0','1.85.0']:
  for suffix in ['tests.log','tests.stderr.log','clippy.log','clippy.stderr.log']:
   f=source/(v+'-transport-'+suffix);d=p/('windows-'+v+'-'+suffix);shutil.copyfile(f,d);copied[d.name]=hashlib.sha256(f.read_bytes()).hexdigest()
 write(p/'shared-windows-checks.json',dict(executed_once=True,source=str(source),members=copied))
 a=p/'audit';a.mkdir(exist_ok=True)
 for name in ['linux_rm_host_privileges.py','validate_linux_rm_host_privileges.py','validate_linux_rm_host_isolation.py','validate_linux_rm_host_recovery.py','validate_linux_rm_host_database_tls.py','validate_linux_tc_mtls.py','rm_host_least_privilege.py']:
  shutil.copyfile(R/'tools/formal-source-junit'/name,a/name)
 cat(p);result=audit.verify(p);write(a/'independent-validation.json',result);cat(p)
 print(leaf,json.dumps(result),flush=True)
if len(leaves)<2:sys.exit(0)
control=P/'audit';control.mkdir(exist_ok=True)
scratch=Path('D:/Temp/seata-linux-privilege-negative');scratch.mkdir(exist_ok=True)
negative=[]
for name in ['extra_process','probe_unrestricted','unlocked_definer','wrong_pid','advanced_terminal','altered_undo','no_callback_progress','ready_when_denied','missing_restored_grant']:
 target=scratch/name;assert not target.exists();shutil.copytree(P/leaves[0],target)
 assert audit.verify(target)['status']=='passed'
 if name=='extra_process':
  p=target/'least-grants-host_tls_one.stdout';p.write_text(p.read_text()+"GRANT PROCESS ON *.* TO `host_tls_one`@`%`\n")
 elif name=='probe_unrestricted':
  p=target/'privileges/host_tls_writer-probes.json';v=json.loads(p.read_text());v[1]['exit_code']=0;write(p,v)
 elif name=='unlocked_definer':
  p=target/'least-account-facts.stdout';p.write_text(p.read_text().replace('host_metadata\t%\t\tY','host_metadata\t%\t\tN'))
 elif name in ['wrong_pid','no_callback_progress','ready_when_denied','advanced_terminal']:
  p=target/'commit/permission-denied.json';v=json.loads(p.read_text())
  if name=='wrong_pid':v['pid']+=1
  elif name=='no_callback_progress':v['callback_failures_after']=v['callback_failures_before']
  elif name=='ready_when_denied':v['ready']='ready\n'
  else:
   v['control'][1]='1'
   (target/'commit-permission-control.stdout').write_text('\t'.join(v['control'])+'\n')
  write(p,v)
 elif name=='altered_undo':
  p=target/'commit-permission-undo.stdout';p.write_text(p.read_text().strip()+'20\n')
 else:
  p=target/'commit-permission-restored-grants.stdout';p.write_text(p.read_text().replace('GRANT SELECT, INSERT, DELETE ON `admission`.`undo_log`','GRANT SELECT, INSERT ON `admission`.`undo_log`'))
 cat(target)
 try:audit.verify(target)
 except AssertionError:negative.append(dict(name=name,recomputed_catalog=True,baseline_copy_passed=True,rejected=True))
 else:raise AssertionError(name)
write(control/'negative-controls.json',negative)
write(control/'final-catalogs.json',{leaf:hashlib.sha256((P/leaf/'catalog.json').read_bytes()).hexdigest() for leaf in leaves})
shutil.copyfile(Path(__file__),control/'executed-audit.py');cat(control)
print('nine independent recomputed-catalog mutations rejected',flush=True)
