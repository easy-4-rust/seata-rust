import sys,json,hashlib,shutil
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_linux_rm_host_isolation as verify
P=R/'docs/phase-2/evidence/linux-rm-host-isolation'
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
def cat(p):write(p/'catalog.json',{str(f.relative_to(p)).replace('\\','/'):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'})
source=R/'docs/phase-2/evidence/host-early-signals/windows-checks-20261130'
for leaf in ['20261130_052615_90eaac38','20261130_052723_859ac715']:
 p=P/leaf
 assert json.loads((p/'result.json').read_text())['status']=='passed'
 copied={}
 for v in ['1.99.0','1.85.0']:
  for kind in ['tests.log','tests.stderr.log','clippy.log','clippy.stderr.log']:
   f=source/(v+'-transport-'+kind);d=p/('windows-'+v+'-'+kind);shutil.copyfile(f,d);copied[d.name]=hashlib.sha256(f.read_bytes()).hexdigest()
 write(p/'shared-windows-checks.json',dict(executed_once=True,source=str(source),members=copied))
 a=p/'audit';a.mkdir(exist_ok=True)
 cohort='199' if leaf.endswith('90eaac38') else '185'
 for suffix in ['ps1','jsonl','log']:
  shutil.copyfile(Path(f'D:/Temp/seata-isolation-{cohort}.{suffix}'),a/('linux-build.'+suffix))
 for suffix in ['ps1','stdout','stderr']:
  shutil.copyfile(Path(f'D:/Temp/seata-isolation-{cohort}-clippy.{suffix}'),a/('linux-clippy.'+suffix))
 for name in ['linux_rm_host_isolation.py','validate_linux_rm_host_isolation.py','validate_linux_rm_host_recovery.py','validate_linux_tc_mtls.py','validate_linux_rm_host_database_tls.py']:
  shutil.copyfile(R/'tools/formal-source-junit'/name,a/name)
 cat(p)
 result=verify.verify(p);write(a/'independent-validation.json',result);cat(p)
 print(leaf,json.dumps(result))
red=P/'20261130_052445_e16eeed3'
failure=red/'final-logs-linux-rm-host-commit-one-20261130_052445_e16eeed3.stderr'
assert json.loads(failure.read_text())['stage']=='journal_open'
assert not (red/'result.json').exists()
audit=P/'audit';audit.mkdir(exist_ok=True)
shutil.copyfile(Path('D:/Temp/seata-isolation-199-build-error.jsonl'),audit/'early-producer-build-error.jsonl')
write(audit/'failed-owner-handoff.json',dict(status='verified_failure',folder=red.name,stage='journal_open',
 explanation='Existing root-created journal was not writable by UID 65532 before explicit deployment ownership handoff.'))
scratch=Path('D:/Temp/seata-isolation-negative-evidence');scratch.mkdir(exist_ok=True)
neg=[];original=P/'20261130_052615_90eaac38'
for name in ['effective_capability','privilege_escalation','wrong_uid','writable_key','no_journal_write','fake_write_probe']:
 target=scratch/name;assert not target.exists();shutil.copytree(original,target)
 assert verify.verify(target)['status']=='passed'
 status=target/'commit-one-isolation-status.stdout'
 if name in ['effective_capability','privilege_escalation','wrong_uid']:
  field,value={'effective_capability':('CapEff','0000000000000001'),'privilege_escalation':('NoNewPrivs','0'),'wrong_uid':('Uid','0\t0\t0\t0')}[name]
  status.write_text('\n'.join(field+':\t'+value if l.startswith(field+':') else l for l in status.read_text().splitlines())+'\n')
 elif name=='writable_key':(target/'commit-one-write-denied-2.stdout').write_bytes(b'writable\n')
 elif name=='no_journal_write':
  p=target/'commit/one-isolation.json';v=json.loads(p.read_text());v['journal_writable']=False;write(p,v)
 else:
  p=target/'commands.json';v=json.loads(p.read_text());next(r for r in v if r['label']=='commit-one-write-denied-3')['argv'][-1]="printf 'denied\\n'";write(p,v)
 cat(target)
 try:verify.verify(target)
 except AssertionError:neg.append(dict(name=name,recomputed_catalog=True,rejected=True))
 else:raise AssertionError(name)
write(audit/'negative-controls.json',neg)
write(audit/'final-catalogs.json',{leaf:hashlib.sha256((P/leaf/'catalog.json').read_bytes()).hexdigest() for leaf in ['20261130_052615_90eaac38','20261130_052723_859ac715']})
cat(audit)
print('six independent evidence mutations rejected')
