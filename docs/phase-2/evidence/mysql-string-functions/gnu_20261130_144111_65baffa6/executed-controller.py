from pathlib import Path
import json,hashlib,os,subprocess,shutil,uuid,datetime
root=Path.cwd();token=datetime.datetime.now().strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
out=root/'docs/phase-2/evidence/mysql-string-functions'/('gnu_'+token);out.mkdir()
work=Path('E:/codex-builds')/('string-gnu-'+token);work.mkdir()
env=os.environ|{'DOCKER_CONFIG':'D:/Temp/seata-docker-config'}
observations=[];image='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
for short in ['199','185']:
 rows=[json.loads(line) for line in Path(f'D:/Temp/seata-string-gnu-{short}.jsonl').read_text().splitlines() if line.startswith('{')]
 artifacts=[r for r in rows if r.get('executable')]
 assert len(artifacts)==5
 owned=work/short;owned.mkdir()
 for r in artifacts:
  name=r['target']['name'];binary=Path(r['executable']);target=owned/name;shutil.copyfile(binary,target)
  cmd=['docker','run','--rm','--pull=never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532','--memory','256m','--pids-limit','64','--mount',f'type=bind,source={owned},target=/artifacts,readonly',image,'/artifacts/'+name]
  result=subprocess.run(cmd,env=env,capture_output=True,timeout=60)
  (out/f'{short}-{name}.stdout').write_bytes(result.stdout);(out/f'{short}-{name}.stderr').write_bytes(result.stderr)
  assert result.returncode==0,(short,name,result.stderr)
  observations.append(dict(version=short,name=name,binary=str(target),sha256=hashlib.sha256(target.read_bytes()).hexdigest(),command=cmd,exit_code=0))
(out/'result.json').write_text(json.dumps(dict(status='passed',programs=observations,database_transactions=0),indent=2)+'\n',encoding='utf-8')
shutil.copyfile(__file__,out/'executed-controller.py')
(out/'catalog.json').write_text(json.dumps({str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in out.rglob('*') if p.is_file()},indent=2)+'\n',encoding='utf-8')
print(out)
