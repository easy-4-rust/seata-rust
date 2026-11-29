from pathlib import Path
import sys,os,subprocess,json,datetime,uuid
r=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
sys.path.insert(0,str(r/'tools/formal-source-junit'))
from java_writer_jdbc_profile_tc import IMAGE,PASSWORD,need,save,sha
stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]
out=r/'docs/phase-2/evidence/mysql-access-prepare'/stamp;out.mkdir(parents=True)
work=Path('D:/codex-builds')/('access-prepare-'+stamp);(work/'data').mkdir(parents=True)
env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config',TEMP='D:/Temp',TMP='D:/Temp')
rows=[]
def cmd(label,args,expected=0):
 v=subprocess.run(args,cwd=work,env=env,capture_output=True,timeout=120,creationflags=subprocess.CREATE_NO_WINDOW)
 (out/(label+'.stdout')).write_bytes(v.stdout);(out/(label+'.stderr')).write_bytes(v.stderr)
 rows.append(dict(label=label,argv=args,exit_code=v.returncode));save(out/'commands.json',rows)
 need(v.returncode==expected,label+': '+(v.stdout+v.stderr).decode(errors='replace'));return v
cid=cmd('create',['docker','create','--pull=never','--name','access-prepare-'+stamp.replace('_','-'),'--label','seata.fixture.owner='+stamp,
 '--mount','type=bind,source='+(work/'data').as_posix()+',target=/var/lib/mysql','-e','MYSQL_ROOT_PASSWORD='+PASSWORD,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=admission',IMAGE]).stdout.decode().strip()
def sql(user,text):return ['docker','exec','-e','MYSQL_PWD='+PASSWORD,cid,'mysql','-h127.0.0.1','-u'+user,'-N','-B','admission','-e',text]
try:
 cmd('start',['docker','start',cid]);cmd('ready',['docker','exec',cid,'mysqladmin','-h127.0.0.1','-uroot','-p'+PASSWORD,'--wait=60','ping'])
 cmd('schema',sql('root',"CREATE TABLE t(id BIGINT AUTO_INCREMENT PRIMARY KEY,v INT NOT NULL) ENGINE=InnoDB AUTO_INCREMENT=100;INSERT INTO t VALUES(1,10);CREATE USER 'probe'@'%' IDENTIFIED BY '"+PASSWORD+"'; GRANT SELECT ON admission.t TO 'probe'@'%';"))
 statements={'select':'SELECT * FROM t LIMIT 0','insert':'INSERT INTO t SELECT * FROM t WHERE 0','update':'UPDATE t SET v=v WHERE 0','delete':'DELETE FROM t WHERE 0'}
 for name,statement in statements.items():
  v=cmd('missing-'+name,sql('probe',"PREPARE x FROM '"+statement+"'; DEALLOCATE PREPARE x"),0 if name=='select' else 1)
  if name!='select':need(b'ERROR 1142' in v.stderr or b'ERROR 1143' in v.stderr,'Wrong prepare rejection')
 cmd('grant',sql('root',"GRANT INSERT,UPDATE,DELETE ON admission.t TO 'probe'@'%';"))
 for name,statement in statements.items():cmd('allowed-'+name,sql('probe',"PREPARE x FROM '"+statement+"'; DEALLOCATE PREPARE x"))
 facts=cmd('unchanged',sql('root',"SELECT id,v FROM t; SELECT AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA='admission' AND TABLE_NAME='t'")).stdout.decode().splitlines()
 need(facts==['1\t10','100'],'Prepared-only access probe changed business data or sequence')
 save(out/'result.json',dict(status='passed',mechanism='actual SQL PREPARE without EXECUTE',missing_privilege_failures=3,allowed_prepares=4,business_and_sequence_unchanged=True))
finally:
 cmd('stop',['docker','stop','--time=15',cid])
 save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))
print('ACCESS_PREPARE_PROBE_PASS '+str(out),flush=True)
