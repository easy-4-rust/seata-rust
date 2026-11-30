import hashlib,json,os,subprocess,sys
from pathlib import Path
root=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');base=root/'docs/phase-4/evidence/mysql-rm-host-tcc-tc-mtls-faults';audit=base/'audit-20261201';audit.mkdir(exist_ok=True)
sys.path.insert(0,str(root/'tools/formal-source-junit'))
from verify_tcc_tc_mtls_runtime import verify
rows=[]
for version,direction,mode,policy in [('199','commit','normal','delayed'),('185','rollback','recover','immediate')]:
 label=version+'-'+direction+'-'+mode;print('RUNNING '+label,flush=True)
 args=[sys.executable,'-B','tools/formal-source-junit/linux_tcc_host.py','--rust',version,'--direction',direction,'--mode',mode,'--context-report',policy,'--secure-tcc','--tc-mtls','--work-root','D:/codex-builds']
 r=subprocess.run(args,cwd=root,capture_output=True,timeout=900,env=os.environ|dict(CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2',TEMP='D:/Temp',TMP='D:/Temp'))
 (audit/('regression-'+label+'.stdout')).write_bytes(r.stdout);(audit/('regression-'+label+'.stderr')).write_bytes(r.stderr)
 if r.returncode:raise RuntimeError(r.stderr.decode(errors='replace')[-1800:])
 packet=Path(r.stdout.decode().strip().splitlines()[-1]).resolve();positive=verify(packet,False);rows.append(dict(packet=packet.relative_to(root).as_posix(),scope='new sidecar without report fault',verified=positive));print('VERIFIED '+label+' '+json.dumps(positive,sort_keys=True),flush=True)
(audit/'default-sidecar-regressions.json').write_text(json.dumps(rows,indent=2)+'\n')
print('NEW_SIDECAR_DEFAULT_PATHS_VERIFIED',flush=True)
