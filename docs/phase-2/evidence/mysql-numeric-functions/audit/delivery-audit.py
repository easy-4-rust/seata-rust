import hashlib,json,os,re,shutil,subprocess,sys
from pathlib import Path
ROOT=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
GROUP=ROOT/'docs/phase-2/evidence/mysql-numeric-functions'
OUT=GROUP/'audit';OUT.mkdir(exist_ok=False)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def text(p):
    data=p.read_bytes();return data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf-8-sig')
packet=GROUP/'20261130_130252_09b2b7f5';sys.path.insert(0,str(ROOT/'tools/formal-source-junit'))
from validate_native_sql_matrix import verify
verify(packet,True)
assert '2 failed' in text(Path('D:/Temp/seata-numeric-red.stdout')) and 'bounded bare MySQL scalar function required' in text(Path('D:/Temp/seata-numeric-red.stdout'))
assert '3 passed; 0 failed' in text(Path('D:/Temp/seata-numeric-green2.stdout'))
controls=GROUP/'source-controls_20261130_130435_cd356e6b';result=json.loads((controls/'result.json').read_bytes());assert result['source_controls_rejected']==8 and result['baseline_each']==3
for name,digest in json.loads((controls/'catalog.json').read_bytes()).items():assert sha(controls/name)==digest
for row in result['cases']:
    assert row['runtime_assertion_rejected'] and sha(Path(row['binary']))==row['sha256']
    label=row['Rust']+'-'+row['control'];assert 'test result: FAILED. 0 passed; 1 failed;' in text(controls/(label+'.stdout'))
weaken=Path('E:/codex-builds/numeric-evidence-controls-20261130-1310');weak=json.loads((weaken/'result.json').read_bytes());assert weak['baseline_before_after'] and len(weak['controls'])==8 and all(x['rejected'] for x in weak['controls'])
shutil.copyfile(weaken/'result.json',OUT/'evidence-controls.json')
gnu=GROUP/'gnu_20261130_130857_72f72cbd';runtime=json.loads((gnu/'result.json').read_bytes());assert runtime['tests']==28 and len(runtime['observations'])==8 and runtime['database_transactions']==0
for name,digest in json.loads((gnu/'catalog.json').read_bytes()).items():assert sha(gnu/name)==digest
for row in runtime['observations']:
    assert sha(Path(row['binary']))==row['sha256'] and row['compiler_marker'].startswith('rustc version '+row['version']+' ')
workspaces=[]
for version in ['1.99.0','1.85.0']:
    log=Path('D:/Temp/seata-numeric-'+version+'-workspace.stdout');counts=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',text(log));totals=[sum(int(r[i]) for r in counts) for i in range(3)];assert totals==[941,0,281],(version,totals)
    workspaces.append(dict(version=version,passed=941,failed=0,ignored=281))
    clippy=Path('D:/Temp/seata-numeric-'+version+'-clippy.stderr');assert 'Finished `dev` profile' in text(clippy) and 'error:' not in text(clippy)
    for suffix in ['workspace.stdout','workspace.stderr','clippy.stdout','clippy.stderr']:
        shutil.copyfile(Path('D:/Temp/seata-numeric-'+version+'-'+suffix),OUT/(version+'-'+suffix))
for name in ['red.stdout','red.stderr','green.stdout','green.stderr','green2.stdout','green2.stderr','tc.stdout','tc.stderr','tc-validation.stdout','tc-validation.stderr','weakenings.stdout','weakenings.stderr']:
    shutil.copyfile(Path('D:/Temp/seata-numeric-'+name),OUT/name)
for name in ['numeric_function_source_controls.py','numeric_function_evidence_controls.py']:
    shutil.copyfile(ROOT/'tools/formal-source-junit'/name,OUT/name)
for name in ['seata-numeric-workspace.ps1','seata-numeric-clippy.ps1','seata-numeric-matrix.py']:
    shutil.copyfile(Path('D:/Temp')/name,OUT/name)
shutil.copyfile(Path(__file__),OUT/'delivery-audit.py')
env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config')
for label,key,value in [('tc','seata.fixture.owner','20261130_130252_09b2b7f5'),('gnu','seata.numeric-owner',gnu.name)]:
    args=['docker','ps','-a','--filter','label='+key+'='+value,'--format','{{.ID}}'];run=subprocess.run(args,env=env,capture_output=True,check=True);assert not run.stdout.strip()
    save(OUT/(label+'-remaining-containers.json'),dict(argv=args,exit_code=run.returncode,stdout=run.stdout.decode()))
commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip()
assert not subprocess.check_output(['git','diff','HEAD^','HEAD','--','Cargo.toml','Cargo.lock'],cwd=ROOT)
save(OUT/'validation.json',dict(status='passed',source_commit=commit,globals=64,java_druid_jdbc_cases=16,
    source_controls_rejected=8,evidence_controls_rejected=8,gnu_tests=28,gnu_database_transactions=0,
    workspaces=workspaces,strict_clippy_platforms=['windows','x86_64-unknown-linux-gnu'],
    packages=['seata-at','seata-db-mysql','seata-orm-rbatis','seata-orm-seaorm'],new_dependencies=False,
    default_changed_commit_enabled=False,whole_plan_complete=False))
save(OUT/'catalog.json',dict(members=[dict(path=p.relative_to(OUT).as_posix(),sha256=sha(p)) for p in sorted(OUT.rglob('*')) if p.is_file() and p.name!='catalog.json']))
print('NUMERIC_DELIVERY_AUDIT_PASSED',commit,workspaces)
