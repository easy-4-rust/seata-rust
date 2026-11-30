import json, os, shutil, subprocess, hashlib
from pathlib import Path
repo=Path.cwd()
base=Path('E:/codex-builds/host-preflight-20261130')
base.mkdir(exist_ok=True)
out=repo/'docs/phase-2/evidence/host-preflight/20261130'
out.mkdir(parents=True,exist_ok=True)
env=os.environ.copy();env['DOCKER_CONFIG']='D:/Temp/seata-docker-config'
image='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
results=[]
for short in ['199','185']:
 rows=[json.loads(x) for x in Path(f'D:/Temp/seata-preflight-gnu-{short}.jsonl').read_text().splitlines() if x.startswith('{')]
 artifacts={r['target']['name']:Path(r['executable']) for r in rows if r.get('executable')}
 owned=base/short;owned.mkdir(exist_ok=True)
 files={}
 for name,label in [('check_config','check-config'),('seata-mysql-rm-host','host')]:
  source=artifacts[name];target=owned/label;shutil.copyfile(source,target)
  files[label]={'path':str(source),'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}
 work=owned/'work';work.mkdir(exist_ok=True)
 cmd=['docker','run','--rm','--pull=never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532',
  '--mount',f'type=bind,source={owned},target=/artifacts,readonly',
  '--mount',f'type=bind,source={work},target=/work',
  '-e','SEATA_PREFLIGHT_TEST_ROOT=/work','-e','SEATA_PREFLIGHT_HOST=/artifacts/host',image,'/artifacts/check-config','--nocapture']
 r=subprocess.run(cmd,env=env,capture_output=True,timeout=60)
 (out/f'gnu-{short}.stdout').write_bytes(r.stdout);(out/f'gnu-{short}.stderr').write_bytes(r.stderr)
 results.append({'rust':'1.99.0' if short=='199' else '1.85.0','image':image,'command':cmd,'exit_code':r.returncode,'artifacts':files})
 print(short,r.returncode,r.stdout.decode(errors='replace')[-1200:],r.stderr.decode(errors='replace')[-500:])
(out/'gnu-runs.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
assert all(r['exit_code']==0 for r in results)
for short in ['199','185']:
 for suffix in ['stdout','stderr']:
  for mode in ['native','gnu']:
   p=Path(f'D:/Temp/seata-preflight-{mode}-{short}-final.{suffix}');shutil.copyfile(p,out/f'{mode}-{short}-checks.{suffix}')
 shutil.copyfile(Path(f'D:/Temp/seata-preflight-gnu-{short}.jsonl'),out/f'gnu-{short}-build.jsonl')
 shutil.copyfile(Path(f'D:/Temp/seata-preflight-gnu-{short}.stderr'),out/f'gnu-{short}-build.stderr')
for suffix in ['stdout','stderr']:
 shutil.copyfile(Path(f'D:/Temp/seata-preflight-red.{suffix}'),out/f'red.{suffix}')
for name in ['examples/mysql_rm_host/src/main.rs','examples/mysql_rm_host/src/host_command.rs','examples/mysql_rm_host/src/host_arguments.rs','examples/mysql_rm_host/tests/check_config.rs','docs/phase-1/mysql-rm-host-contract.md']:
 p=out/'source'/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(repo/name,p)
manifest={str(p.relative_to(out)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in out.rglob('*') if p.is_file()}
(out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
