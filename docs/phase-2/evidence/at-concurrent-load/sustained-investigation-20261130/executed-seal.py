import hashlib,json,shutil,subprocess,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_at_concurrent as v
P=R/'docs/phase-2/evidence/at-concurrent-load';A=P/'sustained-investigation-20261130'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
new=P/'java_20261130_075049_af6dbcbf';rows=json.loads((new/'source-inputs.json').read_bytes())
required=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','--','Cargo.toml','Cargo.lock','crates','third_party'],cwd=R).decode().splitlines()
assert set(required).issubset({r['path'] for r in rows})
for leaf in ['java_20261130_073148_da32d7bf','java_20261130_075049_af6dbcbf']:
 p=P/leaf;measure=v.verify(p,sha(p/'catalog.json'))
 for version in ['1.99','1.85']:
  for c in json.loads((p/'result.json').read_bytes())['concurrency_levels']:
   x=json.loads((p/(version+'-c'+str(c))/'client-command.json').read_bytes())
   assert sha(Path(x['path']))==x['sha256']
   assert Path(x['path']).read_bytes().startswith(b'MZ')
 print(leaf,'validated',sum(x['transactions'] for x in measure),flush=True)
for name in ['seata-soak-default-validation.json','seata-soak-input-validation.json','seata-soak-retain-failures.py']:
 shutil.copyfile(Path('D:/Temp')/name,A/name)
for version in ['1.99','1.85']:
 observed=subprocess.check_output(['rustc','+'+version+'.0','--version','--verbose'],cwd=R)
 assert observed.startswith(('rustc '+version+'.0 ').encode())
 (A/(version+'-compiler-observed-after-build.stdout')).write_bytes(observed)
for name in ['validate_at_concurrent.py','validate_at_sustained.py','at_concurrent_java.py','at_load_process_observer.py']:
 shutil.copyfile(R/'tools/formal-source-junit'/name,A/name)
save(A/'checks.json',dict(status='SUSTAINED_ACCEPTANCE_FAILED',default_original_tc_transactions=208,
 input_inventory_regression_transactions=16,default_evidence_weakenings_rejected=120,input_evidence_weakenings_rejected=40,
 mysql_library_each_passed=73,mysql_library_each_ignored=7,strict_load_target_clippy_versions=2,
 original_proxy_tests=12,budget_boundary_tests=3,complete_product_dependency_inventory=len(required),
 sustained_profile_passed=False,production_fix_implemented=False,whole_plan_complete=False))
shutil.copyfile(Path(__file__),A/'executed-seal.py')
save(A/'catalog.json',[dict(path=f.relative_to(A).as_posix(),sha256=sha(f)) for f in sorted(A.rglob('*')) if f.is_file() and f.name!='catalog.json'])
print('sealed checks and complete dependency-input regression',flush=True)
