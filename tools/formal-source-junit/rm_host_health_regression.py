"""Current workspaces, feature boundaries and isolated removal of dependency admission."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from java_writer_jdbc_profile_tc import ROOT, need, save, sha
from validate_rm_host import verify
from validate_rm_host_recovery import verify as verify_recovery


def run(packet,tls_packet):
    verify(packet);verify_recovery(tls_packet)
    out=packet/'regression';out.mkdir(exist_ok=False)
    frozen=json.loads((packet/'source-inputs.json').read_bytes())
    frozen[Path(__file__).relative_to(ROOT).as_posix()]=sha(Path(__file__))
    save(out/'source-inputs.json',frozen)
    save(out/'database-tls-regression.json',dict(path=tls_packet.relative_to(ROOT).as_posix(),globals=4,catalog_sha256=sha(tls_packet/'catalog.json')))
    candidate=Path('D:/codex-builds')/('health-counterexample-'+packet.name)/'workspace'
    package=candidate/'crates/seata_observability'
    shutil.copytree(ROOT/'crates/seata_observability',package)
    for directory in ['seata_client','seata_transport']:
        shutil.copytree(ROOT/('crates/'+directory+'/tests'),candidate/('crates/'+directory+'/tests'))
    manifest=(ROOT/'Cargo.toml').read_text(encoding='utf-8')
    manifest=re.sub(r'^members = .*$', 'members = ["crates/seata_observability"]',manifest,flags=re.M)
    manifest=re.sub(r'^exclude = .*\n','',manifest,flags=re.M).replace('path = "third_party/','path = "'+ROOT.as_posix()+'/third_party/')
    (candidate/'Cargo.toml').write_text(manifest,encoding='utf-8')
    manifest=(package/'Cargo.toml').read_text(encoding='utf-8').replace('path = "../','path = "'+ROOT.as_posix()+'/crates/')
    (package/'Cargo.toml').write_text(manifest,encoding='utf-8');shutil.copyfile(ROOT/'Cargo.lock',candidate/'Cargo.lock')
    path=package/'src/readiness_monitor.rs';original=path.read_text(encoding='utf-8')
    fragment='''
            && self
                .dependencies
                .iter()
                .all(crate::ReadinessDependency::is_ready)'''
    need(original.count(fragment)==1,'Dependency gate removal point differs')
    path.write_text(original.replace(fragment,''),encoding='utf-8')
    shutil.copytree(candidate,out/'counterexample')
    counter={p.relative_to(candidate).as_posix():sha(p) for p in candidate.rglob('*') if p.is_file() and p.name!='Cargo.lock'}
    save(out/'counterexample-inputs.json',counter)
    env=os.environ|dict(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),TEMP='D:/Temp',TMP='D:/Temp',
        CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[];totals={}
    for version in ['1.99','1.85']:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
        base=['cargo','+'+version+'.0']
        for name,args in [
            ('workspace',base+['test','--offline','--locked','--workspace','--all-features']),
            ('host-clippy',base+['clippy','--offline','--locked','-p','seata-mysql-rm-host','--all-targets','--','-D','warnings']),
            ('observability-clippy',base+['clippy','--offline','--locked','-p','seata-observability','--all-targets','--all-features','--','-D','warnings']),
            ('observability-default',base+['check','--offline','--locked','-p','seata-observability','--all-targets']),
            ('normal-host-tree',base+['tree','--offline','--locked','-p','seata-mysql-rm-host','--edges','features'])]:
            label=version+'-'+name;print(label,flush=True)
            result=subprocess.run(args,cwd=ROOT,env=env,capture_output=True,timeout=1200,creationflags=subprocess.CREATE_NO_WINDOW)
            (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr)
            commands.append(dict(label=label,argv=args,exit_code=result.returncode));save(out/'commands.json',commands)
            need(result.returncode==0,label+': '+(result.stdout+result.stderr)[-3000:].decode(errors='replace'))
            if name=='workspace':
                rows=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored',result.stdout)
                counts=[sum(int(row[i]) for row in rows) for i in range(3)]
                need(counts==[911,0,425],'Unexpected workspace counts');totals[version]=counts
            if name=='normal-host-tree':need(b'experimental_changed_commit' not in result.stdout,'Normal host enabled business COMMIT')
        env['CARGO_TARGET_DIR']=str(candidate.parent/('target-'+version))
        args=base+['test','--offline','-p','seata-observability','--features','client_readiness','--test','client_health']
        print(version+'-counterexample',flush=True)
        result=subprocess.run(args,cwd=candidate,env=env,capture_output=True,timeout=600,creationflags=subprocess.CREATE_NO_WINDOW)
        (out/(version+'-counterexample.stdout')).write_bytes(result.stdout);(out/(version+'-counterexample.stderr')).write_bytes(result.stderr)
        commands.append(dict(label=version+'-counterexample',argv=args,cwd=str(candidate),target=env['CARGO_TARGET_DIR'],exit_code=result.returncode));save(out/'commands.json',commands)
        need(result.returncode==101 and b'test result: FAILED. 4 passed; 2 failed;' in result.stdout
            and b'dependencies_compose_recover_and_cannot_override_drain' in result.stdout
            and b'expired_dependency_returns_503_while_client_stays_registered' in result.stdout,'Removed dependency gate did not fail for target behavior')
    need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Runtime source drift')
    need(all(sha(candidate/name)==digest for name,digest in counter.items()),'Counterexample source drift')
    shutil.copyfile(candidate/'Cargo.lock',out/'counterexample.final.Cargo.lock')
    save(out/'source-end.json',frozen);save(out/'result.json',dict(status='passed',totals=totals,process_cases=20,tls_globals=4,counterexample_failed_tests=2))
    save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p)) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('HOST_DATABASE_HEALTH_REGRESSION_PASS '+str(packet),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--evidence',type=Path,required=True);parser.add_argument('--database-tls',type=Path,required=True)
    args=parser.parse_args();run(args.evidence.resolve(),args.database_tls.resolve())
