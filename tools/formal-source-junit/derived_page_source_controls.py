"""Compile faulty sealed AST page templates and run the original target assertions."""
import hashlib,json,os,re,shutil,subprocess,time,tomllib,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/rbatis-derived-pagination'/('core-controls_'+token);out.mkdir()
    work=Path('E:/codex-builds')/('seata-page-template-controls-'+token);work.mkdir()
    retained=Path('D:/Temp')/('seata-page-template-binaries-'+token);retained.mkdir()
    target=work/'seata_at';shutil.copytree(ROOT/'crates/seata_at',target)
    def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
    root_inputs={p.relative_to(ROOT).as_posix():sha(p) for p in (ROOT/'crates/seata_at').rglob('*') if p.is_file()};save(out/'source-inputs.json',root_inputs)
    manifest=(ROOT/'Cargo.toml').read_text(encoding='utf-8');manifest=re.sub(r'^members = .*$','members = ["seata_at"]',manifest,flags=re.M)
    for patch in tomllib.loads(manifest)['patch']['crates-io'].values():manifest=manifest.replace('path = "'+patch['path']+'"','path = "'+(ROOT/patch['path']).as_posix()+'"')
    (work/'Cargo.toml').write_text(manifest,encoding='utf-8');shutil.copyfile(ROOT/'Cargo.lock',work/'Cargo.lock')
    adapter=(target/'Cargo.toml').read_text(encoding='utf-8');adapter=re.sub(r'path = "\.\./([^"]+)"',lambda match:'path = "'+(ROOT/'crates'/match[1]).as_posix()+'"',adapter);(target/'Cargo.toml').write_text(adapter,encoding='utf-8')
    shutil.copyfile(work/'Cargo.toml',out/'workspace.Cargo.toml');shutil.copyfile(target/'Cargo.toml',out/'adapter.Cargo.toml')
    source=(target/'src/my_sql_page_template.rs').read_text(encoding='utf-8')
    needles=['parameter_order.swap(len - 2, len - 1);','self.original.validate(&ordered)?;','let comma = Self::verify_original(&tokens, &statement, &dialect)?;','if matches!(args.args.as_slice(),']
    assert all(source.count(needle)==1 for needle in needles)
    controls=[('wrong_parameter_order','comma_parameters_preserve_mysql_offset_then_count_semantics',needles[0],'let _ = len;'),
        ('drop_unvalidated_bounds','counting_drops_only_ast_clauses_and_preserves_literal_keywords',needles[1],''),
        ('accept_token_loss','unsafe_template_shapes_and_parser_token_loss_are_still_rejected',needles[2],'let comma = matches!(&statement, Statement::Query(query) if query.limit.is_some() && query.offset.is_some());'),
        ('omit_count_one','count_one_is_normalized_only_in_the_explicit_template_plan',needles[3],'if false && matches!(args.args.as_slice(),')]
    controls.append(('omit_inner_reorder','derived_comma_count_preserves_inner_window_and_mysql_binding_order','let pagination = Self::pagination_query(query);','let pagination = Some(query.as_ref());'))
    commands=[];observations=[]
    for version in ['1.99.0','1.85.0']:
        env=os.environ|dict(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_TARGET_DIR=str(ROOT.parent/('.seata-axum-controls-'+version)),TEMP='D:/Temp',TMP='D:/Temp',CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
        def run(label,args):
            result=subprocess.run(list(map(str,args)),cwd=work,env=env,capture_output=True,timeout=300)
            (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr)
            commands.append(dict(label=label,argv=list(map(str,args)),exit_code=result.returncode));save(out/'commands.json',commands);return result
        base=['cargo','+'+version,'test','--manifest-path',work/'Cargo.toml','--offline','-p','seata-at','--test','mysql_page_templates']
        (target/'src/my_sql_page_template.rs').write_text(source,encoding='utf-8')
        baseline=run(version+'-baseline',base);assert baseline.returncode==0 and b'9 passed; 0 failed;' in baseline.stdout
        for name,test,before,after in controls:
            altered=source.replace(before,after);(target/'src/my_sql_page_template.rs').write_text(altered,encoding='utf-8');(out/(version+'-'+name+'.rs')).write_text(altered,encoding='utf-8')
            result=run(version+'-'+name,base+['--locked','--message-format=json','--',test,'--exact','--nocapture'])
            assert result.returncode==101 and b'test result: FAILED. 0 passed; 1 failed;' in result.stdout and b'error[E' not in result.stderr,(name,result.stderr[-2000:])
            artifacts=[json.loads(line) for line in result.stdout.splitlines() if line.startswith(b'{')]
            binary,=[Path(row['executable']) for row in artifacts if row.get('executable') and row['target']['name']=='mysql_page_templates'];copy=retained/(version+'-'+name+'.exe');shutil.copyfile(binary,copy)
            observations.append(dict(Rust=version,control=name,test=test,binary=str(copy),sha256=sha(copy),runtime_assertion_rejected=True))
    assert root_inputs=={name:sha(ROOT/name) for name in root_inputs}
    save(out/'result.json',dict(status='passed',baseline_each=9,source_controls_rejected=10,cases=observations,root_source_unchanged=True,whole_plan_complete=False))
    shutil.copyfile(__file__,out/'executed-runner.py');save(out/'catalog.json',{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'})
    print(out,flush=True)


if __name__=='__main__':main()
