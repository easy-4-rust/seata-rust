"""Compile isolated faulty adapters and require the original runtime assertions to reject them."""
import hashlib,json,os,re,shutil,subprocess,time,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/java-rust-http-axum'/('source-controls_'+token);out.mkdir(parents=True)
    work=Path('E:/codex-builds')/('seata-axum-controls-'+token);work.mkdir(parents=True)
    snapshot=Path('D:/Temp')/('seata-axum-control-binaries-'+token);snapshot.mkdir()
    target=work/'seata_axum';shutil.copytree(ROOT/'crates/seata_axum',target)
    def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
    original={p.relative_to(target).as_posix():p.read_bytes() for p in target.rglob('*') if p.is_file()}
    manifest=(ROOT/'Cargo.toml').read_text(encoding='utf-8');manifest=re.sub(r'^members = .*$', 'members = ["seata_axum"]',manifest,flags=re.M)
    import tomllib
    for value in tomllib.loads(manifest)['patch']['crates-io'].values():manifest=manifest.replace('path = "'+value['path']+'"','path = "'+(ROOT/value['path']).as_posix()+'"')
    (work/'Cargo.toml').write_text(manifest,encoding='utf-8');shutil.copyfile(ROOT/'Cargo.lock',work/'Cargo.lock')
    text=(target/'Cargo.toml').read_text(encoding='utf-8').replace('path = "../seata_tm"','path = "'+(ROOT/'crates/seata_tm').as_posix()+'"')
    (target/'Cargo.toml').write_text(text,encoding='utf-8');shutil.copyfile(work/'Cargo.toml',out/'workspace.Cargo.toml');shutil.copyfile(target/'Cargo.toml',out/'adapter.Cargo.toml')
    source={n:b.decode('utf-8').replace('\r\n','\n') for n,b in original.items() if n.endswith('.rs')}
    scope='Ok(RootContext::scope(context, async move { next.run(request).await }).await)'
    first='''headers
                .iter()
                .map(|(name, value)| (name.as_str(), value.as_bytes()))'''
    assert source['src/at_context_middleware.rs'].count(scope)==1
    assert source['src/http_xid_headers.rs'].count(first)==1
    controls=[('skip_scope','inbound_identity_is_participant_and_missing_header_clears_parent',{'src/at_context_middleware.rs':lambda s:s.replace(scope,'let _ = context; Ok(next.run(request).await)')}),
        ('inherit_missing_identity','inbound_identity_is_participant_and_missing_header_clears_parent',{'src/at_context_middleware.rs':lambda s:s.replace(scope,'if context.is_none() { Ok(next.run(request).await) } else { '+scope+' }')}),
        ('select_first_duplicate','duplicate_identity_is_rejected_before_business_and_without_echo',{'src/http_xid_headers.rs':lambda s:s.replace(first,'headers.keys().filter_map(|name| headers.get(name).map(|value| (name.as_str(), value.as_bytes())))')}),
        ('keep_stale_outbound','outbound_replaces_all_old_values_and_preserves_other_duplicates',{'src/http_xid_headers.rs':lambda s:s.replace('headers.remove("tx_xid");','').replace('headers.insert("tx_xid", value);','headers.append("tx_xid", value);')})]
    commands=[];results=[];root_source={str(p.relative_to(ROOT)):sha(p) for p in (ROOT/'crates/seata_axum').rglob('*') if p.is_file()}
    def command(label,argv,env):
        value=subprocess.run(argv,cwd=work,env=env,capture_output=True,timeout=240)
        (out/(label+'.stdout')).write_bytes(value.stdout);(out/(label+'.stderr')).write_bytes(value.stderr)
        commands.append(dict(label=label,argv=argv,exit_code=value.returncode));save(out/'commands.json',commands);return value
    for version in ['1.99.0','1.85.0']:
        env=os.environ|dict(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_TARGET_DIR=str(ROOT.parent/('.seata-axum-controls-'+version)),
            TEMP='D:/Temp',TMP='D:/Temp',CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
        compiler=command(version+'-compiler',['rustc','+'+version,'-Vv'],env);assert compiler.returncode==0 and compiler.stdout.startswith(('rustc '+version+' ').encode())
        for name,text in source.items():(target/name).write_text(text,encoding='utf-8')
        base=['cargo','+'+version,'test','--offline','--manifest-path',str(work/'Cargo.toml'),'-p','seata-axum','--test','propagation']
        baseline=command(version+'-baseline',base,env);assert baseline.returncode==0 and b'10 passed; 0 failed;' in baseline.stdout
        for name,test,changes in controls:
            for relative,text in source.items():(target/relative).write_text(text,encoding='utf-8')
            for relative,change in changes.items():
                altered=change(source[relative]);assert altered!=source[relative];(target/relative).write_text(altered,encoding='utf-8')
                saved=out/(version+'-'+name+'-'+Path(relative).name);saved.write_text(altered,encoding='utf-8')
            value=command(version+'-'+name,base+['--locked','--message-format=json','--',test,'--exact','--nocapture'],env)
            assert value.returncode==101 and b'test result: FAILED. 0 passed; 1 failed;' in value.stdout and b'error[E' not in value.stderr,(name,value.stderr[-1500:])
            rows=[json.loads(line) for line in value.stdout.splitlines() if line.startswith(b'{')]
            artifact,=[Path(row['executable']) for row in rows if row.get('executable') and row['target']['name']=='propagation']
            retained=snapshot/(version+'-'+name+'.exe');shutil.copyfile(artifact,retained)
            results.append(dict(Rust=version,control=name,test=test,rejected_by_runtime_assertion=True,binary=str(retained),sha256=sha(retained),mutated_sources={p:sha(target/p) for p in changes}))
            print(version,name,'runtime rejected',flush=True)
    assert root_source=={str(p.relative_to(ROOT)):sha(p) for p in (ROOT/'crates/seata_axum').rglob('*') if p.is_file()}
    save(out/'source-inputs.json',root_source);shutil.copyfile(__file__,out/'runner.py')
    save(out/'result.json',dict(status='passed',baseline_each=10,source_controls_rejected=8,cases=results,root_source_unchanged=True,whole_plan_complete=False))
    save(out/'catalog.json',{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'})
    print(out,flush=True)


if __name__=='__main__':main()
