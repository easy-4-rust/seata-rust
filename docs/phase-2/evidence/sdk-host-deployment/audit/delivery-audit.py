import hashlib,json,shutil,subprocess,sys
from pathlib import Path
ROOT=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
OUT=ROOT/'docs/phase-2/evidence/sdk-host-deployment/audit';OUT.mkdir(exist_ok=False)
packet=ROOT/'docs/phase-2/evidence/sdk-host-deployment/20261130_134303_02d02a04'
sys.path.insert(0,str(ROOT/'tools/formal-source-junit'))
from validate_host_deployment_sdk import verify
result=verify(packet)
tests=Path('D:/Temp/seata-host-bundle-final-tests.stderr').read_text(encoding='utf-8-sig')
assert 'Ran 17 tests' in tests and tests.rstrip().endswith('OK')
assert 'FAILED (errors=4)' in Path('D:/Temp/seata-host-bundle-red.stderr').read_text(encoding='utf-8-sig')
assert 'FAILED (failures=1)' in Path('D:/Temp/seata-host-bundle-partial-red.stderr').read_text(encoding='utf-8-sig')
assert 'FAILED (failures=2)' in Path('D:/Temp/seata-host-bundle-drift-red.stderr').read_text(encoding='utf-8-sig')
assert Path('D:/Temp/seata-host-bundle-standalone.stdout').read_bytes().startswith(b'SDK_BUNDLE_VERIFIED ')
for name in ['red.stdout','red.stderr','partial-red.stdout','partial-red.stderr','drift-red.stdout','drift-red.stderr',
    'final-tests.stdout','final-tests.stderr','independent.stdout','independent.stderr','standalone.stdout','standalone.stderr',
    'qualification.stdout','qualification.stderr']:
    shutil.copyfile(Path('D:/Temp/seata-host-bundle-'+name),OUT/name)
for name in ['tools/export_sdk.py','tools/tests/test_export_sdk.py','tools/formal-source-junit/host_deployment_sdk.py','tools/formal-source-junit/validate_host_deployment_sdk.py']:
    path=OUT/'source'/name;path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,path)
shutil.copyfile(Path(__file__),OUT/'delivery-audit.py')
result.update(export_tests=17,source_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip(),
    sdk_source_commit=json.loads((packet/'result.json').read_bytes())['source_commit'],
    identical_export_archives=True,standalone_relocated_verifier_passed=True,new_dependencies=False,
    full_workspace_rerun=False,database_transactions=0,services_deployed=0,whole_plan_complete=False)
(OUT/'validation.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
members={p.relative_to(OUT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(OUT.rglob('*')) if p.is_file() and p.name!='catalog.json'}
(OUT/'catalog.json').write_text(json.dumps(members,indent=2)+'\n',encoding='utf-8')
print('HOST_DEPLOYMENT_BUNDLE_AUDIT_PASSED',result)
