"""Compile actual faulty string-function implementations in an isolated workspace."""
import hashlib,json,os,re,shutil,subprocess,time,tomllib,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/mysql-string-functions'/('source-controls_'+token);out.mkdir()
    work=Path('E:/codex-builds')/('string-controls-'+token);work.mkdir()
    retained=work/'retained';retained.mkdir()
    target=work/'seata_at';shutil.copytree(ROOT/'crates/seata_at',target)
    def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
    root_inputs={p.relative_to(ROOT).as_posix():sha(p) for p in (ROOT/'crates/seata_at').rglob('*') if p.is_file()};save(out/'source-inputs.json',root_inputs)
    manifest=(ROOT/'Cargo.toml').read_text(encoding='utf-8');manifest=re.sub(r'^members = .*$','members = ["seata_at"]',manifest,flags=re.M)
    for patch in tomllib.loads(manifest)['patch']['crates-io'].values():manifest=manifest.replace('path = "'+patch['path']+'"','path = "'+(ROOT/patch['path']).as_posix()+'"')
    (work/'Cargo.toml').write_text(manifest,encoding='utf-8');shutil.copyfile(ROOT/'Cargo.lock',work/'Cargo.lock')
    adapter=(target/'Cargo.toml').read_text(encoding='utf-8');adapter=re.sub(r'path = "\.\./([^"]+)"',lambda m:'path = "'+(ROOT/'crates'/m[1]).as_posix()+'"',adapter);(target/'Cargo.toml').write_text(adapter,encoding='utf-8')
    shutil.copyfile(work/'Cargo.toml',out/'workspace.Cargo.toml');shutil.copyfile(target/'Cargo.toml',out/'adapter.Cargo.toml')
    files=['src/mysql/mysql_scalar_function.rs','src/mysql/base_mysql_recognizer.rs']
    sources={f:(target/f).read_text(encoding='utf-8') for f in files}
    controls=[('omit_concat',files[0],'"CONCAT" => (1..=16).contains(&count),','"CONCAT" => false,','string_functions_preserve_all_assignment_and_predicate_bindings'),
        ('accept_wrong_arity',files[0],'"REPLACE" => count == 3,','"REPLACE" => count <= 4,','string_functions_reject_unapproved_shapes_and_hidden_side_effects'),
        ('accept_oversize_concat',files[0],'"CONCAT" => (1..=16).contains(&count),','"CONCAT" => (1..=17).contains(&count),','string_functions_reject_unapproved_shapes_and_hidden_side_effects'),
        ('skip_arguments',files[1],'Self::expression(argument, parameters, depth + 1, qualifier)?;','let _ = argument;','string_functions_reject_unapproved_shapes_and_hidden_side_effects')]
    commands=[];observations=[]
    for version in ['1.99.0','1.85.0']:
        env=os.environ|dict(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_TARGET_DIR=str(ROOT.parent/('.seata-axum-controls-'+version)),TEMP='D:/Temp',TMP='D:/Temp',CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
        def run(label,args):
            result=subprocess.run(list(map(str,args)),cwd=work,env=env,capture_output=True,timeout=300)
            (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr)
            commands.append(dict(label=label,argv=list(map(str,args)),exit_code=result.returncode));save(out/'commands.json',commands);return result
        base=['cargo','+'+version,'test','--manifest-path',work/'Cargo.toml','--offline','-p','seata-at','--test','mysql_string_functions']
        for file,source in sources.items():(target/file).write_text(source,encoding='utf-8')
        baseline=run(version+'-baseline',base);assert baseline.returncode==0 and b'3 passed; 0 failed;' in baseline.stdout
        for name,file,before,after,test in controls:
            for path,source in sources.items():(target/path).write_text(source,encoding='utf-8')
            assert before in sources[file],name
            altered=sources[file].replace(before,after)
            (target/file).write_text(altered,encoding='utf-8');(out/(version+'-'+name+'.rs')).write_text(altered,encoding='utf-8')
            result=run(version+'-'+name,base+['--locked','--message-format=json','--',test,'--exact','--nocapture'])
            assert result.returncode==101 and b'test result: FAILED. 0 passed; 1 failed;' in result.stdout and b'error[E' not in result.stderr,(name,result.stderr[-2000:])
            artifacts=[json.loads(line) for line in result.stdout.splitlines() if line.startswith(b'{')]
            binary,=[Path(row['executable']) for row in artifacts if row.get('executable') and row['target']['name']=='mysql_string_functions']
            copy=retained/(version+'-'+name+'.exe');shutil.copyfile(binary,copy)
            observations.append(dict(Rust=version,control=name,test=test,binary=str(copy),sha256=sha(copy),runtime_assertion_rejected=True))
    assert root_inputs=={name:sha(ROOT/name) for name in root_inputs}
    save(out/'result.json',dict(status='passed',baseline_each=3,source_controls_rejected=8,cases=observations,root_source_unchanged=True,whole_plan_complete=False))
    shutil.copyfile(__file__,out/'executed-runner.py');save(out/'catalog.json',{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'})
    print(out,flush=True)


if __name__=='__main__':main()
