import hashlib,json,os,socket,subprocess,time,uuid
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
O=R/'docs/phase-2/evidence/rbatis-html-pagination'/('green_'+token);O.mkdir(parents=True)
work=Path('E:/codex-builds')/('seata-rbatis-page-'+token);work.mkdir()
data=work/'mysql';data.mkdir()
env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config',TEMP='D:/Temp',TMP='D:/Temp')
commands=[]
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(label,args,extra=None,expected=0,timeout=150):
    p=subprocess.run(list(map(str,args)),cwd=R,env=env|(extra or {}),capture_output=True,timeout=timeout)
    (O/(label+'.stdout')).write_bytes(p.stdout);(O/(label+'.stderr')).write_bytes(p.stderr)
    commands.append(dict(label=label,argv=list(map(str,args)),exit_code=p.returncode));save(O/'commands.json',commands)
    assert p.returncode==expected,(label,p.stderr[-1500:]);return p.stdout
with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
image='sha256:a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902'
container=run('create',['docker','create','--pull=never','--name','seata-page-'+token.replace('_','-'),'--label','seata.fixture.owner='+token,'--mount','type=bind,source='+data.as_posix()+',target=/var/lib/mysql','-p','127.0.0.1:'+str(port)+':3306','-e','MYSQL_ROOT_PASSWORD=page_fixture_only','-e','MYSQL_ROOT_HOST=%',image]).decode().strip()
try:
    run('start',['docker','start',container]);run('ready',['docker','exec',container,'mysqladmin','-h127.0.0.1','-uroot','-ppage_fixture_only','--wait=60','ping'])
    observations=[]
    for version,short in [('1.99.0','199'),('1.85.0','185')]:
        build=Path('D:/Temp/seata-html-page-'+short+'-green-build.jsonl');artifact=[json.loads(line) for line in build.read_text(encoding='utf-16' if build.read_bytes().startswith(b'\xff\xfe') else 'utf-8-sig').splitlines() if line.startswith('{')]
        artifact,=[a for a in artifact if a.get('reason')=='compiler-artifact' and a['target']['name']=='live_html_pagination' and a.get('executable')]
        original=Path(artifact['executable']);exe=work/('pagination-'+short+'.exe');exe.write_bytes(original.read_bytes())
        schema='page_'+short
        sql=['docker','exec','-e','MYSQL_PWD=page_fixture_only',container,'mysql','--default-character-set=utf8mb4','-h127.0.0.1','-uroot','-r','-N','-B','-e']
        run(short+'-schema',sql+['CREATE DATABASE '+schema])
        folder=O/short;folder.mkdir()
        args=[exe,'native_html_and_manual_templates_share_the_original_transaction','--ignored','--exact','--nocapture']
        output=run(short+'-native',args,dict(SEATA_MYSQL_PORT=str(port),SEATA_MYSQL_DATABASE=schema,SEATA_MYSQL_PASSWORD='page_fixture_only',SEATA_HTML_PAGE_OUT=str(folder)),expected=0)
        error=(O/(short+'-native.stderr')).read_bytes()
        assert b'1 passed; 0 failed' in output
        rows=run(short+'-independent-rows',sql+['SELECT id,note FROM '+schema+'.orm_html_pages ORDER BY id'])
        assert rows.strip()==b'1\tliteral from order by ? limit ?,?\n2\t\xe4\xb8\xad\xe6\x96\x87?\n3\tNULL\n4\texternal'
        observations.append(dict(Rust=version,native_exit_code=0,reason='HTML auto/manual and Python manual templates passed',database_rows=4,executable=str(exe),sha256=sha(exe),compiler_artifact_sha256=sha(original)))
    save(O/'result.json',dict(status='selected_template_cases_passed',observations=observations,whole_plan_complete=False,pagination_supported=True,owned_mysql_data_retained=str(data)))
finally:
    inspection=json.loads(run('inspect-owner',['docker','inspect',container]))[0];assert inspection['Config']['Labels']['seata.fixture.owner']==token and inspection['Image']==image
    run('stop',['docker','stop','--time=15',container]);run('remove-owned-container',['docker','rm',container])
    (O/'executed-runner.py').write_bytes(Path(__file__).read_bytes())
    (O/'live_html_pagination.rs').write_bytes((R/'crates/seata_orm_rbatis/tests/live_html_pagination.rs').read_bytes())
    for short in ['199','185']:
        for ext in ['green-build.jsonl','green-build.stderr']:
            (O/(short+'-'+ext)).write_bytes(Path('D:/Temp/seata-html-page-'+short+'-'+ext).read_bytes())
    save(O/'catalog.json',{p.relative_to(O).as_posix():sha(p) for p in sorted(O.rglob('*')) if p.is_file() and p.name!='catalog.json'})
print(O,flush=True)
