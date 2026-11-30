import hashlib,json,shutil,subprocess
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');A=R/'docs/phase-2/evidence/linux-host-log-rotation/audit'
def load(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def read(p):return p.read_text(encoding='utf-16' if p.read_bytes().startswith(b'\xff\xfe') else 'utf-8-sig')
checks=load(A/'validation.json');negatives=load(A/'negative-controls.json')
assert checks['status']=='passed' and checks['normal_host_globals']==4 and checks['native_filesystem_tests']==16
assert negatives['baseline_copy_passed'] and negatives['rejected']==8
assert all(r['rejected'] and r['recomputed_catalog'] for r in negatives['cases'])
for version in ['1.99.0','1.85.0']:
 for ext in ['stdout','stderr']:
  name='seata-rotation-'+version+'-default-check.'+ext;shutil.copyfile(Path('D:/Temp')/name,A/name)
 assert 'Finished' in read(A/('seata-rotation-'+version+'-default-check.stderr'))
for name in ['seata-rotation-default-checks.ps1','seata-rotation-negatives.stdout','seata-rotation-negatives.stderr']:
 shutil.copyfile(Path('D:/Temp')/name,A/name)
for path in ['Cargo.toml','Cargo.lock']:
 assert subprocess.check_output(['git','show','80ada0946bd7311369aa38bda93b76b1edc41d71:'+path],cwd=R)==(R/path).read_bytes()
rows=[r for profile in checks['profiles'] for r in profile['actual_rotation'].values()]
save(A/'delivery.json',dict(status='selected_increment_verified',baseline='80ada0946bd7311369aa38bda93b76b1edc41d71',
    original_tc_globals=4,native_linux_filesystem_tests=16,
    windows_each=dict(observability_passed=60,observability_ignored=5,host_passed=11,host_ignored=2),
    successor_host_original_segments=sum(r['original_segments'] for r in rows),successor_host_original_records=sum(r['records'] for r in rows),
    each_successor_retained_segments=3,evidence_weakenings_rejected=8,observer_local_tests=3,
    cargo_manifest_and_lock_unchanged=True,default_feature_checks_both_passed=True,
    source_format_check_passed=True,whole_plan_complete=False,production_capacity_certified=False,
    remaining=['remote collection acknowledgement','cross-restart directory retention','system quota','systemd','long-term capacity','complete WP05-WP07','Phase5-Phase7']))
shutil.copyfile(__file__,A/'executed-seal.py')
save(A/'catalog.json',{p.relative_to(A).as_posix():sha(p) for p in sorted(A.rglob('*')) if p.is_file() and p.name!='catalog.json'})
print('ROTATION_INCREMENT_SEALED',sha(A/'catalog.json'))
