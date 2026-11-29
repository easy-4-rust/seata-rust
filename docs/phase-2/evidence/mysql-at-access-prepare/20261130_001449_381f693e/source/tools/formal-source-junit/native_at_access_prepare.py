"""Real SQLx permission probes with original MySQL packets, no TC globals or business execution."""
import argparse,datetime,json,os,subprocess,uuid
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,MIGRATIONS,IMAGE,PASSWORD,need,put,save,sha,reg,port
from mysql_access_proxy import AccessProxy


def run(versions):
    stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/mysql-at-access-prepare'/stamp;out.mkdir(parents=True)
    work=Path('D:/codex-builds')/('mysql-at-access-prepare-'+stamp);work.mkdir(parents=True)
    print('AT_ACCESS_PREPARE '+str(out),flush=True)
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',PYTHONDONTWRITEBYTECODE='1',DOCKER_CONFIG='D:/Temp/seata-docker-config',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    inputs=[ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__).resolve(),ROOT/'docs/phase-1/mysql-rm-host-access-health-contract.md',ROOT/'tools/formal-source-junit/mysql_access_proxy.py',ROOT/'tools/formal-source-junit/mysql_batch_key_proxy.py',ROOT/'tools/formal-source-junit/validate_at_access_prepare.py',ROOT/'tools/formal-source-junit/java_writer_jdbc_profile_tc.py']
    for directory in ['crates','third_party','examples/mysql_rm_host']:inputs += [p for p in (ROOT/directory).rglob('*') if p.is_file()]
    frozen={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(inputs))};save(out/'source-inputs.json',frozen)
    for name in frozen:put(out/'source'/name,(ROOT/name).read_bytes())
    commands=[]
    def command(label,args,data=None,timeout=240,extra=None):
        value=subprocess.run(list(map(str,args)),cwd=work,env=env|(extra or {}),input=data,capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        put(out/(label+'.stdout'),value.stdout);put(out/(label+'.stderr'),value.stderr)
        commands.append(dict(label=label,argv=list(map(str,args)),exit_code=value.returncode));save(out/'commands.json',commands)
        need(value.returncode==0,label+': '+(value.stdout+value.stderr)[-3500:].decode(errors='replace'));return value.stdout
    binaries={}
    for version in versions:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
        command('rustc-'+version,['rustc','+'+version+'.0','--version'])
        args=['cargo','+'+version+'.0','test','--offline','--locked','--manifest-path',ROOT/'Cargo.toml','-p','seata-db-mysql','--test','live_at_access_permissions','--no-run','--message-format=json']
        raw=command('build-'+version,args);artifacts=[json.loads(line) for line in raw.splitlines() if line.startswith(b'{')]
        source,=[Path(row['executable']) for row in artifacts if row.get('executable') and row['target']['name']=='live_at_access_permissions']
        target=work/('access-'+version+'.exe');put(target,source.read_bytes());binaries[version]=dict(path=str(target),sha256=sha(target))
    save(out/'rust-binaries.json',binaries)
    db_port=port();data=work/'data';data.mkdir()
    cid=command('create',['docker','create','--pull=never','--name','at-access-prepare-'+stamp.replace('_','-'),'--label','seata.fixture.owner='+stamp,'--mount','type=bind,source='+data.as_posix()+',target=/var/lib/mysql','-p','127.0.0.1:'+str(db_port)+':3306','-e','MYSQL_ROOT_PASSWORD='+PASSWORD,'-e','MYSQL_ROOT_HOST=%',IMAGE]).decode().strip()
    proxy=None
    try:
        command('start',['docker','start',cid]);command('ready',['docker','exec',cid,'mysqladmin','-h127.0.0.1','-uroot','-p'+PASSWORD,'--wait=60','ping'])
        for version in versions:
            front=port();proxy=AccessProxy(front,db_port);resource='jdbc:mysql://127.0.0.1:'+str(front)+'/admission'
            original=b''.join(command(version+'-'+name+'-schema',['git','-C',reg.ORACLE,'show',reg.PIN+':'+path]) for name,path in [('server','script/server/db/mysql.sql'),('undo','script/client/at/db/mysql.sql')])
            ddl=b'DROP DATABASE IF EXISTS admission; CREATE DATABASE admission; USE admission;\n'+original
            for name in ['001_seata_rs_at_branch_v1.sql','002_seata_rs_at_registration_origin.sql','003_seata_rs_at_commit_decision.sql','004_seata_rs_at_first_phase_witness.sql','005_seata_rs_at_resource_binding.sql','006_seata_rs_at_commit_attempt.sql','007_seata_rs_at_commit_report_started.sql','011_seata_rs_at_tinyint_profile_binding.sql','013_seata_rs_at_undo_checksum.sql','021_seata_rs_at_jdbc_profile_binding.sql']:ddl+=(MIGRATIONS/name).read_bytes()+b'\n'
            ddl+=("INSERT INTO seata_rs_at_resource_binding(slot,resource_id,tinyint1_is_bit,jdbc_profile) VALUES(1,X'"+resource.encode().hex()+"',1,1); DROP USER IF EXISTS 'access_probe'@'%'; CREATE USER 'access_probe'@'%' IDENTIFIED BY '"+PASSWORD+"'; GRANT PROCESS ON *.* TO 'access_probe'@'%'; GRANT TRIGGER ON admission.* TO 'access_probe'@'%'; GRANT SELECT ON admission.seata_rs_at_resource_binding TO 'access_probe'@'%'; GRANT SELECT,INSERT,DELETE ON admission.undo_log TO 'access_probe'@'%'; GRANT SELECT,INSERT ON admission.seata_rs_at_branch_v1 TO 'access_probe'@'%'; GRANT UPDATE(phase,terminal,commit_authorized,commit_terminal,modified_at) ON admission.seata_rs_at_branch_v1 TO 'access_probe'@'%';").encode()
            command(version+'-schema',['docker','exec','-i','-e','MYSQL_PWD='+PASSWORD,cid,'mysql','-uroot'],data=ddl)
            folder=out/version;folder.mkdir()
            extra=dict(SEATA_MYSQL_PORT=str(front),SEATA_ACCESS_ADMIN_PORT=str(db_port),SEATA_MYSQL_DATABASE='admission',SEATA_MYSQL_PASSWORD=PASSWORD,SEATA_ACCESS_OUT=str(folder))
            command(version+'-native',[binaries[version]['path'],'access_probes_only_prepare_and_recheck_revoked_permissions','--ignored','--exact','--nocapture'],extra=extra,timeout=120)
            save(folder/'mysql-proxy.json',proxy.stop());proxy=None
            sql=['docker','exec','-e','MYSQL_PWD='+PASSWORD,cid,'mysql','-uroot','-N','-B','admission','-e']
            command(version+'-independent',sql+["SELECT id,v FROM access_items; SELECT AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA='admission' AND TABLE_NAME='access_items'; SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM undo_log),(SELECT COUNT(*) FROM seata_rs_at_branch_v1),(SELECT COUNT(*) FROM seata_rs_at_commit_attempt)"])
        need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Access probe source drift')
        save(out/'result.json',dict(status='passed',versions=versions,globals=0,scope='real SQLx prepare-only RM access, five revocations, 64 tables and cancelled/deadline MDL leases; explicit loopback protocol profile',mocks=False))
    except Exception as error:
        save(out/'result.json',dict(status='incomplete_evidence',reason=str(error)));raise
    finally:
        if proxy:save(out/'interrupted-proxy.json',proxy.stop())
        command('stop',['docker','stop','--time=15',cid],timeout=40)
        save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('AT_ACCESS_PREPARE_PASS '+str(out),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--versions',default='1.99,1.85');run(parser.parse_args().versions.split(','))
