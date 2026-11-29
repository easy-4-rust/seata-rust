"""Actual dual full workspace and affected strict/default checks for the unconditional SDK guard."""
import argparse,json,os,re,subprocess
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,need,put,save,sha

def run(packet):
    out=packet/'regression';out.mkdir();env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    frozen=json.loads((packet/'source-inputs.json').read_bytes());frozen[Path(__file__).relative_to(ROOT).as_posix()]=sha(Path(__file__));save(out/'source-inputs.json',frozen);put(out/'mysql_driver_profile_regression.py',Path(__file__).read_bytes());commands=[];totals={}
    for version in ['1.99','1.85']:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'));base=['cargo','+'+version+'.0']
        checks=[('workspace',base+['test','--offline','--locked','--workspace','--all-features']),('strict',base+['clippy','--offline','--locked','-p','seata-db-mysql','--all-targets','--all-features','--','-D','warnings']),('default',base+['check','--offline','--locked','-p','seata-db-mysql','--all-targets'])]
        for label,args in checks:
            label=version+'-'+label;print(label,flush=True);value=subprocess.run(args,cwd=ROOT,env=env,capture_output=True,timeout=1800,creationflags=subprocess.CREATE_NO_WINDOW)
            put(out/(label+'.stdout'),value.stdout);put(out/(label+'.stderr'),value.stderr);commands.append(dict(label=label,argv=args,exit_code=value.returncode));save(out/'commands.json',commands);need(value.returncode==0,label+' failed: '+value.stderr.decode(errors='replace')[-2500:])
            if label.endswith('workspace'):
                rows=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',value.stdout);totals[version]=[sum(int(r[i]) for r in rows) for i in range(3)];need(totals[version][0]>=927 and totals[version][1]==0,'Full workspace scope differs')
    need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Regression source changed')
    save(out/'result.json',dict(status='passed',workspace=totals,production_runtime_algorithm_changed=False,compile_profile_guard_added=True))
    save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p)) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('MYSQL_DRIVER_PROFILE_REGRESSION_PASS '+str(out),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);run(parser.parse_args().packet.resolve())
