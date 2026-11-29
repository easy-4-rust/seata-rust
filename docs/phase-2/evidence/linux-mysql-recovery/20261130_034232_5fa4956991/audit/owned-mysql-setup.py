import json,pathlib,subprocess,time,uuid
root=pathlib.Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
token=uuid.uuid4().hex[:10];w=pathlib.Path('D:/codex-builds')/('seata-linux-mysql-'+token)
for x in ['data','runtime','runtime/out']:(w/x).mkdir(parents=True,exist_ok=True)
schema=subprocess.check_output(['git','-C',str(root.parent/'seata-java-phase09-oracle'),'show','cba73e180fd8896a99df6415b859d275122feaa7:script/client/at/db/mysql.sql'])
(w/'runtime/original-undo.sql').write_bytes(schema)
name='seata-linux-mysql-'+token;image='sha256:a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902'
cmd=['docker','create','--pull=never','--name',name,'--label','seata.linux-mysql='+token,'--mount','type=bind,source='+str(w/'data')+',target=/var/lib/mysql','-e','MYSQL_ROOT_PASSWORD=seata-mysql-fixture-only','-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=undo_'+token,image]
subprocess.run(cmd,check=True);subprocess.run(['docker','start',name],check=True)
state=dict(name=name,token=token,work=str(w),database='undo_'+token,image=image)
pathlib.Path('D:/Temp/seata-linux-mysql-state.json').write_text(json.dumps(state,indent=2))
q=['docker','exec','-e','MYSQL_PWD=seata-mysql-fixture-only',name,'mysql','-uroot','-N','-B','-e','SELECT VERSION()']
end=time.monotonic()+120
while time.monotonic()<end:
 p=subprocess.run(q,capture_output=True)
 if p.returncode==0:print(p.stdout.decode());break
 time.sleep(.5)
else:raise RuntimeError('mysql startup timeout')
print(json.dumps(state))
