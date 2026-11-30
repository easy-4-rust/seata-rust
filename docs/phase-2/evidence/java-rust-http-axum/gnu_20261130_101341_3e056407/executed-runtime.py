import hashlib,json,os,re,subprocess,time,uuid,shutil
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
out=R/'docs/phase-2/evidence/java-rust-http-axum'/('gnu_'+token);out.mkdir(parents=True)
image='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
commands=[];results=[];owned=[]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def text(p):return p.read_text(encoding='utf-16' if p.read_bytes().startswith(b'\xff\xfe') else 'utf-8-sig')
def command(label,argv):
 v=subprocess.run(list(map(str,argv)),cwd=R,capture_output=True,timeout=180,env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config',TEMP='D:/Temp',TMP='D:/Temp'))
 (out/(label+'.stdout')).write_bytes(v.stdout);(out/(label+'.stderr')).write_bytes(v.stderr)
 commands.append(dict(label=label,argv=list(map(str,argv)),exit_code=v.returncode));save(out/'commands.json',commands);assert v.returncode==0,(label,v.stderr[-1500:]);return v.stdout
frozen={p.relative_to(R).as_posix():sha(p) for prefix in ['crates/seata_axum','crates/seata_tm','crates/seata_transport','crates/seata_protocol'] for p in (R/prefix).rglob('*') if p.is_file()}
frozen.update({name:sha(R/name) for name in ['Cargo.toml','Cargo.lock','docs/phase-2/axum-http-propagation-contract.md']});save(out/'source-inputs.json',frozen)
try:
 for short,version in [('199','1.99'),('185','1.85')]:
  build=Path('D:/Temp')/('seata-axum-gnu-'+short+'-build.jsonl');stderr=Path('D:/Temp')/('seata-axum-gnu-'+short+'-build.stderr')
  rows=[json.loads(l) for l in text(build).splitlines() if l.startswith('{')]
  artifact,=[r for r in rows if r.get('executable') and r['target']['name']=='propagation'];binary=Path(artifact['executable'])
  markers={x.decode() for x in re.findall(rb'rustc version[^\x00\n]*',binary.read_bytes())};assert len(markers)==1 and next(iter(markers)).startswith('rustc version '+version+'.0 ')
  assert binary.read_bytes().startswith(b'\x7fELF\x02\x01')
  for src,dest in [(build,short+'-build.jsonl'),(stderr,short+'-build.stderr'),(Path('D:/Temp')/('seata-axum-gnu-'+short+'.ps1'),short+'-executed-build.ps1')]:shutil.copyfile(src,out/dest)
  name='seata-axum-component-'+short+'-'+token.lower()
  command(short+'-create',['docker','create','--pull=never','--name',name,'--label','seata.axum-component='+token,'--network','none','--read-only','--pids-limit','128','--memory','256m','--mount',f'type=bind,source={binary.parent},target=/b,readonly','--entrypoint','/b/'+binary.name,image,'--nocapture']);owned.append(name)
  initial=json.loads(command(short+'-initial',['docker','inspect',name]))[0];assert initial['Image']==image
  command(short+'-start',['docker','start',name]);assert command(short+'-wait',['docker','wait',name]).strip()==b'0'
  log=command(short+'-logs',['docker','logs',name]);assert b'test result: ok. 10 passed; 0 failed; 0 ignored;' in log
  stopped=json.loads(command(short+'-stopped',['docker','inspect',name]))[0];assert stopped['Id']==initial['Id'] and stopped['State']['ExitCode']==0 and not stopped['State']['OOMKilled']
  results.append(dict(Rust=version,tests_passed=10,binary=str(binary),sha256=sha(binary),compiler_marker=next(iter(markers)),container_id=initial['Id']))
 assert frozen=={name:sha(R/name) for name in frozen}
 save(out/'result.json',dict(status='passed',cases=results,actual_linux_tests=20,whole_plan_complete=False))
finally:
 for name in reversed(owned):
  state=json.loads(command('cleanup-identity-'+name,['docker','inspect',name]))[0];assert state['Config']['Labels']['seata.axum-component']==token and state['Image']==image
  if state['State']['Running']:command('stop-'+name,['docker','stop','--time','5',name])
  command('remove-'+name,['docker','rm',name])
 save(out/'cleanup.json',dict(owned_containers_removed=owned))
 shutil.copyfile(__file__,out/'executed-runtime.py')
 save(out/'catalog.json',{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'})
print(out,flush=True)
