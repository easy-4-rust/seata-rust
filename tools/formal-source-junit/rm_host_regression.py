"""Verify the original-TC host packet, both Rust workspaces, CLI gates and release binaries."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from java_writer_jdbc_profile_tc import ROOT, need, save, sha
from validate_rm_host import verify


def run(packet):
    verify(packet)
    out=packet/'regression';out.mkdir(exist_ok=False)
    frozen=json.loads((packet/'source-inputs.json').read_bytes())
    frozen[Path(__file__).relative_to(ROOT).as_posix()]=sha(Path(__file__))
    save(out/'source-inputs.json',frozen)
    env=os.environ|dict(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),TEMP='D:/Temp',TMP='D:/Temp',
        CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[];totals={}
    for version in ['1.99','1.85']:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
        base=['cargo','+'+version+'.0']
        cases=[('workspace',base+['test','--offline','--locked','--workspace','--all-features']),
            ('host-clippy',base+['clippy','--offline','--locked','-p','seata-mysql-rm-host','--all-targets','--','-D','warnings']),
            ('mysql-clippy',base+['clippy','--offline','--locked','-p','seata-db-mysql','--all-targets','--all-features','--','-D','warnings']),
            ('host-default',base+['test','--offline','--locked','-p','seata-mysql-rm-host']),
            ('check',base+['check','--offline','--locked','-p','seata-mysql-rm-host','--all-targets']),
            ('release',base+['build','--offline','--locked','-p','seata-mysql-rm-host','--release'])]
        for name,argv in cases:
            label=version+'-'+name;print(label,flush=True)
            result=subprocess.run(argv,cwd=ROOT,env=env,capture_output=True,timeout=1200,creationflags=subprocess.CREATE_NO_WINDOW)
            (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr)
            commands.append(dict(label=label,argv=argv,exit_code=result.returncode));save(out/'commands.json',commands)
            need(result.returncode==0,label+': '+(result.stdout+result.stderr)[-3000:].decode(errors='replace'))
            if name=='workspace':
                rows=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored',result.stdout)
                total=[sum(int(row[i]) for row in rows) for i in range(3)]
                need(total==[895,0,423],'Unexpected workspace counts');totals[version]=total
            if name=='release':
                binary=Path(env['CARGO_TARGET_DIR'])/'release/seata-mysql-rm-host.exe'
                checks=[]
                for flag in ['--help','--version']:
                    reply=subprocess.run([str(binary),flag],cwd=ROOT,env=env,capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
                    need(reply.returncode==0 and not reply.stderr and b'seata-mysql-rm-host' in reply.stdout,'Release process contract failed')
                    checks.append(dict(flag=flag,exit_code=reply.returncode,stdout=reply.stdout.decode(),stderr=reply.stderr.decode()))
                save(out/(version+'-release.json'),dict(path=str(binary),sha256=sha(binary),checks=checks,platform='x86_64-pc-windows-msvc',linux_verified=False))
    need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Frozen runtime/regression source drift')
    save(out/'source-end.json',frozen);save(out/'result.json',dict(status='passed',totals=totals,pending_recovery_verified=False))
    save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p)) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('RM_HOST_REGRESSION_PASS '+str(packet),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--evidence',type=Path,required=True);run(parser.parse_args().evidence.resolve())
