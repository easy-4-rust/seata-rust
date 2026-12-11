"""Run default/TLS workspace regression and strict TC checks on one fixed Rust toolchain."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
import zipfile
from java250_rust_tc_tm import ROOT, sha, save


def main():
    version=sys.argv[1];assert version in ['1.99','1.85'];tool='stable' if version=='1.99' else '1.85.0'
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8];out=ROOT/'docs/phase-5/evidence'/('tc-legacy-workspace-'+token);out.mkdir()
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_TARGET_DIR=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185')),CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2',RUST_TEST_THREADS='8')
    inputs=[ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__)]
    for name in ['crates','server','examples','third_party']:inputs.extend(p for p in (ROOT/name).rglob('*') if p.is_file())
    rows=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in sorted(inputs)];save(out/'source-inputs.json',rows)
    with zipfile.ZipFile(out/'source-inputs.zip','w',zipfile.ZIP_DEFLATED) as snapshot:
        for r in rows:snapshot.write(ROOT/r['path'],r['path'])
    commands=[];results=[];save(out/'profile.json',dict(rust_version=version,platform='windows',whole_plan_complete=False));print(out,flush=True)
    def command(label,args):
        result=subprocess.run(list(map(str,args)),cwd=ROOT,env=env,capture_output=True,timeout=1800,creationflags=subprocess.CREATE_NO_WINDOW)
        (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr);commands.append(dict(label=label,argv=list(map(str,args)),exit_code=result.returncode));save(out/'commands.json',commands)
        assert result.returncode==0,label+': '+(result.stdout+result.stderr)[-3000:].decode(errors='replace');return result
    try:
        command('rustc',['rustc','+'+tool,'-Vv'])
        for mode,features in [('default',[]),('tls',['--features','seata-server/tls'])]:
            run=command(mode,['cargo','+'+tool,'test','--workspace','--offline','--locked',*features])
            counts=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',run.stdout);assert counts
            totals=[sum(int(r[i]) for r in counts) for i in range(3)];assert totals[1]==0
            results.append(dict(mode=mode,passed=totals[0],failed=totals[1],ignored=totals[2],test_binaries=len(counts)))
            command(mode+'-strict',['cargo','+'+tool,'clippy','--offline','--locked','-p','seata-server','--all-targets',*(['--features','tls'] if mode=='tls' else []),'--','-D','warnings'])
            print(version,mode,totals,flush=True)
        command('fmt',['cargo','+'+tool,'fmt','-p','seata-server','--','--check'])
        assert all(sha(ROOT/r['path'])==r['sha256'] for r in rows)
        save(out/'result.json',dict(status='TC_LEGACY_WORKSPACE_AND_STRICT_PASSED',results=results,whole_plan_complete=False))
    except BaseException as error:save(out/'failure.json',dict(type=type(error).__name__,message=str(error)));raise
    finally:save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'])


if __name__=='__main__':main()
