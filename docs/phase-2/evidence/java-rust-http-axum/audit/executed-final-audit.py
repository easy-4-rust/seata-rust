import hashlib,importlib.util,json,sys,shutil,subprocess,zipfile
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_java_rust_http_global as verifier
G=R/'docs/phase-2/evidence/java-rust-http-axum';A=G/'audit'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def seal(p):
    save(p/'catalog.json',{'members':[dict(path=f.relative_to(p).as_posix(),sha256=sha(f)) for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json']})
sdk=G/'sdk_20261130_102122_4155a350'; result=read(sdk/'result.json')
for name,digest in read(sdk/'catalog.json').items():assert sha(sdk/name)==digest,name
assert result['status']=='passed' and len(result['observations'])==4 and result['database_transactions_executed']==0
commands=read(sdk/'commands.json'); assert len(commands)==17 and all(c['exit_code']==0 for c in commands)
repro=read(sdk/'reproducibility.json');assert sha(sdk/'sdk-bundle.zip')==repro['sha256']
assert (Path(repro['first'])/'sdk-bundle.zip').read_bytes()==(Path(repro['second'])/'sdk-bundle.zip').read_bytes()==(sdk/'sdk-bundle.zip').read_bytes()
spec=importlib.util.spec_from_file_location('exporter',R/'tools/export_sdk.py');exp=importlib.util.module_from_spec(spec);spec.loader.exec_module(exp)
descriptor=exp.verify(Path(repro['first']));assert descriptor['source_commit']==result['source_commit']
with zipfile.ZipFile(sdk/'sdk-bundle.zip') as archive:
    for member in descriptor['members']:assert hashlib.sha256(archive.read(member['path'])).hexdigest()==member['sha256']
for version in ['1.99.0','1.85.0']:
    for profile in ['default','axum']:
        label=version+'-'+profile
        output=(sdk/(label+'-run.stdout')).read_bytes();assert b'SDK_CONSUMER_CONTEXT_AND_ORM_OK' in output
        assert (b'SDK_CONSUMER_AXUM_HEADERS_OK' in output)==(profile=='axum')
        tree=(sdk/(label+'-tree.stdout')).read_bytes();assert (b'axum v0.8.9' in tree)==(profile=='axum')
        metadata=read(sdk/(label+'-metadata.stdout')); assert Path(metadata['workspace_root'])==Path(repro['relocated'])/'app'
        command=next(c for c in commands if c['label']==label+'-metadata'); assert '--filter-platform' in command['argv']
        if profile=='axum':
            package,=[p for p in metadata['packages'] if p['name']=='seata-axum'];assert Path(package['manifest_path'])==Path(repro['relocated'])/'sdk/crates/seata_axum/Cargo.toml'
save(A/'sdk-independent-review.json',dict(status='passed',source_commit=result['source_commit'],profiles=4,database_transactions=0,reproducible_zip=True,metadata_target='x86_64-pc-windows-msvc',sealed_bundle_verified=True))
original=G/'20261130_100350_5dd4435a';scratch=Path('D:/Temp/seata-axum-evidence-controls-final');assert not scratch.exists();shutil.copytree(original,scratch)
verifier.verify(scratch)
row=read(scratch/'observations.json')[0];folder=scratch/(row['version']+'-'+row['shape']+'-'+row['mode'])
cases=[('participant-role','axum-request.json','role','Launcher'),('wrong-xid','axum-request.json','xid','forged'),('duplicate-forward','axum-request.json','outbound_xid_values',2),('inherited-deadline','axum-request.json','deadline_known',True),('wrong-native-pid','axum-ready.json','pid',0),('outer-leak','axum-outer.json','after','forged'),('native-artifact-sha','axum-command.json','sha256','0'*64),('replayed-request','axum-stopped.json','requests',2)]
observations=[]
for label,name,key,value in cases:
    target=folder/name;raw=target.read_bytes();mutant=read(target);mutant[key]=value;save(target,mutant);seal(scratch)
    try:verifier.verify(scratch)
    except (AssertionError,ValueError) as error:
        observations.append(dict(control=label,file=target.relative_to(scratch).as_posix(),key=key,value=value,rejected=True,reason=str(error)))
    else:raise AssertionError('accepted evidence control '+label)
    finally:target.write_bytes(raw)
seal(scratch);verifier.verify(scratch)
save(A/'evidence-controls.json',dict(status='passed',controls=observations,baseline_before_and_after=True,hash_catalog_recomputed=True))
shutil.copyfile(__file__,A/'executed-final-audit.py')
seal(A)
print('AXUM_SDK_AND_EVIDENCE_CONTROLS_VERIFIED profiles=4 rejected=8',flush=True)
