import subprocess,sys,pathlib,json,os
root=pathlib.Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');audit=root/'docs/phase-4/evidence/mysql-rm-host-tcc-credentials/audit-20261201'
for policy in ['delayed','immediate']:
 print('RUNNING '+policy,flush=True)
 run=subprocess.run([sys.executable,'-B','tools/formal-source-junit/linux_tcc_host.py','--credential-rotation','--secure-tcc','--tc-mtls','--context-report',policy,'--work-root','D:/codex-builds'],cwd=root,capture_output=True,timeout=1500,env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp'))
 (audit/(policy+'.stdout')).write_bytes(run.stdout);(audit/(policy+'.stderr')).write_bytes(run.stderr)
 if run.returncode:raise RuntimeError(policy+': '+run.stderr.decode(errors='replace')[-2500:])
 print('RUNTIME_COMPLETE '+policy+' '+run.stdout.decode().strip().splitlines()[-1],flush=True)
print('BOTH_CREDENTIAL_RUNTIME_PROFILES_COMPLETE',flush=True)
