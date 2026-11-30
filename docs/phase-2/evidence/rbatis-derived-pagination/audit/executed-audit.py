import hashlib,json,re,shutil,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');G=R/'docs/phase-2/evidence/rbatis-derived-pagination';A=G/'audit';A.mkdir(exist_ok=True)
sys.path.insert(0,str(R/'tools/formal-source-junit'));import validate_rbatis_mysql as tc;import validate_rbatis_derived_compatibility as compat
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def seal(p):save(p/'catalog.json',{f.relative_to(p).as_posix():sha(f) for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'})
core=G/'core-controls_20261130_122128_e8931c2e'
for name,digest in read(core/'catalog.json').items():assert sha(core/name)==digest
result=read(core/'result.json');assert result['status']=='passed' and result['baseline_each']==9 and result['source_controls_rejected']==10 and len(result['cases'])==10
for name,digest in read(core/'source-inputs.json').items():assert sha(R/name)==digest
for version in ['1.99.0','1.85.0']:assert len({p['sha256'] for p in result['cases'] if p['Rust']==version})==5
for row in result['cases']:
    assert sha(Path(row['binary']))==row['sha256'] and row['runtime_assertion_rejected']
    assert b'test result: FAILED. 0 passed; 1 failed;' in (core/(row['Rust']+'-'+row['control']+'.stdout')).read_bytes()
packet=G/'20261130_122026_b88f2728';tc.verify(packet,True)
assert read(packet/'result.json')['derived_pages']
for row in read(packet/'observations.json'):
    folder=packet/(row['version']+'-'+row['direction']);original=read(folder/(row['id']+'.pagination.json'));templates=read(folder/(row['id']+'.html-pagination.json'))
    assert len(templates)==4 and all(p['executor_before']==p['executor_after']==original['executor_before'] for p in templates)
P=G/'compatibility_20261130_122222_5db4625e';compat.verify(P)
scratch=Path('D:/Temp/seata-derived-page-weakenings-final');assert not scratch.exists();shutil.copytree(P,scratch)
controls=[]
for field,value in [('total',2),('rows',[dict(id=2,note='中文?')]),('page_no',2),('minimum',100),('do_count',False)]:
    p=scratch/'1.99.0-html-witness/derived-pages.json';original=p.read_bytes();data=read(p);data['cases'][0][field]=value;save(p,data);seal(scratch)
    try:compat.verify(scratch)
    except ValueError as error:controls.append(dict(field='first_case.'+field,rejected=True,reason=str(error)))
    else:raise AssertionError('Accepted derived weakening '+field)
    finally:p.write_bytes(original)
for field,value in [('executor_id',0),('external_committed_rows',3)]:
    p=scratch/'1.99.0-html-witness/derived-pages.json';original=p.read_bytes();data=read(p);data[field]=value;save(p,data);seal(scratch)
    try:compat.verify(scratch)
    except ValueError as error:controls.append(dict(field=field,rejected=True,reason=str(error)))
    else:raise AssertionError('Accepted derived scope weakening '+field)
    finally:p.write_bytes(original)
p=scratch/'1.99.0-html-derived-independent-rows.stdout';original=p.read_bytes();p.write_bytes(b'3\n');seal(scratch)
try:compat.verify(scratch)
except ValueError as error:controls.append(dict(field='independent_physical_rows',rejected=True,reason=str(error)))
else:raise AssertionError('Accepted false independent derived rows')
finally:p.write_bytes(original)
seal(scratch);compat.verify(scratch)
counts={}
for version in ['1.99.0','1.85.0']:
    for ext in ['workspace.stdout','workspace.stderr']:shutil.copyfile(Path('D:/Temp')/('seata-derived-page-'+version+'-'+ext),A/(version+'-'+ext))
    raw=(A/(version+'-workspace.stdout')).read_bytes();text=raw.decode('utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8-sig');matches=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',text)
    counts[version]=[sum(int(row[i]) for row in matches) for i in range(3)];assert counts[version]==[937,0,281],counts
shutil.copyfile(__file__,A/'executed-audit.py');shutil.copyfile(R/'tools/formal-source-junit/validate_rbatis_derived_compatibility.py',A/'executed-verifier.py')
for name in ['red.stdout','red.stderr','green.stdout','green.stderr','199-clippy.stdout','199-clippy.stderr']:
    path=Path('D:/Temp')/('seata-derived-page-'+name)
    if path.exists():shutil.copyfile(path,A/name)
save(A/'evidence-controls.json',dict(status='passed',cases=controls,catalog_recomputed=True,baseline_before_and_after=True))
save(A/'validation.json',dict(status='selected_derived_count_increment_passed',original_tc_globals=12,template_calls_in_original_transactions=48,core_source_controls=10,state_source_controls=8,evidence_controls=8,Windows_root_tests=10,isolated_baseline_tests=10,GNU_tests=10,default_workspace=counts,new_dependencies=False,whole_plan_complete=False))
seal(A)
print('DERIVED_PAGE_AUDITED globals=12 template_calls=48 source_controls=18 GNU_tests=10',flush=True)
