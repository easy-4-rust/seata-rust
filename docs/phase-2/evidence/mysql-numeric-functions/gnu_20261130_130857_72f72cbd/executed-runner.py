import hashlib,json,os,re,shutil,subprocess,time,uuid
from pathlib import Path
ROOT=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
OUT=ROOT/'docs/phase-2/evidence/mysql-numeric-functions'/('gnu_'+time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]);OUT.mkdir()
WORK=Path('E:/codex-builds')/OUT.name;WORK.mkdir()
IMAGE='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
TOKEN=OUT.name
env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config',TEMP='D:/Temp',TMP='D:/Temp')
commands=[];observations=[]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def command(label,args):
    result=subprocess.run(list(map(str,args)),env=env,cwd=ROOT,capture_output=True,timeout=90)
    (OUT/(label+'.stdout')).write_bytes(result.stdout);(OUT/(label+'.stderr')).write_bytes(result.stderr)
    commands.append(dict(label=label,argv=list(map(str,args)),exit_code=result.returncode));save(OUT/'commands.json',commands)
    assert result.returncode==0,(label,result.stdout[-1000:],result.stderr[-2000:])
    return result.stdout
for short,version in [('199','1.99.0'),('185','1.85.0')]:
    log=Path('D:/Temp/seata-numeric-gnu-'+short+'-build.jsonl');raw=log.read_bytes()
    text=raw.decode('utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8-sig')
    artifacts=[json.loads(line) for line in text.splitlines() if line.startswith('{')]
    stderr=Path('D:/Temp/seata-numeric-gnu-'+short+'-build.stderr')
    assert b'Finished' in stderr.read_bytes() or 'Finished' in stderr.read_text(encoding='utf-16')
    shutil.copyfile(log,OUT/(short+'-build.jsonl'));shutil.copyfile(stderr,OUT/(short+'-build.stderr'))
    shutil.copyfile(Path('D:/Temp/seata-numeric-gnu-'+short+'.ps1'),OUT/(short+'-build.ps1'))
    for test in ['mysql_numeric_functions','mysql_scalar_functions','mysql_case_expressions','mysql_dml_selection']:
        path,=[Path(r['executable']) for r in artifacts if r.get('executable') and r['target']['name']==test]
        data=path.read_bytes();assert data[:6]==b'\x7fELF\x02\x01'
        marker=sorted(set(x.decode() for x in re.findall(rb'rustc version[^\x00\n]*',data)))
        assert len(marker)==1 and marker[0].startswith('rustc version '+version+' ')
        binary=WORK/(short+'-'+test);binary.write_bytes(data)
        label=short+'-'+test;name='numeric-'+label.replace('_','-')+'-'+TOKEN.lower()
        container=command(label+'-create',['docker','create','--pull=never','--name',name,'--label','seata.numeric-owner='+TOKEN,'--network','none','--read-only','--memory','256m','--pids-limit','64','--mount','type=bind,source='+binary.as_posix()+',target=/test,readonly','--entrypoint','/test',IMAGE,'--nocapture']).decode().strip()
        try:
            output=command(label+'-run',['docker','start','-a',container])
            state=json.loads(command(label+'-inspect',['docker','inspect',container]))[0]
            assert state['Image']==IMAGE and state['State']['Status']=='exited' and state['State']['ExitCode']==0 and not state['State']['OOMKilled']
            assert state['Config']['Labels']['seata.numeric-owner']==TOKEN
            counts=re.findall(rb'test result: ok\. (\d+) passed; 0 failed; 0 ignored;',output);assert len(counts)==1
            passed=int(counts[0]);assert passed>=3
            observations.append(dict(version=version,test=test,passed=passed,binary=str(binary),sha256=sha(binary),compiler_marker=marker[0],image=state['Image'],container=container))
        finally:
            owned=json.loads(command(label+'-cleanup-owner',['docker','inspect',container]))[0]
            assert owned['Image']==IMAGE and owned['Config']['Labels']['seata.numeric-owner']==TOKEN
            command(label+'-remove',['docker','rm','-f',container])
save(OUT/'result.json',dict(status='passed',observations=observations,tests=sum(x['passed'] for x in observations),database_transactions=0,whole_plan_complete=False))
shutil.copyfile(Path(__file__),OUT/'executed-runner.py')
save(OUT/'catalog.json',{p.relative_to(OUT).as_posix():sha(p) for p in sorted(OUT.rglob('*')) if p.is_file() and p.name!='catalog.json'})
print(OUT,flush=True)
