import hashlib,importlib.util,json,re,shutil,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');G=R/'docs/phase-2/evidence/rbatis-native-pagination'
sys.path.insert(0,str(R/'tools/formal-source-junit'));import validate_rbatis_page_sequence as verify_sequence
import validate_rbatis_mysql as verify_tc
P=G/'sequence_20261130_110247_b525a391';A=P/'audit';A.mkdir(exist_ok=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def seal(p):save(p/'catalog.json',{f.relative_to(p).as_posix():sha(f) for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'})
# 旧控制器明确属于构建失败；已有真实运行保留，但不冒充最终八项反例矩阵。
failed=G/'sequence_20261130_110009_4c3eee09'
save(failed/'failure-review.json',dict(status='incomplete_build_evidence',reason='Windows linker LNK1104 opening live_page_sequence.exe; isolated control targets used in final run',compiled_source_controls_complete=False,original_tc_transactions_executed=0))
seal(failed)
seal(P);verify_sequence.verify(P)
scratch=Path('D:/Temp/seata-page-sequence-weakening-mounts');assert not scratch.exists();shutil.copytree(P,scratch)
observations=read(scratch/'observations.json');first_gnu=next(row for row in observations if row['platform']=='GNU/Linux')
changes=[('missing_real_wait','1.99.0-sequence-witness/overlap.json','mysql_waiters',0),
    ('resurrected_first','1.99.0-sequence-witness/overlap.json','first_rejected_after_unlock',False),
    ('lost_original_transaction','1.99.0-sequence-witness/overlap.json','original_transaction_usable',False),
    ('deep_values_not_exercised','1.99.0-sequence-witness/markers.json','deep_unpolled_depth',1)]
controls=[]
for name,relative,key,value in changes:
    path=scratch/relative;original=path.read_bytes();data=read(path);data[key]=value;save(path,data);seal(scratch)
    try:verify_sequence.verify(scratch)
    except ValueError as error:controls.append(dict(control=name,rejected=True,reason=str(error)))
    else:raise AssertionError('Accepted sequence weakening '+name)
    finally:path.write_bytes(original)
for name,mutate in [('wrong_binary',lambda rows:rows[0].update(sha256='0'*64)),('omitted_fault_rejection',lambda rows:next(r for r in rows if r['rejected']).update(rejected=False)),('wrong_gnu_compiler',lambda rows:next(r for r in rows if r['platform']=='GNU/Linux').update(compiler_marker='rustc version 0.0.0 forged'))]:
    path=scratch/'observations.json';original=path.read_bytes();rows=read(path);mutate(rows);save(path,rows);seal(scratch)
    try:verify_sequence.verify(scratch)
    except ValueError as error:controls.append(dict(control=name,rejected=True,reason=str(error)))
    else:raise AssertionError('Accepted sequence weakening '+name)
    finally:path.write_bytes(original)
path=scratch/(first_gnu['label']+'-initial.stdout');original=path.read_bytes();data=read(path);data[0]['HostConfig']['NetworkMode']='none';save(path,data);seal(scratch)
try:verify_sequence.verify(scratch)
except ValueError as error:controls.append(dict(control='wrong_gnu_mysql_network',rejected=True,reason=str(error)))
else:raise AssertionError('Accepted detached GNU network')
finally:path.write_bytes(original)
seal(scratch);verify_sequence.verify(scratch)
verify_tc.verify(G/'20261130_104719_258bfb60',True)
counts={}
for short in ['199','185']:
    for ext in ['tests.stdout','tests.stderr','clippy.stdout','clippy.stderr']:
        path=Path('D:/Temp')/('seata-page-sequence-'+short+'-'+ext);shutil.copyfile(path,A/(short+'-'+ext))
    raw=(A/(short+'-tests.stdout')).read_bytes();text=raw.decode('utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8-sig');matches=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',text)
    counts[short]=[sum(int(row[i]) for row in matches) for i in range(3)];assert counts[short]==[8,0,5],counts
save(A/'evidence-controls.json',dict(status='passed',cases=controls,catalog_recomputed=True,baseline_before_and_after=True))
shutil.copyfile(R/'tools/formal-source-junit/validate_rbatis_page_sequence.py',A/'executed-verifier.py');shutil.copyfile(__file__,A/'executed-audit.py')
save(A/'validation.json',dict(status='passed',Windows_tests=6,isolated_baseline_tests=6,GNU_tests=6,compiled_source_controls_rejected=8,evidence_controls_rejected=8,affected_crate_each=counts,production_Rust_changed=False,new_dependencies=False,prior_original_tc_globals_independently_reverified=12,new_original_tc_globals_executed=0,whole_plan_complete=False))
seal(A);seal(P);verify_sequence.verify(P)
print('PAGE_SEQUENCE_AUDITED native_tests=18 compiled_controls=8 evidence_controls=8',flush=True)
