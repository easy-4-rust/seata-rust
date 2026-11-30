import hashlib,json,re,shutil,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');G=R/'docs/phase-2/evidence/rbatis-html-pagination';A=G/'audit';A.mkdir(exist_ok=True)
sys.path.insert(0,str(R/'tools/formal-source-junit'));import validate_rbatis_mysql as tc;import validate_rbatis_html_compatibility as compat
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def seal(p):save(p/'catalog.json',{f.relative_to(p).as_posix():sha(f) for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'})
def catalog(p):
    for name,digest in read(p/'catalog.json').items():assert sha(p/name)==digest,name
core=G/'core-controls_20261130_113437_ef64a44a';catalog(core);result=read(core/'result.json');assert result['status']=='passed' and result['baseline_each']==7 and result['source_controls_rejected']==8
for name,digest in read(core/'source-inputs.json').items():assert sha(R/name)==digest
for row in result['cases']:
    assert row['runtime_assertion_rejected'] and sha(Path(row['binary']))==row['sha256']
    label=row['Rust']+'-'+row['control'];output=(core/(label+'.stdout')).read_bytes();assert b'test result: FAILED. 0 passed; 1 failed;' in output
assert len(result['cases'])==8 and sum(c['exit_code']==101 for c in read(core/'commands.json'))==8
red=G/'red_20261130_112016_b4d33272';catalog(red);assert len(read(red/'result.json')['observations'])==2
for row in read(red/'result.json')['observations']:
    short='199' if row['Rust']=='1.99.0' else '185';assert row['native_exit_code']==101 and sha(Path(row['executable']))==row['sha256']
    assert b'native manual_html pagination must use the original AT transaction' in (red/(short+'-native.stderr')).read_bytes()
for name,reason in [('red_20261130_111722_8ecda055','First native manual HTML rejection reproduced; CLI observation used its default character set and lost Chinese display. Corrected CLI uses utf8mb4; final dual red run retained separately.'),('green_20261130_112344_be4d8aca','First auto/manual HTML cases passed, but the initial Python fixture placed its false branch under the true branch and generated empty SQL. Corrected template follows upstream explicit do_count branches.')]:
    folder=G/name;save(folder/'failure-review.json',dict(status='preserved_incomplete_fixture',reason=reason,counted_as_pass=False));seal(folder)
green=G/'green_20261130_112939_b86a6d5b';catalog(green);assert read(green/'result.json')['status']=='selected_template_cases_passed'
for row in read(green/'result.json')['observations']:
    short='199' if row['Rust']=='1.99.0' else '185';assert row['native_exit_code']==0 and sha(Path(row['executable']))==row['sha256']
    report=read(green/short/'html-pages.json');assert len(report['cases'])==15 and report['literal_predicate_total']==1 and report['count_column_rejected'] and report['external_committed_rows']==4
    assert (green/(short+'-independent-rows.stdout')).read_bytes().endswith(b'4\texternal\n')
packet=G/'20261130_113220_eee5fa1c';tc.verify(packet,True)
for observation in read(packet/'observations.json'):
    label=observation['version']+'-'+observation['direction'];case=observation['id'];original=read(packet/label/(case+'.pagination.json'))
    templates=read(packet/label/(case+'.html-pagination.json'));assert all(p['executor_before']==p['executor_after']==original['executor_before'] for p in templates)
P=G/'compatibility_20261130_113855_11cd48e9';compat.verify(P)
scratch=Path('D:/Temp/seata-html-page-weakenings');assert not scratch.exists();shutil.copytree(P,scratch)
controls=[]
for field,value in [('executor_id',0),('literal_predicate_total',3),('count_column_rejected',False),('external_committed_rows',3)]:
    path=scratch/'1.99.0-html-witness/html-pages.json';original=path.read_bytes();data=read(path);data[field]=value;save(path,data);seal(scratch)
    try:compat.verify(scratch)
    except ValueError as error:controls.append(dict(field=field,rejected=True,reason=str(error)))
    else:raise AssertionError('Accepted HTML weakening '+field)
    finally:path.write_bytes(original)
for field,value in [('total',0),('rows',[dict(id=2,note='中文?')]),('minimum',100),('do_count',False)]:
    path=scratch/'1.99.0-html-witness/html-pages.json';original=path.read_bytes();data=read(path);data['cases'][0][field]=value;save(path,data);seal(scratch)
    try:compat.verify(scratch)
    except ValueError as error:controls.append(dict(field='first_case.'+field,rejected=True,reason=str(error)))
    else:raise AssertionError('Accepted HTML case weakening '+field)
    finally:path.write_bytes(original)
seal(scratch);compat.verify(scratch)
counts={}
for version in ['1.99.0','1.85.0']:
    for ext in ['workspace.stdout','workspace.stderr']:shutil.copyfile(Path('D:/Temp')/('seata-html-page-'+version+'-'+ext),A/(version+'-'+ext))
    raw=(A/(version+'-workspace.stdout')).read_bytes();text=raw.decode('utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8-sig');matches=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',text)
    counts[version]=[sum(int(row[i]) for row in matches) for i in range(3)];assert counts[version]==[935,0,280],counts
for short in ['199','185']:
    for ext in ['clippy.stdout','clippy.stderr']:shutil.copyfile(Path('D:/Temp')/('seata-html-page-'+short+'-'+ext),A/(short+'-'+ext))
shutil.copyfile(R/'tools/formal-source-junit/validate_rbatis_html_compatibility.py',A/'executed-compatibility-verifier.py');shutil.copyfile(__file__,A/'executed-audit.py')
save(A/'evidence-controls.json',dict(status='passed',cases=controls,catalog_recomputed=True,baseline_before_and_after=True))
save(A/'validation.json',dict(status='selected_HTML_template_increment_passed',actual_original_tc_globals=12,template_calls_in_original_uncommitted_transactions=36,core_compiled_controls_rejected=8,sequence_compiled_controls_rejected=8,evidence_controls_rejected=8,Windows_root_tests=8,isolated_baseline_tests=8,GNU_tests=8,default_workspace_each=counts,new_dependencies=False,whole_plan_complete=False))
seal(A)
print('HTML_PAGE_INCREMENT_AUDITED tc_globals=12 template_calls=36 compiled_controls=16 GNU_tests=8',flush=True)
