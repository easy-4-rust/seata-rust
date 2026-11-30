import hashlib,json,shutil,subprocess
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
G=R/'docs/phase-2/evidence/mysql-metadata-peer-close';A=G/'audit'
def load(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
components=load(A/'component-validation.json');assert components['actual_native_cases']==16
assert load(A/'sustained-negative-controls.json')['rejected']==8
assert len(load(A/'negative-controls.json'))==8
assert load(A/'sustained-validation.json')['actual_global_transactions']==4096
assert load(A/'linux-regression.json')['globals']==4
assert load(A/'external-profile-matrix.json')['cases']==12
assert len(load(A/'unknown-pool-regression.json')['cases'])==4
qualified={Path(c['path']).name for c in components['cases']}
history=[dict(packet=p.name,status='prototype_or_failed_fixture_not_current_qualification') for p in sorted(G.iterdir()) if p.is_dir() and p.name!='audit' and p.name not in qualified]
history += [dict(packet='../at-concurrent-load/java_20261130_081215_41fc74c5',status='metadata_only_candidate_failed_actual_10048'),dict(packet='../at-concurrent-load/java_20261130_081215_26d14744',status='explicitly_interrupted_for_fixture_lint_not_a_product_failure')]
history += [dict(packet='../linux-rm-host-logging/'+leaf,status='runtime_passed_but_complete_source_inventory_failed_not_qualified') for leaf in ['20261130_085306_27bf0f70','20261130_085306_faa6bebe']]
save(A/'delivery.json',dict(status='selected_increment_verified',baseline='1dffb0978c6a7356002bc5f9059ccd5edca0b2d3',
 qualified_component_packets=sorted(qualified),historical_packets=history,
 native_component_cases=16,sustained_original_tc_globals=4096,default_original_tc_globals=208,
 original_commit_ack_loss_cases=4,linux_tls_recovery_globals=4,external_consumer_profiles=12,
 component_negative_controls=8,sustained_negative_controls=8,default_negative_controls=120,
 library_each=dict(passed=73,ignored=7),normal_host_each=dict(passed=10,ignored=2),
 production_capacity_certified=False,whole_plan_complete=False,
 remaining=['long-term capacity','independent hosts/systemd','log rotation and collection','complete writer admission','complete WP05-WP07','Phase5-Phase7']))
shutil.copyfile(__file__,A/'executed-seal.py')
save(A/'catalog.json',{f.relative_to(A).as_posix():sha(f) for f in sorted(A.rglob('*')) if f.is_file() and f.name!='catalog.json'})
print('INCREMENT_SEALED',sha(A/'catalog.json'))
