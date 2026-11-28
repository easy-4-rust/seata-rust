"""Verify configured native clients, feature boundaries and an executable strict-schema counterexample."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from java_writer_jdbc_profile_tc import ROOT, need, save, sha
from validate_config_mysql import verify


def run(packet):
    verify(packet, True)
    out=packet/'regression';out.mkdir(exist_ok=False)
    frozen={r['path']:r['sha256'] for r in json.loads((packet/'source-inputs.json').read_bytes())}
    frozen[Path(__file__).relative_to(ROOT).as_posix()]=sha(Path(__file__))
    save(out/'source-inputs.json',frozen);shutil.copyfile(__file__,out/'configuration_regression.py')
    red=packet/'api-absence';red.mkdir()
    for name in ['config-api-1.85.log','readiness-api-1.85.log']:
        shutil.copyfile(Path('D:/codex-builds/client-configuration-red')/name,red/name)
    work=Path('D:/codex-builds')/('configuration-counterexample-'+packet.name);work.mkdir(exist_ok=False)
    candidate=work/'workspace';client=candidate/'crates/seata_client'
    shutil.copytree(ROOT/'crates/seata_client',client)
    for name in ['session_peer.rs','tls_peer.rs']:
        target=candidate/'crates/seata_transport/tests/support'/name;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/'crates/seata_transport/tests/support'/name,target)
    manifest=(ROOT/'Cargo.toml').read_text(encoding='utf-8')
    manifest=re.sub(r'^members = .*$', 'members = ["crates/seata_client"]',manifest,flags=re.M)
    manifest=re.sub(r'^exclude = .*\n','',manifest,flags=re.M).replace('path = "third_party/','path = "'+ROOT.as_posix()+'/third_party/')
    (candidate/'Cargo.toml').write_text(manifest,encoding='utf-8')
    manifest=(client/'Cargo.toml').read_text(encoding='utf-8').replace('path = "../','path = "'+ROOT.as_posix()+'/crates/')
    manifest=re.sub(r'\[dev-dependencies\]\n.*?(?=\n\[lints\])',
        '[dev-dependencies]\ntokio = { workspace = true, features = ["test-util"] }\nseata-protocol = { path = "'+ROOT.as_posix()+'/crates/seata_protocol" }\n',manifest,flags=re.S)
    manifest=manifest.replace('experimental_changed_commit = ["seata-db-mysql/experimental_changed_commit"]','experimental_changed_commit = []')
    (client/'Cargo.toml').write_text(manifest,encoding='utf-8');shutil.copyfile(ROOT/'Cargo.lock',candidate/'Cargo.lock')
    document=client/'src/client_config_document.rs';original=document.read_text(encoding='utf-8')
    need(original.count('#[serde(deny_unknown_fields)]')==1,'Strict-schema mutation anchor differs')
    document.write_text(original.replace('#[serde(deny_unknown_fields)]',''),encoding='utf-8')
    (out/'schema.original.rs').write_text(original,encoding='utf-8')
    counter_inputs=[]
    for path in sorted(candidate.rglob('*')):
        if path.is_file() and path.name!='Cargo.lock':
            target=out/'counterexample'/path.relative_to(candidate);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target)
            counter_inputs.append(dict(path=str(path),snapshot=target.relative_to(out).as_posix(),sha256=sha(path)))
    save(out/'counterexample-inputs.json',counter_inputs)
    env=os.environ|dict(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),TEMP='D:/Temp',TMP='D:/Temp',
        CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[]
    def command(label,argv,expected=0,cwd=ROOT):
        print(label,flush=True)
        result=subprocess.run(list(map(str,argv)),cwd=cwd,env=env,capture_output=True,timeout=1200,creationflags=subprocess.CREATE_NO_WINDOW)
        (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr)
        commands.append(dict(label=label,argv=list(map(str,argv)),exit_code=result.returncode,cwd=str(cwd),target=env['CARGO_TARGET_DIR']))
        save(out/'commands.json',commands)
        need(result.returncode==expected,label+': '+(result.stdout+result.stderr)[-3500:].decode(errors='replace'))
        return result.stdout
    for version in ['1.99','1.85']:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
        base=['cargo','+'+version+'.0']
        command(version+'-workspace',base+['test','--offline','--locked','--workspace','--all-features'])
        command(version+'-clippy',base+['clippy','--offline','--locked','-p','seata-client','--all-targets','--all-features','--','-D','warnings'])
        command(version+'-default',base+['test','--offline','--locked','-p','seata-client','--no-default-features'])
        command(version+'-config-only',base+['test','--offline','--locked','-p','seata-client','--no-default-features','--features','config'])
        command(version+'-config-only-clippy',base+['clippy','--offline','--locked','-p','seata-client','--no-default-features','--features','config','--all-targets','--','-D','warnings'])
        env['CARGO_TARGET_DIR']=str(work/('target-'+version))
        raw=command(version+'-non-strict',base+['test','--offline','--manifest-path',candidate/'Cargo.toml','-p','seata-client','--features','config',
            '--test','configuration','unknown_duplicate_trailing_and_inline_secrets_are_rejected_without_echoing_values','--','--exact'],expected=101,cwd=candidate)
        need(b'test result: FAILED. 0 passed; 1 failed;' in raw and b'called `Result::unwrap_err()` on an `Ok` value' in raw,
            'Counterexample did not demonstrate acceptance of an unknown configuration field')
    command('default-normal-tree',['cargo','+1.99.0','tree','--offline','--locked','-p','seata-client','--edges','normal'])
    command('config-normal-tree',['cargo','+1.99.0','tree','--offline','--locked','-p','seata-client','--features','config,tls','--edges','normal'])
    shutil.copyfile(candidate/'Cargo.lock',out/'counterexample.Cargo.lock')
    need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Production/regression source drift')
    need(all(sha(Path(r['path']))==r['sha256'] for r in counter_inputs),'Isolated source changed during execution')
    save(out/'source-end.json',frozen)
    save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p))
        for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    verify_regression(packet)


def totals(path):
    groups=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',path.read_bytes())
    return [sum(int(g[i]) for g in groups) for i in range(3)]


def verify_regression(packet):
    verify(packet,True)
    out=packet/'regression'
    need(sha(Path(__file__))==sha(out/'configuration_regression.py'),'Regression tool differs')
    frozen=json.loads((out/'source-inputs.json').read_bytes())
    need(frozen==json.loads((out/'source-end.json').read_bytes()),'Regression source end differs')
    for name,digest in frozen.items():need(sha(ROOT/name)==digest,'Source changed: '+name)
    for row in json.loads((out/'counterexample-inputs.json').read_bytes()):
        need(sha(Path(row['path']))==row['sha256']==sha(out/row['snapshot']),'Isolated executed source differs')
    commands=json.loads((out/'commands.json').read_bytes());by_label={r['label']:r for r in commands}
    need(len(commands)==len(by_label)==14,'Feature/counterexample command coverage differs')
    for version in ['1.99','1.85']:
        need(totals(out/(version+'-workspace.stdout'))==[887,0,422],'Full workspace count differs')
        need(totals(out/(version+'-default.stdout'))==[10,0,0],'Default feature coverage differs')
        need(totals(out/(version+'-config-only.stdout'))==[17,0,0],'Config without TLS coverage differs')
        need(by_label[version+'-workspace']['argv']==['cargo','+'+version+'.0','test','--offline','--locked','--workspace','--all-features'],'Workspace scope differs')
        for suffix in ['clippy','config-only-clippy']:
            need(by_label[version+'-'+suffix]['argv'][-3:]==['--','-D','warnings'],'Strict feature Clippy missing')
        need(b'test result: FAILED. 0 passed; 1 failed;' in (out/(version+'-non-strict.stdout')).read_bytes(),'Executable strict-schema counterexample absent')
        need(by_label[version+'-non-strict']['target'].startswith('D:'),'Counterexample shared production cache')
    need(all(row['exit_code']==(101 if row['label'].endswith('-non-strict') else 0) for row in commands),'Unexpected command exit')
    for name in ['default-normal-tree','config-normal-tree']:
        tree=(out/(name+'.stdout')).read_bytes()
        need(not re.search(rb'\b(sqlx|rbatis|rbdc|sea-orm|seata-db-mysql|time) v\d',tree),'Client acquired a database/ORM/time dependency')
    need(b'serde_json v' not in (out/'default-normal-tree.stdout').read_bytes() and b'serde_json v1.0.140' in (out/'config-normal-tree.stdout').read_bytes(),'Optional JSON boundary differs')
    need('no `ClientConfig` in the root' in (packet/'api-absence/config-api-1.85.log').read_text(encoding='utf-8'),'Initial API absence evidence differs')
    print('CONFIGURATION_REGRESSIONS_VERIFIED '+sha(packet/'catalog.json'),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('--verify-only',action='store_true')
    args=parser.parse_args();(verify_regression if args.verify_only else run)(args.packet)
