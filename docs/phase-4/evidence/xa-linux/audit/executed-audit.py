from pathlib import Path
import json,hashlib,re,shutil,subprocess,os
root=Path.cwd();base=root/'docs/phase-4/evidence/xa-linux';audit=base/'audit';audit.mkdir(exist_ok=True)
prep=Path('E:/codex-builds/linux-xa-preparation-20261130')
for name in ['red','qualified','validation','diagnostic-validation','diagnostic-validation2','diagnostic-validation3','qualified-final','final-validation','qualified-protocol','protocol-validation','protocol-controls','evidence-controls','windows-reference','windows-validation','native-199','native-185','green-199-clippy','green-185-clippy']:
 for suffix in ['stdout','stderr']:
  p=prep/(name+'.'+suffix)
  if p.exists():shutil.copyfile(p,audit/p.name)
for short in ['199','185']:
 for suffix in ['jsonl','stderr','ps1']:
  p=prep/(f'green-{short}.'+suffix)
  if p.exists():shutil.copyfile(p,audit/p.name)
 shutil.copyfile(Path(f'D:/Temp/linux-xa-native-{short}.ps1'),audit/f'native-{short}.ps1')
 s=(prep/f'native-{short}.stdout').read_text();rows=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored',s)
 assert [sum(int(r[i]) for r in rows) for i in range(3)]==[5,0,0]
 assert 'Finished `dev` profile' in (prep/f'native-{short}.stderr').read_text()
 assert 'Finished `dev` profile' in (prep/f'green-{short}-clippy.stderr').read_text()
shutil.copyfile('E:/codex-builds/linux-xa-controls-20261130-1508/result.json',audit/'evidence-controls.json')
for name in ['validate_linux_xa_environment.py','linux_xa_evidence_controls.py']:
 shutil.copyfile(root/'tools/formal-source-junit'/name,audit/name)
env=os.environ|{'DOCKER_CONFIG':'D:/Temp/seata-docker-config'};cleanup=[]
for owner in ['20261130_145506_a8dc8444','20261130_145742_9a89c74c','20261130_150117_9b133674','20261130_150709_c27648cc']:
 cmd=['docker','ps','-aq','--filter','label=seata.xa-linux.owner='+owner]
 r=subprocess.run(cmd,env=env,capture_output=True,check=True);assert not r.stdout.strip();cleanup.append(dict(owner=owner,command=cmd,stdout=r.stdout.decode(),exit_code=r.returncode))
windows=root/'docs/phase-4/evidence/xa-managed/java_20261130_145827_d1a39488'
commands=json.loads((windows/'commands.json').read_bytes());create=next(r for r in commands if r['label']=='create');owner=next(v for v in create['argv'] if v.startswith('seata.xa.owner='))
cmd=['docker','ps','-aq','--filter','label='+owner];r=subprocess.run(cmd,env=env,capture_output=True,check=True);assert not r.stdout.strip();cleanup.append(dict(owner=owner,command=cmd,stdout=r.stdout.decode(),exit_code=r.returncode))
for packet in ['20261130_145506_a8dc8444','20261130_145742_9a89c74c','20261130_150117_9b133674','20261130_150709_c27648cc']:
 out=base/packet
 for name,digest in json.loads((out/'catalog.json').read_bytes()).items():assert hashlib.sha256((out/name).read_bytes()).hexdigest()==digest,(packet,name)
ledger=dict(specification='docs/phase-4/linux-xa-original-tc-contract.md',status='GNU_LINUX_ORIGINAL_TC_XA_NORMAL_COMMIT_ROLLBACK_VERIFIED',
 Rust_versions=['1.99','1.85'],qualified_GNU_globals=4,Windows_reference_globals=4,production_Rust_changed=False,
 test_only_platform_path_and_prepared_handshake=True,default_features_and_migrations_changed=False,
 source_controls_added=0,semantic_evidence_controls_rejected=14,xa_component_tests_per_version=5,
 Windows_mysql_XA_all_targets_strict=True,GNU_live_xa_java_target_strict=True,full_workspace_rerun=False,
 qualified_packet='docs/phase-4/evidence/xa-linux/20261130_150709_c27648cc',
 Windows_reference='docs/phase-4/evidence/xa-managed/java_20261130_145827_d1a39488',
 diagnostics={'old_GNU_path_rejected':'20261130_145506_a8dc8444','pilot_not_final_qualification':['20261130_145742_9a89c74c','20261130_150117_9b133674'],
 'verifier_representation_corrections':['TC database branch_type is XA, wire type is 3','optional wire/journal empty lengths are zero','natural same-branch callback retries are correlated individually'],
 'diagnostic_verifier_identity_skip_was_not_acceptance':True},
 owned_containers=cleanup,whole_plan_complete=False,remaining=['Linux XA fault/crash and database restart','TLS and least privilege','production topology and whole Phase 4','AT gates and later phases'])
(root/'docs/phase-4/linux-xa-original-tc.json').write_text(json.dumps(ledger,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
(audit/'validation.json').write_text(json.dumps(ledger,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
(audit/'catalog.json').write_text(json.dumps({p.relative_to(audit).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in audit.rglob('*') if p.is_file() and p.name!='catalog.json'},indent=2)+'\n',encoding='utf-8')
print('All packet digests, actual test totals, four strict completions and exact-owner cleanup verified')
