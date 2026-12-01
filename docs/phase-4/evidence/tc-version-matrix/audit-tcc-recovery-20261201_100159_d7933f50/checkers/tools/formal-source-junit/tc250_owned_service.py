"""Owned original 2.5.0 service and cleanup for recovery actors; no TC substitutions."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time
import zipfile
import tc250_runtime as runtime

ROOT=runtime.ROOT
LABEL='seata.tc250.recovery.owner'


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def port():
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));return sock.getsockname()[1]


def remove_owned_containers(containers,owner,inspect,command,save_output):
    rows=[]
    for name,image in reversed(containers):
        row=dict(name=name,image=image,removed=False)
        try:
            state=inspect(name)
            if state['Image']!=image or state['Config']['Labels'].get(LABEL)!=owner:raise ValueError('Container ownership differs')
            command('cleanup-logs-'+name,['docker','logs',name],expected=None)
            stopped=command('cleanup-stop-'+name,['docker','stop','--time','10',name],expected=None)
            removed=command('cleanup-remove-'+name,['docker','rm',name],expected=None)
            missing=command('cleanup-absence-'+name,['docker','inspect',name],expected=None)
            row.update(stop_exit_code=stopped.returncode,remove_exit_code=removed.returncode,probe_exit_code=missing.returncode)
            row['removed']=removed.returncode==0 and missing.returncode!=0 and b'no such object' in missing.stderr.lower()
        except Exception as error:row['error']=str(error)
        rows.append(row);save_output(list(rows))
    if not all(row['removed'] for row in rows):raise ValueError('Owned container cleanup incomplete; all owners attempted')
    return rows


class Tc250OwnedService:
    def __init__(self,out,work,token):
        self.out,self.work,self.token=Path(out).resolve(),Path(work).resolve(),token
        assert self.out.is_relative_to(ROOT/'docs/phase-4/evidence/tc-version-matrix')
        assert self.work.is_relative_to(Path('D:/codex-builds').resolve())
        for path in [self.out,self.work/'data',self.work/'runtime/tmp',self.work/'artifacts']:path.mkdir(parents=True,exist_ok=True)
        self.env={k:v for k,v in os.environ.items() if not k.startswith('SEATA_') and k not in ['JAVA_TOOL_OPTIONS','JDK_JAVA_OPTIONS','_JAVA_OPTIONS','RUSTC','RUSTDOC']}
        self.env.update(TEMP='D:/Temp',TMP='D:/Temp',PYTHONDONTWRITEBYTECODE='1',DOCKER_CONFIG='D:/Temp/seata-docker-config',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
        self.commands=[];self.containers=[];self.artifacts={};self.source_rows=[]

    def command(self,label,argv,data=None,expected=0,timeout=300,extra=None):
        label=label+'-'+str(len(self.commands));argv=list(map(str,argv))
        result=subprocess.run(argv,cwd=ROOT,env=self.env|(extra or {}),input=data,capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        (self.out/(label+'.stdout')).write_bytes(result.stdout);(self.out/(label+'.stderr')).write_bytes(result.stderr)
        self.commands.append(dict(label=label,argv=argv,exit_code=result.returncode));save(self.out/'commands.json',self.commands)
        if expected is not None and result.returncode!=expected:raise RuntimeError(label+': '+(result.stdout+result.stderr)[-2200:].decode(errors='replace'))
        return result

    def snapshot(self,extras):
        paths=sorted([p for folder in ['crates','examples/mysql_rm_host','third_party'] for p in (ROOT/folder).rglob('*') if p.is_file()]+[ROOT/'Cargo.toml',ROOT/'Cargo.lock'])
        paths+=list(map(lambda p:ROOT/p,extras));paths=list(dict.fromkeys(paths))
        self.source_rows=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in paths];save(self.out/'source-inputs.json',self.source_rows)
        with zipfile.ZipFile(self.out/'source-inputs.zip','w',compression=zipfile.ZIP_DEFLATED) as archive:
            for path in paths:archive.writestr(path.relative_to(ROOT).as_posix(),path.read_bytes())

    def build(self,version,package,target,features='',binary=False):
        extra=dict(CARGO_TARGET_DIR=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185')))
        args=['cargo','+'+version+'.0','build' if binary else 'test','--offline','--locked','-p',package]
        if features:args+=['--features',features]
        if not binary:args+=['--test',target,'--no-run']
        result=self.command('build-'+version+'-'+target,[*args,'--message-format=json'],extra=extra)
        records=[json.loads(line) for line in result.stdout.splitlines() if line.startswith(b'{')]
        row,=[row for row in records if row.get('executable') and row['target']['name']==target]
        path=self.work/'artifacts'/(version+'-'+target+'.exe');shutil.copyfile(row['executable'],path)
        artifact=dict(path=str(path),sha256=sha(path),compiler_artifact=row,build_label=self.commands[-1]['label']);self.artifacts[version+'-'+target]=artifact;save(self.out/'artifacts.json',self.artifacts)
        return artifact

    def inspect(self,name):return json.loads(self.command('inspect',['docker','inspect',name]).stdout)[0]

    def create(self,name,image,options,args):
        self.command('create',['docker','create','--pull=never','--name',name,'--label',LABEL+'='+self.token,*options,image,*args]);self.containers.append((name,image))
        self.command('start',['docker','start',name]);return self.inspect(name)

    def start(self):
        profile,verification=runtime.original_profile();assert sha(runtime.DRIVER)==runtime.DRIVER_SHA
        save(self.out/'original-runtime.json',dict(profile=profile,preparation_verified=verification,driver_path=str(runtime.DRIVER),driver_sha256=runtime.DRIVER_SHA,overlay=False))
        self.db_port,self.tc_port=port(),port();assert self.db_port!=self.tc_port
        self.database='tc250-recovery-db-'+self.token.replace('_','-');self.tc='tc250-recovery-server-'+self.token.replace('_','-')
        save(self.out/'mysql-started.json',self.create(self.database,runtime.MYSQL,['--mount',f'type=bind,source={self.work/"data"},target=/var/lib/mysql','-p',f'127.0.0.1:{self.db_port}:3306','-p',f'127.0.0.1:{self.tc_port}:8091','-e','MYSQL_ROOT_PASSWORD='+runtime.PASSWORD,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=admission'],[]))
        self.command('mysql-ready',['docker','exec',self.database,'mysqladmin','-h127.0.0.1','-uroot','-p'+runtime.PASSWORD,'--connect-timeout=2','--wait=60','ping'],timeout=150)
        self.sql_argv=['docker','exec','-e','MYSQL_PWD='+runtime.PASSWORD,self.database,'mysql','--default-character-set=utf8mb4','-h127.0.0.1','-uroot','-r','-N','-B','admission','-e']
        ddl=b''
        for label,path in [('server','script/server/db/mysql.sql'),('undo','script/client/at/db/mysql.sql')]:
            raw=runtime.schema_bytes(path);(self.out/('original-'+label+'.sql')).write_bytes(raw);ddl+=raw+b'\n'
        for name in ['001_seata_rs_at_branch_v1.sql','002_seata_rs_at_registration_origin.sql','003_seata_rs_at_commit_decision.sql','004_seata_rs_at_first_phase_witness.sql','005_seata_rs_at_resource_binding.sql','006_seata_rs_at_commit_attempt.sql','007_seata_rs_at_commit_report_started.sql','011_seata_rs_at_tinyint_profile_binding.sql','013_seata_rs_at_undo_checksum.sql','021_seata_rs_at_jdbc_profile_binding.sql']:
            ddl+=(ROOT/'crates/seata_db_mysql/migrations'/name).read_bytes()+b'\n'
        resource=f'jdbc:mysql://127.0.0.1:{self.db_port}/admission'
        ddl+=("INSERT INTO seata_rs_at_resource_binding(slot,resource_id,tinyint1_is_bit,jdbc_profile) VALUES(1,X'"+resource.encode().hex()+"',1,1);\n").encode()
        self.command('apply-schema',['docker','exec','-i','-e','MYSQL_PWD='+runtime.PASSWORD,self.database,'mysql','-uroot','admission'],ddl)
        template=ROOT/'docs/phase-2/evidence/exact-temporal-rust-owner-java/20261128_133635_d5470cdb/application.yml'
        config=re.sub(r'service-port: \d+','service-port: 8091',template.read_text())
        config=re.sub(r'path: .*?/logs','path: /runtime/logs',config);config=re.sub(r'jdbc:mysql://127\.0\.0\.1:\d+/admission','jdbc:mysql://127.0.0.1:3306/admission',config)
        (self.work/'runtime/application.yml').write_text(config,encoding='utf-8');(self.out/'application.yml').write_text(config,encoding='utf-8')
        save(self.out/'tc-started.json',self.create(self.tc,runtime.JRE,['--network','container:'+self.database,'--mount',f'type=bind,source={self.work/"runtime"},target=/runtime','--mount',f'type=bind,source={profile["path"]},target=/original-server,readonly','--mount',f'type=bind,source={runtime.DRIVER},target=/mysql-driver.jar,readonly','--entrypoint','java'],runtime.java_arguments()))
        deadline=time.monotonic()+75
        while b'service listen port: 8091' not in self.command('tc-startup',['docker','logs',self.tc]).stdout:
            assert time.monotonic()<deadline and self.inspect(self.tc)['State']['Running'],'Original TC 2.5 startup failed';time.sleep(.3)

    def sql(self,label,text):return self.command(label,self.sql_argv+[text]).stdout

    def finish(self):
        for row in self.source_rows:assert sha(ROOT/row['path'])==row['sha256'],'Executed recovery source changed'

    def cleanup(self):
        try:return remove_owned_containers(self.containers,self.token,self.inspect,self.command,lambda rows:save(self.out/'cleanup.json',rows))
        finally:save(self.out/'catalog.json',[dict(path=p.relative_to(self.out).as_posix(),sha256=sha(p)) for p in sorted(self.out.rglob('*')) if p.is_file() and p.name!='catalog.json'])
