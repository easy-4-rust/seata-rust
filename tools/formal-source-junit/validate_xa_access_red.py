"""Verify archived pre-change binaries actually missed revoked phase UPDATE."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import zipfile
from java_writer_jdbc_profile_tc import ROOT
from validate_linux_xa_original_tc import load, need, sha


def verify_red(out):
    result=load(out/'result.json');catalog=load(out/'catalog.json')
    need(set(catalog)=={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'},'Access RED catalog coverage differs')
    for name,digest in catalog.items():need(sha(out/name)==digest,'Access RED catalog bytes differ')
    need(result['status']=='expected_access_probe_failure' and result['versions']==['1.99','1.85'] and result['globals']==0 and result['modes']==[],'Access RED scope differs')
    inputs=load(out/'source-inputs.json');baseline='82050d6964cea1b8cb9afa268a54d5edd5f6c8c6'
    with zipfile.ZipFile(out/'source.zip') as archive:
        need(set(archive.namelist())==set(inputs),'Access RED source archive coverage differs')
        for name,digest in inputs.items():need(hashlib.sha256(archive.read(name)).hexdigest()==digest,'Access RED archived source differs')
        for name in ['crates/seata_db_mysql/src/lib.rs','crates/seata_db_mysql/src/mysql_xa_resource_manager.rs','examples/mysql_rm_host/src/host_database_health.rs']:
            original=subprocess.check_output(['git','show',baseline+':'+name],cwd=ROOT)
            need(archive.read(name)==original,'Access RED used changed production code')
        test=archive.read('crates/seata_db_mysql/tests/live_xa_access.rs')
        need(b'let result = manager.verify_binding().await;' in test and b'missing phase UPDATE passed the access check' in test,'Access RED behavior assertion differs')
    for version in ['1.99','1.85']:
        artifact=load(out/'permission-artifacts.json')[version]
        need(sha(Path(artifact['path']))==artifact['sha256'] and Path(artifact['path']).read_bytes()[:4]==b'\x7fELF','Access RED actual ELF differs')
        started=load(out/('permissions-'+version+'-started.json'));ended=load(out/('permissions-'+version+'-ended.json'))
        need(started['State']['Running'] and started['State']['Pid']>0 and ended['Id']==started['Id'] and not ended['State']['Running'] and ended['State']['ExitCode']==101,'Access RED actual process did not fail')
        need(b'missing phase UPDATE passed the access check' in (out/('permissions-'+version+'-logs.stderr')).read_bytes()
             and b'test result: FAILED. 0 passed; 1 failed;' in (out/('permissions-'+version+'-logs.stdout')).read_bytes(),'Access RED did not expose target behavior')
    commands=load(out/'commands.json');cleanup=load(out/'cleanup.json')
    need(len(cleanup)==16 and all(any(row['argv']==['docker','rm',entry['name']] and row['exit_code']==0 for row in commands) for entry in cleanup),'Access RED own cleanup differs')
    return dict(status='expected_behavior_failure_verified',versions=2,globals=0,baseline=baseline,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);args=parser.parse_args();print(verify_red(args.packet))
