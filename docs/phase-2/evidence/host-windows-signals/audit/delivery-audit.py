import hashlib,json,os,re,shutil,subprocess,sys
from pathlib import Path
ROOT=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
OUT=ROOT/'docs/phase-2/evidence/host-windows-signals/audit';OUT.mkdir(exist_ok=False)
sys.path.insert(0,str(ROOT/'tools/application-signals'))
from verify_host_windows import verify
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_bytes())
def save(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
green=ROOT/'docs/phase-2/evidence/host-windows-signals/20261130_132340_451ccf0e'
red=ROOT/'docs/phase-2/evidence/host-windows-signals/20261130_132057_4cd6b99b'
result=verify(green,red)
linux=[]
env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config')
image='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
for name,version in [('20261130_132921_1af92b86','1.99'),('20261130_132924_b4a7b276','1.85')]:
    packet=ROOT/'docs/phase-2/evidence/host-early-signals'/name
    expected={p.relative_to(packet).as_posix():sha(p) for p in packet.rglob('*') if p.is_file() and p.name!='catalog.json'}
    assert load(packet/'catalog.json')==expected
    artifact=load(packet/'artifact.json');assert artifact['version']==version and sha(Path(artifact['path']))==artifact['sha256']
    assert artifact['path'].startswith('E:') and artifact['source_binary']!=artifact['path']
    raw=Path(artifact['path']).read_bytes();assert raw[:6]==b'\x7fELF\x02\x01' and artifact['compiler_marker'].startswith('rustc version '+version+'.0 ')
    for source,file in [('examples/mysql_rm_host/src/process_control.rs','process_control.rs'),('examples/mysql_rm_host/tests/process_signals.rs','process_signals.rs'),('tools/application-signals/host_early.py','runner.py')]:assert sha(ROOT/source)==sha(packet/file)
    observed=load(packet/'result.json');assert observed['status']=='passed' and len(observed['cases'])==2 and {c['signal'] for c in observed['cases']}=={'SIGINT','SIGTERM'}
    for case in observed['cases']:
        folder=packet/case['signal'];before,final=case['before'],case['final']
        assert case['first_delivery_before_poll'] and case['first_delivery_ns']<case['poll_release_ns'] and case['exit_code']==0
        assert load(folder/'ready.json')==dict(pid=1,first_wait_polled=False)
        assert load(folder/'completed.json')==dict(received_before_first_poll=True,cancelled_wait_reused=True)
        assert before['Id']==final['Id'] and before['Image']==final['Image']==image
        assert before['State']['Running'] and before['State']['Pid']>0 and not final['State']['Running'] and final['State']['ExitCode']==0
        assert before['HostConfig']['NetworkMode']=='none' and before['Config']['Labels']['seata.early-signal']==name
        args=['docker','ps','-a','--filter','id='+before['Id'],'--format','{{.ID}}'];remaining=subprocess.run(args,env=env,capture_output=True,check=True);assert not remaining.stdout.strip()
    linux.append(dict(version=version,packet=packet.relative_to(ROOT).as_posix(),real_signal_cases=2,retained_binary_sha256=artifact['sha256']))
controls=load(Path('E:/codex-builds/host-windows-evidence-controls-20261130-1330/result.json'))
assert controls['baseline_before_after'] and len(controls['controls'])==8 and all(c['rejected'] for c in controls['controls'])
save(OUT/'evidence-controls.json',controls)
host=[]
for version in ['1.99.0','1.85.0']:
    logs=Path('D:/Temp/seata-host-windows-'+version+'-tests.stdout').read_text(encoding='utf-8-sig')
    counts=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',logs);totals=[sum(int(x[i]) for x in counts) for i in range(3)]
    assert totals==[11,0,3],(version,totals)
    clippy=Path('D:/Temp/seata-host-windows-'+version+'-clippy.stderr').read_text(encoding='utf-8-sig');assert 'Finished `dev` profile' in clippy and 'error:' not in clippy
    host.append(dict(version=version,passed=11,failed=0,ignored=3))
    for kind in ['tests.stdout','tests.stderr','clippy.stdout','clippy.stderr']:
        shutil.copyfile(Path('D:/Temp/seata-host-windows-'+version+'-'+kind),OUT/(version+'-'+kind))
for short in ['199','185']:
    p=Path('D:/Temp/seata-host-windows-gnu-'+short+'.stderr');assert 'Finished `dev` profile' in p.read_text(encoding='utf-8-sig')
    for suffix in ['.ps1','.jsonl','.stderr']:shutil.copyfile(Path('D:/Temp/seata-host-windows-gnu-'+short+suffix),OUT/(short+'-gnu'+suffix))
for name in ['host_windows.py','verify_host_windows.py','host_windows_evidence_controls.py']:
    shutil.copyfile(ROOT/'tools/application-signals'/name,OUT/name)
for name in ['seata-host-windows-signals-red.stdout','seata-host-windows-signals-red.stderr','seata-host-windows-signals-final.stdout','seata-host-windows-signals-final.stderr','seata-host-windows-verification.stdout','seata-host-windows-verification.stderr','seata-host-windows-controls.stdout','seata-host-windows-controls.stderr']:
    shutil.copyfile(Path('D:/Temp')/name,OUT/name)
shutil.copyfile(Path(__file__),OUT/'delivery-audit.py')
save(OUT/'validation.json',dict(status='passed',source_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip(),
    windows=result,linux=linux,host_package_tests=host,evidence_controls_rejected=8,windows_linux_strict_clippy=True,
    database_transactions=0,full_workspace_rerun=False,new_dependencies=False,whole_plan_complete=False))
save(OUT/'catalog.json',{p.relative_to(OUT).as_posix():sha(p) for p in sorted(OUT.rglob('*')) if p.is_file() and p.name!='catalog.json'})
print('HOST_WINDOWS_DELIVERY_AUDIT_PASSED',host,linux)
