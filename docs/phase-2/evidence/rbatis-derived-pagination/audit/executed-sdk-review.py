import hashlib,importlib.util,json,shutil,subprocess,zipfile
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');G=R/'docs/phase-2/evidence/rbatis-derived-pagination';A=G/'audit';S=G/'sdk_20261130_122722_9fc87d4c'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
for name,digest in read(S/'catalog.json').items():assert sha(S/name)==digest
result=read(S/'result.json');assert result['status']=='passed' and result['database_transactions_executed']==0 and len(result['observations'])==4
repro=read(S/'reproducibility.json');sealed=Path(repro['first']);assert sha(S/'sdk-bundle.zip')==repro['sha256']
assert (sealed/'sdk-bundle.zip').read_bytes()==(Path(repro['second'])/'sdk-bundle.zip').read_bytes()==(S/'sdk-bundle.zip').read_bytes()
spec=importlib.util.spec_from_file_location('page_sdk_exporter',R/'tools/export_sdk.py');exp=importlib.util.module_from_spec(spec);spec.loader.exec_module(exp)
descriptor=exp.verify(sealed);assert descriptor['source_commit']==result['source_commit']==subprocess.check_output(['git','rev-parse','HEAD'],cwd=R).decode().strip()
with zipfile.ZipFile(S/'sdk-bundle.zip') as archive:
    for member in descriptor['members']:assert hashlib.sha256(archive.read(member['path'])).hexdigest()==member['sha256']
    for path in ['crates/seata_at/src/my_sql_page_template.rs','crates/seata_at/src/my_sql_page_source.rs','crates/seata_at/src/sql_recognizer_factory.rs','crates/seata_orm_rbatis/src/rbatis_mysql_page_executor.rs']:
        assert archive.read('sdk/'+path)==subprocess.check_output(['git','show',result['source_commit']+':'+path],cwd=R)
commands=read(S/'commands.json');assert len(commands)==17 and all(c['exit_code']==0 for c in commands)
for version in ['1.99.0','1.85.0']:
    for profile in ['default','axum']:
        label=version+'-'+profile;output=(S/(label+'-run.stdout')).read_bytes()
        assert b'SDK_CONSUMER_RBATIS_PAGE_TYPE_OK' in output and b'SDK_CONSUMER_CONTEXT_AND_ORM_OK' in output
        metadata=read(S/(label+'-metadata.stdout'));assert Path(metadata['workspace_root'])==Path(repro['relocated'])/'app'
        orm,=[p for p in metadata['packages'] if p['name']=='seata-orm-rbatis'];assert orm['source'] is None and Path(orm['manifest_path'])==Path(repro['relocated'])/'sdk/crates/seata_orm_rbatis/Cargo.toml'
        command=next(c for c in commands if c['label']==label+'-metadata');assert '--filter-platform' in command['argv']
for name in ['export-tests.stdout','export-tests.stderr']:
    shutil.copyfile(Path('D:/Temp/seata-derived-page-'+name),A/name)
shutil.copyfile('D:/Temp/seata-derived-page-workspace.ps1',A/'executed-workspace.ps1')
save(A/'sdk-independent-review.json',dict(status='passed',source_commit=result['source_commit'],profiles=4,target='x86_64-pc-windows-msvc',database_transactions=0,reproducible=True,source_blobs_verified=True,native_page_trait_marker_verified=True))
validation=read(A/'validation.json');validation['sdk_profiles']=4;validation['sdk_database_transactions']=0;save(A/'validation.json',validation)
shutil.copyfile(__file__,A/'executed-sdk-review.py')
save(A/'catalog.json',dict(members=[dict(path=p.relative_to(A).as_posix(),sha256=sha(p)) for p in sorted(A.rglob('*')) if p.is_file() and p.name!='catalog.json']))
print('RBATIS_PAGE_SDK_REVIEWED profiles=4 database_transactions=0',flush=True)
