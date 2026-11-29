"""Run dual-toolchain regressions and an isolated scalar-admission removal counterexample."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from java_writer_jdbc_profile_tc import ROOT,need,save,sha
from validate_native_sql_matrix import verify


def run(packet,original_packet):
    verify(packet,True);verify(original_packet,True)
    out=packet/'regression';out.mkdir(exist_ok=False)
    frozen={r['path']:r['sha256'] for r in json.loads((packet/'source-inputs.json').read_bytes())}
    frozen[Path(__file__).relative_to(ROOT).as_posix()]=sha(Path(__file__))
    save(out/'source-inputs.json',frozen)
    save(out/'original-matrix.json',dict(path=original_packet.relative_to(ROOT).as_posix(),catalog_sha256=sha(original_packet/'catalog.json'),globals=192))
    shutil.copytree(Path('D:/codex-builds/scalar-function-red'),out/'initial-red')
    candidate=Path('D:/codex-builds')/('scalar-counterexample-'+packet.name)/'workspace'
    package=candidate/'crates/seata_at';shutil.copytree(ROOT/'crates/seata_at',package)
    manifest=(ROOT/'Cargo.toml').read_text(encoding='utf-8')
    manifest=re.sub(r'^members = .*$', 'members = ["crates/seata_at"]',manifest,flags=re.M)
    manifest=re.sub(r'^exclude = .*\n','',manifest,flags=re.M).replace('path = "third_party/','path = "'+ROOT.as_posix()+'/third_party/')
    (candidate/'Cargo.toml').write_text(manifest,encoding='utf-8')
    manifest=(package/'Cargo.toml').read_text(encoding='utf-8').replace('path = "../','path = "'+ROOT.as_posix()+'/crates/')
    (package/'Cargo.toml').write_text(manifest,encoding='utf-8');shutil.copyfile(ROOT/'Cargo.lock',candidate/'Cargo.lock')
    source=package/'src/mysql/base_mysql_recognizer.rs';text=source.read_text(encoding='utf-8')
    start=text.index('            Expr::Function(function) if qualifier.is_some() => {')
    end=text.index('            Expr::IsNull(value)',start)
    (out/'base.original.rs').write_text(text,encoding='utf-8')
    source.write_text(text[:start]+text[end:],encoding='utf-8')
    shutil.copytree(candidate,out/'counterexample')
    counter={p.relative_to(candidate).as_posix():sha(p) for p in candidate.rglob('*') if p.is_file() and p.name!='Cargo.lock'}
    save(out/'counterexample-inputs.json',counter)
    env=os.environ|dict(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),TEMP='D:/Temp',TMP='D:/Temp',
        CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[];totals={}
    for version in ['1.99','1.85']:
        base=['cargo','+'+version+'.0'];env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
        strict=base+['clippy','--offline','--locked']
        for package_name in ['seata-at','seata-db-mysql','seata-orm-seaorm','seata-orm-rbatis','seata-client']:strict+=['-p',package_name]
        strict+=['--all-targets','--all-features','--','-D','warnings']
        for name,args in [('workspace',base+['test','--offline','--locked','--workspace','--all-features']),('clippy',strict)]:
            label=version+'-'+name;print(label,flush=True)
            value=subprocess.run(args,cwd=ROOT,env=env,capture_output=True,timeout=1200,creationflags=subprocess.CREATE_NO_WINDOW)
            (out/(label+'.stdout')).write_bytes(value.stdout);(out/(label+'.stderr')).write_bytes(value.stderr)
            commands.append(dict(label=label,argv=args,exit_code=value.returncode));save(out/'commands.json',commands)
            need(value.returncode==0,label+': '+(value.stdout+value.stderr)[-3500:].decode(errors='replace'))
            if name=='workspace':
                rows=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored',value.stdout)
                counts=[sum(int(row[i]) for row in rows) for i in range(3)];need(counts==[899,0,424],'Workspace counts differ');totals[version]=counts
        env['CARGO_TARGET_DIR']=str(candidate.parent/('target-'+version))
        args=base+['test','--offline','-p','seata-at','--test','mysql_scalar_functions']
        label=version+'-no-scalar-admission';print(label,flush=True)
        value=subprocess.run(args,cwd=candidate,env=env,capture_output=True,timeout=600,creationflags=subprocess.CREATE_NO_WINDOW)
        (out/(label+'.stdout')).write_bytes(value.stdout);(out/(label+'.stderr')).write_bytes(value.stderr)
        commands.append(dict(label=label,argv=args,cwd=str(candidate),target=env['CARGO_TARGET_DIR'],exit_code=value.returncode));save(out/'commands.json',commands)
        need(value.returncode==101 and b'test result: FAILED. 1 passed; 2 failed;' in value.stdout and b'expression/function/subquery/variable' in value.stdout,'Counterexample did not fail for missing scalar admission')
    reference={row['id']:row for row in json.loads((packet/'java-scalar-function-reference.json').read_bytes())['cases']}
    observations=json.loads((packet/'observations.json').read_bytes())
    need(len(observations)==64 and all(row['phase']['affected_rows']==reference[row['id']]['affected'] for row in observations),'Original Java/Rust affected count differs')
    need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Runtime source drift')
    need(all(sha(candidate/name)==digest for name,digest in counter.items()),'Counterexample source drift')
    shutil.copyfile(candidate/'Cargo.lock',out/'counterexample.final.Cargo.lock')
    save(out/'source-end.json',frozen);save(out/'result.json',dict(status='passed',totals=totals,new_globals=64,original_globals=192,java_affected_comparisons=64))
    save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p)) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('SCALAR_FUNCTION_REGRESSION_PASS '+str(packet),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--evidence',type=Path,required=True);parser.add_argument('--original-matrix',type=Path,required=True)
    args=parser.parse_args();run(args.evidence.resolve(),args.original_matrix.resolve())
