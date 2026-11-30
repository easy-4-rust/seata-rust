import hashlib,json,subprocess
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');driver=R/'third_party/sqlx_mysql'
for relative in ['crates/seata_db_mysql/src/current_table_constraints.rs','crates/seata_db_mysql/src/rm_branch_store.rs','crates/seata_db_mysql/src/mysql/mysql_undo_log_manager.rs','crates/seata_db_mysql/src/data_source_proxy.rs','third_party/sqlx_mysql/src/connection/mod.rs','third_party/sqlx_mysql/src/connection/establish.rs']:
 p=R/relative;old=subprocess.check_output(['git','show','HEAD:'+relative],cwd=R);raw=p.read_bytes().replace(b'\r\n',b'\n')
 if b'\r\n' in old:raw=raw.replace(b'\n',b'\r\n')
 p.write_bytes(raw)
manifest=driver/'upstream-manifest.json';old=manifest.read_bytes();data=json.loads(old)
changed={r['path']:r for r in data['modified']}
for name in ['src/connection/mod.rs','src/connection/establish.rs']:
 changed[name]=dict(path=name,sha256=hashlib.sha256((driver/name).read_bytes()).hexdigest())
data['modified']=list(changed.values())
raw=(json.dumps(data,indent=2)+'\n').encode()
if b'\r\n' in old:raw=raw.replace(b'\n',b'\r\n')
manifest.write_bytes(raw)
patch=subprocess.check_output(['git','diff','--binary','--','third_party/sqlx_mysql/src/connection/mod.rs','third_party/sqlx_mysql/src/connection/establish.rs'],cwd=R)
(driver/'peer-close.patch').write_bytes(patch)
scratch=Path('D:/Temp/seata-peer-close-patch-check')
for name in ['src/connection/mod.rs','src/connection/establish.rs']:
 target=scratch/'third_party/sqlx_mysql'/name;target.parent.mkdir(parents=True,exist_ok=True)
 target.write_bytes(subprocess.check_output(['git','show','HEAD:third_party/sqlx_mysql/'+name],cwd=R))
subprocess.run(['git','-c','core.autocrlf=false','apply','--check',str(driver/'peer-close.patch')],cwd=scratch,check=True)
subprocess.run(['git','-c','core.autocrlf=false','apply',str(driver/'peer-close.patch')],cwd=scratch,check=True)
for name in ['src/connection/mod.rs','src/connection/establish.rs']:
 assert (scratch/'third_party/sqlx_mysql'/name).read_bytes()==(driver/name).read_bytes()
for row in data['members']:
 expected=changed.get(row['path'],row)['sha256'];assert hashlib.sha256((driver/row['path']).read_bytes()).hexdigest()==expected,row['path']
print('Exact upstream inventory and reproducible peer-close patch verified')
