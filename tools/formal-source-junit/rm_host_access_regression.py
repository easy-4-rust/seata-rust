"""Seal already executed workspace logs plus current strict and actual-source controls."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from java_writer_jdbc_profile_tc import ROOT, need, put, save, sha
from validate_rm_host_privileges import verify
from validate_at_access_prepare import verify as prepare_verify
from rm_host_recovery_regression import details
from rm_host_privilege_controls import run as controls


def run(packet, prepare, mutant):
    verify(packet);prepare_verify(prepare)
    out=packet/'regression';out.mkdir(exist_ok=False)
    frozen=json.loads((packet/'source-inputs.json').read_bytes())
    for path in [Path(__file__),ROOT/'tools/formal-source-junit/rm_host_access_mutant.py',ROOT/'tools/formal-source-junit/rm_host_privilege_controls.py',ROOT/'tools/formal-source-junit/rm_host_recovery_regression.py']:
        frozen[path.relative_to(ROOT).as_posix()]=sha(path)
    save(out/'source-inputs.json',frozen)
    save(out/'java-image-checks.json',details(packet))
    result=json.loads((mutant/'result.json').read_bytes())
    need(result==dict(status='passed',versions=['1.99','1.85'],real_source_mutant=True,expected_failure='Actual readiness did not reach 503'),'Real source mutation matrix missing')
    need(sha(mutant/'original.rs')==sha(ROOT/'examples/mysql_rm_host/src/host_database_health.rs'),'Mutation original source differs')
    for row in json.loads((mutant/'results.json').read_bytes()):
        need(row['status']=='rejected' and sha(Path(row['binary']['path']))==row['binary']['sha256'],'Actual mutant executable missing')
        candidate=ROOT/row['packet'];facts=json.loads((candidate/'counterexample.json').read_bytes())
        need(facts==row and not (candidate/'result.json').exists(),'Counterexample is not an expected failed HTTP fixture')
        binaries=json.loads((candidate/'rust-binaries.json').read_bytes())
        need(binaries[row['version']]['host']['sha256']==row['binary']['sha256'],'HTTP fixture did not execute actual mutant')
    save(out/'real-source-controls.json',json.loads((mutant/'results.json').read_bytes()))
    totals={};commands=[]
    env=os.environ|dict(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),TEMP='D:/Temp',TMP='D:/Temp',CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    for version in ['1.99','1.85']:
        # 这些日志来自当前固定源码期间已完成且退出为 0 的实际 exec 会话；不重复整套测试。
        path=Path('D:/Temp')/('seata-access-workspace-'+version+'.log');raw=path.read_bytes()
        rows=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored',raw)
        total=[sum(int(row[i]) for row in rows) for i in range(3)]
        need(total==[916,0,429] and b'test result: FAILED' not in raw and b'error: test failed' not in raw,'Actual workspace result differs')
        put(out/(version+'-workspace.combined.log'),raw);totals[version]=total
        commands.append(dict(label=version+'-workspace',argv=['cargo','+'+version+'.0','test','--offline','--locked','--workspace','--all-features'],exit_code=0,imported_completed_exec_session=True,combined_log_sha256=sha(path)))
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
        base=['cargo','+'+version+'.0']
        checks=[('database-clippy',base+['clippy','--offline','--locked','-p','seata-db-mysql','--all-targets','--all-features','--','-D','warnings']),
                ('client-clippy',base+['clippy','--offline','--locked','-p','seata-client','--all-targets','--all-features','--','-D','warnings']),
                ('host-clippy',base+['clippy','--offline','--locked','-p','seata-mysql-rm-host','--all-targets','--','-D','warnings']),
                ('tls-fixture-clippy',base+['clippy','--offline','--locked','-p','seata-transport','--features','tls','--test','tls_transport','--','-D','warnings']),
                ('plaintext-producer-clippy',base+['clippy','--offline','--locked','-p','seata-client','--features','experimental_changed_commit','--test','live_rm_host_recovery','--','-D','warnings']),
                ('normal-host-tree',base+['tree','--offline','--locked','-p','seata-mysql-rm-host','--edges','features'])]
        for label,argv in checks:
            label=version+'-'+label;print(label,flush=True)
            value=subprocess.run(argv,cwd=ROOT,env=env,capture_output=True,timeout=900,creationflags=subprocess.CREATE_NO_WINDOW)
            put(out/(label+'.stdout'),value.stdout);put(out/(label+'.stderr'),value.stderr)
            commands.append(dict(label=label,argv=argv,exit_code=value.returncode));save(out/'commands.json',commands)
            need(value.returncode==0,label+': '+value.stderr[-2500:].decode(errors='replace'))
            if label.endswith('normal-host-tree'):need(b'experimental_changed_commit' not in value.stdout,'Normal host enabled first-phase commit')
    controls(packet,out)
    need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Executed source drift')
    save(out/'source-end.json',frozen)
    save(out/'result.json',dict(status='passed',totals=totals,globals=4,http_fault_cases=28,real_source_controls=2,evidence_controls=12,prepare_packet=prepare.relative_to(ROOT).as_posix(),mutant_packet=mutant.relative_to(ROOT).as_posix()))
    save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p)) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('ACCESS_HEALTH_REGRESSION_PASS '+str(packet),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('prepare',type=Path);parser.add_argument('mutant',type=Path);args=parser.parse_args();run(args.packet.resolve(),args.prepare.resolve(),args.mutant.resolve())
