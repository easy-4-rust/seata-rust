import hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
ROOT=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
OUT=ROOT/'docs/phase-2/evidence/sdk-host-runtime/audit';OUT.mkdir(exist_ok=False)
sys.path.insert(0,str(ROOT/'tools/formal-source-junit'))
from validate_sdk_host_runtime import verify
observations=[]
env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config')
for short,name in [('199','20261130_140620_c382b885'),('185','20261130_140630_cc39600b')]:
    packet=ROOT/'docs/phase-2/evidence/sdk-host-runtime'/name
    observations.append(verify(packet))
    assert Path(json.loads((packet/'sdk-deployment.json').read_bytes())['host']['binary']).exists()
    args=['docker','ps','-a','--filter','label=seata.linux-host='+name,'--format','{{.ID}}']
    check=subprocess.run(args,env=env,capture_output=True,check=True);assert not check.stdout.strip()
    (OUT/(short+'-remaining-containers.json')).write_text(json.dumps(dict(argv=args,exit_code=check.returncode,stdout=check.stdout.decode()),indent=2)+'\n',encoding='utf-8')
    for suffix in ['qualified.stdout','qualified.stderr','validation.stdout','validation.stderr']:
        shutil.copyfile(Path('D:/Temp/seata-sdk-host-runtime-'+short+'-'+suffix),OUT/(short+'-'+suffix))
    for suffix in ['.ps1','-producer.jsonl','-producer.stderr','-sidecar.jsonl','-sidecar.stderr']:
        shutil.copyfile(Path('D:/Temp/seata-sdk-host-runtime-'+short+suffix),OUT/(short+suffix))
control=json.loads(Path('E:/codex-builds/sdk-host-runtime-controls-20261130-1415/result.json').read_bytes())
assert control['baseline_before_after'] and control['relocated_baseline'] and len(control['controls'])==8 and all(c['rejected'] for c in control['controls'])
(OUT/'evidence-controls.json').write_text(json.dumps(control,indent=2)+'\n',encoding='utf-8')
for version in ['1.99.0','1.85.0']:
    for suffix in ['tls.stdout','tls.stderr','sidecar.stdout','sidecar.stderr','combined-clippy.stdout','combined-clippy.stderr']:
        source=Path('D:/Temp/seata-sdk-host-runtime-'+version+'-'+suffix);shutil.copyfile(source,OUT/(version+'-'+suffix))
    assert b'9 passed; 0 failed; 3 ignored' in (OUT/(version+'-tls.stdout')).read_bytes()
    assert b'0 passed; 0 failed; 2 ignored' in (OUT/(version+'-sidecar.stdout')).read_bytes()
    assert b'Finished' in (OUT/(version+'-combined-clippy.stderr')).read_bytes()
for name in ['sdk_host_bundle.py','validate_sdk_host_runtime.py','sdk_host_runtime_evidence_controls.py','validate_linux_rm_host_recovery.py','validate_linux_rm_host_isolation.py']:
    shutil.copyfile(ROOT/'tools/formal-source-junit'/name,OUT/name)
for name in ['seata-sdk-host-runtime-inputs.py','seata-sdk-host-runtime-attach-windows.py']:
    shutil.copyfile(Path('D:/Temp')/name,OUT/name)
shutil.copyfile(Path(__file__),OUT/'delivery-audit.py')
result=dict(status='passed',source_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip(),
    runs=observations,globals=4,actual_denied_permissions=100,evidence_controls_rejected=8,
    native_tls_tests_each=9,native_ignored_each=5,normal_packaged_host=True,production_rust_changed=False,
    new_dependencies=False,full_workspace_rerun=False,whole_plan_complete=False)
(OUT/'validation.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
members={p.relative_to(OUT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.rglob('*') if p.is_file() and p.name!='catalog.json'}
(OUT/'catalog.json').write_text(json.dumps(members,indent=2)+'\n',encoding='utf-8')
print('SDK_HOST_RUNTIME_AUDIT_PASSED',result['source_commit'])
