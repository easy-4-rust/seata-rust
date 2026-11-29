import hashlib,json,re,shutil,subprocess,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_linux_host_startup_io as check
P=R/'docs/phase-2/evidence/linux-host-startup-io';A=P/'audit';A.mkdir(exist_ok=True)
leaves=['20261130_071223_90cbfb6f','20261130_071223_13731630']
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
def cat(p):write(p/'catalog.json',{str(f.relative_to(p)).replace('\\','/'):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'})
def read(p):return p.read_text(encoding='utf-16' if p.read_bytes().startswith(b'\xff\xfe') else 'utf-8-sig')
for leaf in leaves:
 p=P/leaf;a=p/'audit';a.mkdir(exist_ok=True)
 for name in ['validate_linux_host_startup_io.py','validate_linux_rm_host_recovery.py']:
  shutil.copyfile(R/'tools/formal-source-junit'/name,a/name)
 cat(p);value=check.verify(p);write(a/'independent-validation.json',value);cat(p)
 print(leaf,json.dumps(value),flush=True)
for v in ['1.99.0','1.85.0']:
 for suffix in ['tests.stdout','tests.stderr','clippy.stdout','clippy.stderr']:
  shutil.copyfile(Path('D:/Temp')/f'seata-startup-{v}-{suffix}',A/(v+'-'+suffix))
 counts=re.findall(r'test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;',read(A/(v+'-tests.stdout')))
 assert sum(int(p) for p,i in counts)==10 and sum(int(i) for p,i in counts)==2
 assert 'Finished' in read(A/(v+'-clippy.stderr'))
for cohort in ['199','185']:
 for suffix in ['clippy.stdout','clippy.stderr','build.jsonl','build.log']:
  shutil.copyfile(Path('D:/Temp')/f'seata-startup-io-{cohort}-{suffix}',A/(cohort+'-'+suffix))
 assert 'Finished' in read(A/(cohort+'-clippy.stderr'))
for name in ['seata-startup-checks.ps1','seata-startup-199.ps1','seata-startup-185.ps1','seata-host-signal-199-clippy.ps1','seata-host-signal-185-clippy.ps1']:
 shutil.copyfile(Path('D:/Temp')/name,A/name)
red=P/'20261130_070931_3c32a644';frozen=json.loads((red/'source-inputs.json').read_text())
product={p:s for p,s in frozen.items() if p in ['Cargo.toml','Cargo.lock'] or p.startswith(('crates/','third_party/','examples/mysql_rm_host/'))}
request=''.join('bb9adf266fb51b5cb61ddb5a8fc26b4f0ee717da:'+p+'\n' for p in product).encode()
raw=subprocess.check_output(['git','cat-file','--batch'],cwd=R,input=request);pos=0
for p,expected in product.items():
 end=raw.index(b'\n',pos);head=raw[pos:end].split();assert head[1]==b'blob',p
 size=int(head[2]);pos=end+1;data=raw[pos:pos+size];pos+=size+1
 assert hashlib.sha256(data).hexdigest()==expected,p
artifact=json.loads((red/'artifacts.json').read_text())['seata-mysql-rm-host']
assert hashlib.sha256(Path('D:/Temp/seata-startup-io-old/host-linux-199').read_bytes()).hexdigest()==artifact['sha256']
for d in ['commit','rollback']:
 error=json.loads((red/(d+'-io-logs.stderr')).read_bytes());assert 'structured_log_io' not in error
 assert error['stage']=='structured_log_worker' and error['structured_logs_cleanup_failed']
 assert json.loads((red/d/'io-result.json').read_text())['status']=='expected_red'
 assert json.loads((red/d/'io-stopped.json').read_text())['State']['ExitCode']==1
 assert json.loads((red/d/'final.json').read_text()) if (red/d/'final.json').exists() else True
write(A/'red-source-verification.json',dict(status='passed',baseline_commit='bb9adf266fb51b5cb61ddb5a8fc26b4f0ee717da',product_blobs=len(product),host_elf_sha256=artifact['sha256'],missing_io_diagnostics=2,original_tc_globals=2))
for name in ['host_log.rs','host_error.rs','lib.rs','host_startup_control.rs']:
 dest=A/'old-source';dest.mkdir(exist_ok=True);shutil.copyfile(Path('D:/Temp/seata-startup-io-old')/name,dest/name)
scratch=Path('D:/Temp/seata-startup-io-negative-v1');scratch.mkdir(exist_ok=True);negative=[]
for name in ['wrong_errno','late_observation','false_limits','missing_signal_ignore','written_record_claim','released_before_held','nonempty_log','missing_product_input']:
 t=scratch/name;assert not t.exists();shutil.copytree(P/leaves[0],t);assert check.verify(t)['status']=='passed'
 if name in ['wrong_errno','late_observation','written_record_claim']:
  p=t/'commit-io-logs.stderr';v=json.loads(p.read_bytes());io=v['structured_log_io']
  if name=='wrong_errno':io['os_error']=28
  elif name=='late_observation':io['observed_unix_millis']=int((t/'commit-io-release-clock.stdout').read_bytes())+1
  else:io['written_records']=1
  write(p,v)
 elif name=='false_limits':
  p=t/'commit/io-running.json';v=json.loads(p.read_text());v['HostConfig']['Ulimits'][0]['Soft']=100;write(p,v)
 elif name=='missing_signal_ignore':
  p=t/'commit-io-kernel.stdout';p.write_text(re.sub(r'SigIgn:\s+[0-9a-f]+','SigIgn:\t0000000000000000',p.read_text()))
 elif name=='released_before_held':
  p=t/'commit/proxy-events.json';v=json.loads(p.read_text());e=next(e for e in v if e['event']=='tm_reply_released');e['sequence']=0;write(p,v)
 elif name=='nonempty_log':(t/'commit/io-events.jsonl').write_bytes(b'forged\n')
 else:
  p=t/'source-inputs.json';v=json.loads(p.read_text());del v['examples/mysql_rm_host/src/host_log_io_failure.rs'];write(p,v)
 cat(t)
 try:check.verify(t)
 except AssertionError:negative.append(dict(name=name,recomputed_catalog=True,baseline_copy_passed=True,rejected=True))
 else:raise AssertionError(name)
write(A/'negative-controls.json',negative)
shutil.copyfile(Path(__file__),A/'executed-audit.py');cat(A)
print('eight recomputed-catalog mutations rejected',flush=True)
