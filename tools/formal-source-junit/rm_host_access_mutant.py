"""Build an isolated real host that bypasses access verification; require HTTP rejection."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import uuid
from java_writer_jdbc_profile_tc import ROOT, need, put, save, sha
import native_rm_host_recovery as native


def run(versions):
    stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/mysql-rm-host-access-mutant'/stamp
    work=Path('D:/codex-builds')/('rm-host-access-mutant-'+stamp)
    out.mkdir(parents=True);work.mkdir(parents=True)
    print('ACCESS_MUTANT '+str(out),flush=True)
    clone=work/'source';clone.mkdir()
    manifest=(ROOT/'Cargo.toml').read_text()
    manifest=re.sub(r'path = "(third_party/[^"]+)"',lambda m:'path = "'+(ROOT/m[1]).as_posix()+'"',manifest)
    put(clone/'Cargo.toml',manifest);put(clone/'Cargo.lock',(ROOT/'Cargo.lock').read_bytes())
    shutil.copytree(ROOT/'crates',clone/'crates')
    shutil.copytree(ROOT/'examples/mysql_rm_host',clone/'examples/mysql_rm_host')
    source=clone/'examples/mysql_rm_host/src/host_database_health.rs'
    old='source.verify_at_rm_access(profile, plan).await'
    value=source.read_text();need(value.count(old)==1,'Mutation location differs')
    source.write_text(value.replace(old,'{ let _ = plan; source.verify_at_binding(profile).await }'),encoding='utf-8')
    put(out/'original.rs',(ROOT/'examples/mysql_rm_host/src/host_database_health.rs').read_bytes())
    put(out/'mutated.rs',source.read_bytes())
    results=[]
    for version in versions:
        target=work/('target-'+version)
        env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_TARGET_DIR=str(target),CARGO_BUILD_JOBS='2',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0')
        argv=['cargo','+'+version+'.0','build','--offline','--locked','--manifest-path',str(clone/'Cargo.toml'),'-p','seata-mysql-rm-host']
        compiled=subprocess.run(argv,cwd=work,env=env,capture_output=True,timeout=1200,creationflags=subprocess.CREATE_NO_WINDOW)
        put(out/(version+'-build.stdout'),compiled.stdout);put(out/(version+'-build.stderr'),compiled.stderr)
        need(compiled.returncode==0,'Real access mutant failed to compile')
        binary=target/'debug/seata-mysql-rm-host.exe';replacement=binary.read_bytes()
        before=set((ROOT/'docs/phase-2/evidence/mysql-rm-host-access-health').iterdir())
        forwarded=native.put;substitutions=[]
        def substitute(path,data):
            if Path(path).name=='host-'+version+'.exe':
                substitutions.append(str(path));return forwarded(path,replacement)
            return forwarded(path,data)
        native.put=substitute
        error=None
        try:native.run([version],['commit'],database_tls=True,least_privilege=True,access_health=True)
        except ValueError as caught:error=str(caught)
        finally:native.put=forwarded
        packets=set((ROOT/'docs/phase-2/evidence/mysql-rm-host-access-health').iterdir())-before
        need(len(packets)==1 and len(substitutions)==1,'Counterexample fixture/binary substitution differs')
        packet=packets.pop()
        need(error=='Actual readiness did not reach 503','Mutant was accepted or failed for unrelated reason: '+str(error))
        facts=dict(version=version,status='rejected',reason=error,binary=dict(path=str(binary),sha256=sha(binary)),packet=packet.relative_to(ROOT).as_posix(),production_source_untouched=True,mutation='replace access verification with binding-only verification')
        save(packet/'counterexample.json',facts)
        save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p)) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
        results.append(facts);save(out/'results.json',results)
    need(sha(ROOT/'examples/mysql_rm_host/src/host_database_health.rs')==sha(out/'original.rs'),'Production source drift during mutation')
    save(out/'result.json',dict(status='passed',versions=versions,real_source_mutant=True,expected_failure='Actual readiness did not reach 503'))
    save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('ACCESS_MUTANT_REJECTED '+str(out),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--versions',default='1.99,1.85');run(parser.parse_args().versions.split(','))
