import hashlib,json,re,shutil,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_rbatis_mysql as validator
G=R/'docs/phase-2/evidence/rbatis-native-pagination';A=G/'audit';A.mkdir(exist_ok=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_bytes())
def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def seal(p):save(p/'catalog.json',dict(members=[dict(path=f.relative_to(p).as_posix(),sha256=sha(f)) for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json']))
for name,reason in [('green_20261130_103902_71bca0ea','Core strict recognizer rejected plugin comma pagination; no completed pagination claim'),('20261130_104512_7c6632d9','Strict Clippy rejected nonminimal boolean before MySQL/TC fixture creation')]:
    p=G/name;save(p/'failure-review.json',dict(status='preserved_failure',reason=reason,counted_as_pass=False));seal(p)
red=G/'red_20261130_103418_e26912d9';need=load(red/'result.json');assert need['status']=='expected_failure_reproduced'
green=G/'green_20261130_104747_201b093a';result=load(green/'result.json');assert result['status']=='selected_component_cases_passed'
for packet,expected,marker in [(red,101,b'PageIntercept not found'),(green,0,b'1 passed; 0 failed')]:
    catalog=load(packet/'catalog.json');members=catalog.get('members') if isinstance(catalog,dict) and 'members' in catalog else [dict(path=n,sha256=d) for n,d in catalog.items()]
    for m in members:assert sha(packet/m['path'])==m['sha256']
    for observation in load(packet/'result.json')['observations']:
        assert observation['native_exit_code']==expected and sha(Path(observation['executable']))==observation['sha256']
        short='199' if observation['Rust']=='1.99.0' else '185'
        assert marker in (packet/(short+'-native.stdout')).read_bytes()+(packet/(short+'-native.stderr')).read_bytes()
counts={}
for version in ['1.99.0','1.85.0']:
    for ext in ['workspace.stdout','workspace.stderr']:
        f=Path('D:/Temp/seata-rbatis-page-'+version+'-'+ext);shutil.copyfile(f,A/(version+'-'+ext))
    raw=(A/(version+'-workspace.stdout')).read_bytes();text=raw.decode('utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8-sig')
    rows=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',text);counts[version]=[sum(int(r[i]) for r in rows) for i in range(3)]
    assert counts[version]==[928,0,277],counts
for short in ['199','185']:
    for ext in ['clippy.stdout','clippy.stderr']:
        shutil.copyfile(Path('D:/Temp/seata-rbatis-page-'+short+'-'+ext),A/(short+'-'+ext))
packet=G/'20261130_104719_258bfb60';validator.verify(packet,True)
scratch=Path('D:/Temp/seata-rbatis-page-evidence-controls');assert not scratch.exists();shutil.copytree(packet,scratch)
path=scratch/'1.99-commit/entity_insert.pagination.json';original=path.read_bytes();cases=[]
for key,value in [('total',0),('ids',[999]),('executor_after',-1),('page_size',2)]:
    data=json.loads(original);data[key]=value;save(path,data);seal(scratch)
    try:validator.verify(scratch,True)
    except (ValueError,AssertionError) as error:cases.append(dict(key=key,value=value,rejected=True,reason=str(error)))
    else:raise AssertionError('Accepted page evidence weakening '+key)
    finally:path.write_bytes(original)
seal(scratch);validator.verify(scratch,True)
save(A/'validation.json',dict(status='selected_pagination_increment_passed',tc_globals=12,Rust_versions=['1.99.0','1.85.0'],component_runs=2,workspace=counts,evidence_controls=cases,whole_plan_complete=False,remaining=['deterministic overlapping page calls','compiled source controls','relocated SDK native page type','GNU runtime pagination','full HTML/template/plugin support']))
shutil.copyfile(__file__,A/'executed-audit.py');seal(A)
print('RBATIS_NATIVE_PAGE_AUDITED globals=12 evidence_controls=4',flush=True)
