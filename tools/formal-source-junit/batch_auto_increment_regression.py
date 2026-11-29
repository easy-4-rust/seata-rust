"""Dual workspaces plus an isolated real MySQL mutation from RR discovery to current locking read."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from java_writer_jdbc_profile_tc import ROOT, IMAGE, PASSWORD, need, save, sha
from validate_auto_increment import verify


def run(packet):
    verify(packet,True)
    need(json.loads((packet/'result.json').read_bytes())['scope']=='original single keys and actual RR batch key discovery; no arithmetic key prediction or production admission','Scope differs')
    out=packet/'regression';out.mkdir(exist_ok=False)
    frozen={r['path']:r['sha256'] for r in json.loads((packet/'source-inputs.json').read_bytes())}
    frozen[Path(__file__).relative_to(ROOT).as_posix()]=sha(Path(__file__))
    save(out/'source-inputs.json',frozen)
    candidate=Path('D:/codex-builds')/('batch-current-read-counterexample-'+packet.name)/'workspace'
    package=candidate/'crates/seata_db_mysql';shutil.copytree(ROOT/'crates/seata_db_mysql',package)
    manifest=(ROOT/'Cargo.toml').read_text(encoding='utf-8')
    manifest=re.sub(r'^members = .*$', 'members = ["crates/seata_db_mysql"]',manifest,flags=re.M)
    manifest=re.sub(r'^exclude = .*\n','',manifest,flags=re.M).replace('path = "third_party/','path = "'+ROOT.as_posix()+'/third_party/')
    (candidate/'Cargo.toml').write_text(manifest,encoding='utf-8')
    manifest=(package/'Cargo.toml').read_text(encoding='utf-8').replace('path = "../','path = "'+ROOT.as_posix()+'/crates/')
    (package/'Cargo.toml').write_text(manifest,encoding='utf-8');shutil.copyfile(ROOT/'Cargo.lock',candidate/'Cargo.lock')
    path=package/'src/mysql/mysql_generated_insert_executor.rs';original=path.read_text(encoding='utf-8')
    fragment='WHERE {key} >= ? ORDER BY {key} LIMIT 1025'
    need(original.count(fragment)==1,'Snapshot mutation location differs')
    path.write_text(original.replace(fragment,fragment+' FOR UPDATE'),encoding='utf-8')
    shutil.copytree(candidate,out/'counterexample')
    counter={p.relative_to(candidate).as_posix():sha(p) for p in candidate.rglob('*') if p.is_file() and p.name!='Cargo.lock'}
    save(out/'counterexample-inputs.json',counter)
    env=os.environ|dict(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),TEMP='D:/Temp',TMP='D:/Temp',DOCKER_CONFIG='D:/Temp/seata-docker-config',
        CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[];totals={}
    def command(label,args,cwd=ROOT,expected=0,timeout=1200,extra_env=None):
        print(label,flush=True)
        result=subprocess.run(list(map(str,args)),cwd=cwd,env=env|(extra_env or {}),capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr)
        commands.append(dict(label=label,argv=list(map(str,args)),cwd=str(cwd),target=env.get('CARGO_TARGET_DIR'),exit_code=result.returncode));save(out/'commands.json',commands)
        need(result.returncode==expected,label+': '+(result.stdout+result.stderr)[-2500:].decode(errors='replace'))
        return result
    data=candidate.parent/'data';data.mkdir()
    container=command('create-counter-mysql',['docker','create','--pull=never','--name','batch-counter-'+packet.name.replace('_','-'),
        '--label','seata.fixture.owner='+packet.name,'--mount','type=bind,source='+data.as_posix()+',target=/var/lib/mysql',
        '-p','127.0.0.1::3306','-e','MYSQL_ROOT_PASSWORD='+PASSWORD,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=admission',IMAGE,
        '--auto-increment-increment=7','--auto-increment-offset=3']).stdout.decode().strip()
    try:
        command('start-counter-mysql',['docker','start',container])
        command('ready-counter-mysql',['docker','exec',container,'mysqladmin','-h127.0.0.1','-uroot','-p'+PASSWORD,'--wait=60','ping'])
        address=command('counter-port',['docker','port',container,'3306/tcp']).stdout.decode().strip()
        need(address.startswith('127.0.0.1:'),'Counter DB must be loopback')
        for version in ['1.99','1.85']:
            env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
            base=['cargo','+'+version+'.0']
            test=command(version+'-workspace',base+['test','--offline','--locked','--workspace','--all-features'])
            rows=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored',test.stdout)
            counts=[sum(int(row[i]) for row in rows) for i in range(3)];need(counts==[912,0,426],'Workspace count differs');totals[version]=counts
            command(version+'-clippy',base+['clippy','--offline','--locked','-p','seata-db-mysql','-p','seata-datasource','-p','seata-orm-seaorm','-p','seata-orm-rbatis','--all-targets','--all-features','--','-D','warnings'])
            env['CARGO_TARGET_DIR']=str(candidate.parent/('target-'+version))
            counter_env=dict(SEATA_MYSQL_PORT=address.rsplit(':',1)[1],SEATA_MYSQL_DATABASE='admission',SEATA_MYSQL_PASSWORD=PASSWORD,
                SEATA_BATCH_SNAPSHOT_OUT=str(candidate.parent/('failed-observations-'+version)))
            value=command(version+'-current-read-counterexample',base+['test','--offline','-p','seata-db-mysql','--test','live_batch_snapshot',
                'original_rr_snapshot_excludes_peer_generated_keys','--','--ignored','--exact','--nocapture'],cwd=candidate,expected=101,timeout=900,extra_env=counter_env)
            need(b'test result: FAILED. 0 passed; 1 failed;' in value.stdout and b'generated INSERT row ownership is ambiguous' in value.stderr,'Counter failed for wrong reason')
            command(version+'-counter-peer-preserved',['docker','exec','-e','MYSQL_PWD='+PASSWORD,container,'mysql','-uroot','-N','-B','admission','-e',
                'SELECT CAST(id AS CHAR),v FROM auto_items ORDER BY id'])
            need((out/(version+'-counter-peer-preserved.stdout')).read_text().splitlines()==['1\t10','115\t999'],'Counter mutated committed ownership')
        need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Production source drift')
        need(all(sha(candidate/name)==digest for name,digest in counter.items()),'Counterexample source drift')
        shutil.copyfile(candidate/'Cargo.lock',out/'counterexample.final.Cargo.lock')
        save(out/'source-end.json',frozen);save(out/'result.json',dict(status='passed',totals=totals,globals=104,snapshot_positive_cases=4,counterexamples=2))
    finally:command('stop-counter-mysql',['docker','stop','--time=15',container],timeout=40)
    save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p)) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('BATCH_AUTO_INCREMENT_REGRESSION_PASS '+str(packet),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--evidence',type=Path,required=True);run(parser.parse_args().evidence.resolve())
