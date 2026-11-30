import hashlib,itertools,json,os,stat,subprocess,sys
from pathlib import Path
root=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
audit=root/'docs/phase-4/evidence/mysql-rm-host-tcc-security-faults/audit-20261201'
docker=['docker','--config','D:/Temp/seata-docker-config']
compression=[]
for policy,fault in [('delayed','report_reject'),('delayed','report_lost'),('delayed','report_cancel'),('immediate','report_lost'),('immediate','report_cancel'),('immediate','report_reject')]:
 config=json.loads((audit/'increment.json').read_bytes()) if (audit/'increment.json').exists() else dict(packets=[])
 matches=[root/name for name in config['packets'] if json.loads((root/name/'result.json').read_bytes())['context_report']==policy and json.loads((root/name/'result.json').read_bytes())['report_fault']==fault]
 if not matches:
  label=policy+'-'+fault;print('RUNNING '+label,flush=True)
  result=subprocess.run([sys.executable,'-B','tools/formal-source-junit/tcc_security_fault_matrix.py','--policy',policy,'--fault',fault],cwd=root,capture_output=True,env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp'))
  (audit/(label+'-controller.stdout')).write_bytes(result.stdout);(audit/(label+'-controller.stderr')).write_bytes(result.stderr)
  if result.returncode:raise RuntimeError(label+': '+result.stderr.decode(errors='replace')[-1800:])
  print(result.stdout.decode().strip(),flush=True)
  config=json.loads((audit/'increment.json').read_bytes());matches=[root/config['packets'][-1]]
 packet=matches[0];token=packet.name;work=Path('E:/codex-builds')/('linux-tcc-dynamic-'+token)
 state=subprocess.run(docker+['ps','-a','-q','--filter','label=seata.tcc.linux.owner='+token],capture_output=True)
 assert state.returncode==0 and not state.stdout.strip()
 assert work.resolve().is_relative_to(Path('E:/codex-builds').resolve())
 rows=[]
 for part in ['data','artifacts']:
  for p in (work/part).rglob('*'):
   meta=p.lstat()
   if meta.st_file_attributes&0x400 or not stat.S_ISREG(meta.st_mode):continue
   assert p.resolve().is_relative_to(work.resolve())
   before=hashlib.sha256(p.read_bytes()).hexdigest();r=subprocess.run(['compact','/C','/F','/I','/Q',str(p)],capture_output=True)
   assert r.returncode==0 and hashlib.sha256(p.read_bytes()).hexdigest()==before,p
   rows.append(dict(path=p.relative_to(work).as_posix(),sha256=before))
 compression.append(dict(packet=token,owner_label='seata.tcc.linux.owner='+token,remaining=[],files=rows))
 (audit/'runtime-recompression.json').write_text(json.dumps(compression,indent=2)+'\n')
 print('RETAINED '+token+' '+str(len(rows))+' unchanged files',flush=True)
print('ALL_SIX_SECURE_FAULT_PROFILES_AND_CONTROLS_VERIFIED',flush=True)
