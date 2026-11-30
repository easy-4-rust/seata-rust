from pathlib import Path
import json,hashlib,shutil,re,subprocess,os,zipfile
root=Path.cwd();base=root/'docs/phase-4/evidence/xa-linux-callback-faults';audit=base/'audit';audit.mkdir(exist_ok=True)
labels=['qualified','heartbeat','heartbeat-qualified','diagnostic','final-validation','windows-reference','windows-validation','proxy-tests','heartbeat-parser','old-parser','common-controls','specific-controls','native-199','native-185','build-199','build-185']
for label in labels:
 for suffix in ['stdout','stderr']:
  p=Path('D:/Temp')/('linux-xa-faults-'+label+'.'+suffix)
  if p.exists():shutil.copyfile(p,audit/p.name)
for name,work in [('common','E:/codex-builds/linux-xa-callback-common-controls-20261130-1531'),('fault','E:/codex-builds/linux-xa-callback-fault-controls-20261130-1531')]:
 value=json.loads((Path(work)/'result.json').read_bytes());assert value['status']=='passed' and value['baseline_before_after'] and len(value['controls'])==14
 shutil.copyfile(Path(work)/'result.json',audit/(name+'-controls.json'))
for short in ['199','185']:
 for suffix in ['jsonl','stderr','ps1']:
  p=Path('E:/codex-builds/linux-xa-preparation-20261130')/('green-'+short+'.'+suffix)
  shutil.copyfile(p,audit/p.name)
 shutil.copyfile(Path('D:/Temp/linux-xa-native-'+short+'.ps1'),audit/('native-'+short+'.ps1'))
 text=(audit/('linux-xa-faults-native-'+short+'.stdout')).read_text();rows=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored',text)
 assert [sum(int(r[i]) for r in rows) for i in range(3)]==[5,0,0]
 assert 'Finished `dev` profile' in (audit/('linux-xa-faults-native-'+short+'.stderr')).read_text()
 assert 'Finished `dev` profile' in (audit/('linux-xa-faults-build-'+short+'.stderr')).read_text()
for name in ['validate_xa_java_faults.py','test_xa_fault_heartbeat_parser.py','linux_xa_evidence_controls.py','linux_xa_callback_fault_controls.py','validate_linux_xa_environment.py']:
 shutil.copyfile(root/'tools/formal-source-junit'/name,audit/name)
baseline=Path('D:/codex-builds/xa-heartbeat-parser-baseline-20261130')
shutil.copyfile(baseline/'validate_xa_java_faults.py',audit/'original-validate_xa_java_faults.py')
shutil.copyfile(baseline/'test_xa_fault_heartbeat_parser.py',audit/'original-parser-test.py')
assert (audit/'original-validate_xa_java_faults.py').read_bytes()==subprocess.check_output(['git','show','HEAD:tools/formal-source-junit/validate_xa_java_faults.py'])
post={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/'tools').rglob('*.py') if p.is_file()}
with zipfile.ZipFile(audit/'post-review-python-source.zip','w',compression=zipfile.ZIP_DEFLATED) as archive:
 for name in post:archive.writestr(name,(root/name).read_bytes())
(audit/'post-review-source-inputs.json').write_text(json.dumps(post,indent=2)+'\n',encoding='utf-8')
packet=base/'20261130_152906_b2ec64da';result=json.loads((packet/'result.json').read_bytes());assert result['globals']==12
metrics=[]
for version in ['1.99','1.85']:
 for mode in ['duplicate','reconnect']:
  for direction in ['commit','rollback']:
   case=packet/(version+'-'+mode+'-'+direction);proof=json.loads((case/'observations/proof/original-java-xa-fault.json').read_bytes())
   roles={role:[json.loads(line) for line in (case/(role+'-frames.jsonl')).read_bytes().splitlines()] for role in ['RM','TM']}
   heartbeats={role:[dict(connection=r['connection'],kind=r['request_type']) for r in rows if r['event']=='frame' and r['kind'] is None] for role,rows in roles.items()}
   assert all({r['kind'] for r in rows}=={3,4} for rows in heartbeats.values())
   if mode=='reconnect':assert proof['initial_global_status'] is None and any(r['connection']>1 for r in heartbeats['RM'])
   metrics.append(dict(case=case.name,initial_global_status=proof['initial_global_status'],heartbeats=heartbeats))
(audit/'native-heartbeat-observations.json').write_text(json.dumps(metrics,indent=2)+'\n',encoding='utf-8')
env=os.environ|{'DOCKER_CONFIG':'D:/Temp/seata-docker-config'};cleanup=[]
for owner in ['20261130_151802_a8a0b7e5','20261130_152500_ca2945f2','20261130_152906_b2ec64da']:
 cmd=['docker','ps','-aq','--filter','label=seata.xa-linux.owner='+owner];r=subprocess.run(cmd,env=env,capture_output=True,check=True);assert not r.stdout.strip();cleanup.append(dict(owner=owner,command=cmd,exit_code=r.returncode,stdout=r.stdout.decode()))
windows=root/'docs/phase-4/evidence/xa-managed/java-fault_20261130_152731_541772ad'
commands=json.loads((windows/'commands.json').read_bytes());create=next(r for r in commands if r['label']=='create');owner=next(v for v in create['argv'] if v.startswith('seata.xa.owner='));cmd=['docker','ps','-aq','--filter','label='+owner];r=subprocess.run(cmd,env=env,capture_output=True,check=True);assert not r.stdout.strip();cleanup.append(dict(owner=owner,command=cmd,exit_code=r.returncode,stdout=r.stdout.decode()))
failed=base/'20261130_151802_a8a0b7e5'
(failed/'diagnostic-catalog.json').write_text(json.dumps({p.relative_to(failed).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in failed.rglob('*') if p.is_file() and p.name!='diagnostic-catalog.json'},indent=2)+'\n',encoding='utf-8')
ledger=dict(specification='docs/phase-4/linux-xa-callback-faults-contract.md',status='GNU_LINUX_ORIGINAL_TC_XA_CALLBACK_DUPLICATE_AND_TERMINAL_LOSS_VERIFIED',
 Rust_versions=['1.99','1.85'],modes=['normal','duplicate','reconnect'],GNU_globals=12,GNU_fault_globals=8,Windows_reference_fault_globals=8,
 GNU_initial_global_status_unobserved_reconnect_cases=4,typed_TM_error_not_recorded_by_this_fixture=True,semantic_evidence_controls_rejected=28,original_observer_tests=12,heartbeat_parser_tests=4,
 original_parser_valid_heartbeat_rejected=1,xa_component_tests_per_version=5,Windows_xa_all_targets_strict=True,GNU_live_xa_java_target_strict=True,
 production_Rust_changed=False,test_only_opt_in_native_heartbeat=dict(writer_idle_ms=3000,reader_idle_ms=60000),
 full_workspace_rerun=False,new_dependencies_or_migrations=0,whole_plan_complete=False,
 qualified_packet='docs/phase-4/evidence/xa-linux-callback-faults/20261130_152906_b2ec64da',
 Windows_reference='docs/phase-4/evidence/xa-managed/java-fault_20261130_152731_541772ad',
 diagnostics=dict(original_no_heartbeat_failure='20261130_151802_a8a0b7e5',short_duplicate_coverage_not_qualified='20261130_152500_ca2945f2',diagnostic_source_or_coverage_skips_were_not_acceptance=True),
 owned_container_cleanup=cleanup,remaining=['Linux XA process/database crash','TLS/permissions/production topology','whole Phase 4','AT and later phases'])
(root/'docs/phase-4/linux-xa-callback-faults.json').write_text(json.dumps(ledger,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
(audit/'validation.json').write_text(json.dumps(ledger,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('Twenty real globals, heartbeat observations, 28 controls, original-parser baseline, targeted checks and owner cleanup audited')
