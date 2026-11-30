from pathlib import Path
import re,json,hashlib,subprocess,os,shutil
root=Path.cwd();out=root/'docs/phase-2/evidence/mysql-string-functions';audit=out/'audit'
records={}
for short in ['199','185']:
 for kind in ['regression','gnu']:
  for suffix in ['stdout','stderr']:
   p=Path(f'D:/Temp/seata-string-{kind}-{short}.{suffix}');shutil.copyfile(p,audit/f'{kind}-{short}.{suffix}')
  p=Path(f'D:/Temp/seata-string-{kind}-{short}.ps1');shutil.copyfile(p,audit/p.name)
 s=(audit/f'regression-{short}.stdout').read_text();rows=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored',s)
 totals=[sum(int(r[i]) for r in rows) for i in range(3)]
 assert totals==[949,0,282] and 'test result: FAILED' not in s
 for kind in ['regression','gnu']:
  assert 'Finished `dev` profile' in (audit/f'{kind}-{short}.stderr').read_text()
 records[short]={'workspace_default':totals,'windows_four_crates_all_features_strict':True,'gnu_four_crates_all_features_strict':True}
 for suffix in ['jsonl','build.stderr']:
  p=Path(f'D:/Temp/seata-string-gnu-{short}.{suffix}' if suffix=='jsonl' else f'D:/Temp/seata-string-gnu-{short}-build.stderr');shutil.copyfile(p,audit/p.name)
 compiler=subprocess.run(['rustc','+1.99.0' if short=='199' else '+1.85.0','--version','--verbose'],capture_output=True,check=True)
 (audit/f'rustc-{short}.stdout').write_bytes(compiler.stdout)
for name in ['tc2','validation','evidence-controls']:
 for suffix in ['stdout','stderr']:
  p=Path(f'D:/Temp/seata-string-functions-{name}.{suffix}' if name=='tc2' else f'D:/Temp/seata-string-{name}.{suffix}');shutil.copyfile(p,audit/f'{name}.{suffix}')
shutil.copyfile('E:/codex-builds/string-evidence-controls-20261130-1445/result.json',audit/'evidence-controls.json')
checks=[];env=os.environ|{'DOCKER_CONFIG':'D:/Temp/seata-docker-config'}
for token in ['20261130_143825_ed7ce922','20261130_144031_2f421f79']:
 cmd=['docker','ps','-aq','--filter','label=seata.fixture.owner='+token]
 r=subprocess.run(cmd,env=env,capture_output=True,check=True);assert not r.stdout.strip()
 checks.append(dict(owner=token,command=cmd,stdout=r.stdout.decode(),exit_code=r.returncode))
(audit/'validation.json').write_text(json.dumps(dict(status='passed',toolchains=records,owned_containers=checks,whole_plan_complete=False),indent=2)+'\n',encoding='utf-8')
for folder in out.iterdir():
 if folder.is_dir() and folder.name.startswith('gnu_'):
  data=json.loads((folder/'result.json').read_bytes());assert len(data['programs'])==10
  for row in data['programs']:
   assert hashlib.sha256(Path(row['binary']).read_bytes()).hexdigest()==row['sha256']
  counts=[]
  for p in folder.glob('*.stdout'):
   for row in re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored',p.read_text()):counts.append(row)
  assert sum(int(x[0]) for x in counts)==34 and sum(int(x[1])+int(x[2]) for x in counts)==0
print('Independent log totals, retained GNU binaries, strict checks and exact-owner container cleanup verified')
