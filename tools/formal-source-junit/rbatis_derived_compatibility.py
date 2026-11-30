"""Real MySQL pagination overlap, compiled faulty sources and native GNU qualification."""
import hashlib,json,os,re,shutil,socket,subprocess,time,uuid,zipfile
from pathlib import Path
import tomllib
ROOT=Path(__file__).resolve().parents[2]
MYSQL='sha256:a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902'
UBUNTU='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/rbatis-derived-pagination'/('compatibility_'+token);out.mkdir()
    work=Path('E:/codex-builds')/('seata-page-sequence-'+token);work.mkdir()
    data=work/'mysql';data.mkdir();retained=Path('D:/Temp')/('seata-page-controls-'+token);retained.mkdir()
    env=os.environ|dict(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),TEMP='D:/Temp',TMP='D:/Temp',DOCKER_CONFIG='D:/Temp/seata-docker-config',CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[];observations=[];owned=[]
    def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
    def text_file(p):return p.read_text(encoding='utf-16' if p.read_bytes().startswith(b'\xff\xfe') else 'utf-8-sig')
    def command(label,args,extra=None,cwd=ROOT,expected=0,timeout=240):
        result=subprocess.run(list(map(str,args)),cwd=cwd,env=env|(extra or {}),capture_output=True,timeout=timeout)
        (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr)
        commands.append(dict(label=label,argv=list(map(str,args)),cwd=str(cwd),exit_code=result.returncode));save(out/'commands.json',commands)
        assert result.returncode==expected,(label,result.stderr[-2000:]);return result.stdout
    frozen={p.relative_to(ROOT).as_posix():sha(p) for directory in ['crates','third_party'] for p in (ROOT/directory).rglob('*') if p.is_file()}
    for name in ['Cargo.toml','Cargo.lock','docs/phase-2/rbatis-mysql-contract.md','tools/formal-source-junit/rbatis_derived_compatibility.py']:frozen[name]=sha(ROOT/name)
    save(out/'source-inputs.json',frozen)
    with zipfile.ZipFile(out/'source-inputs.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for name in frozen:archive.write(ROOT/name,name)
    def build(label,version,manifest=ROOT/'Cargo.toml',package='seata-orm-rbatis'):
        target=ROOT.parent/('.seata-target-nodebug' if version=='1.99.0' else '.seata-target-nodebug-185')
        if manifest != ROOT/'Cargo.toml': target=ROOT.parent/('.seata-axum-controls-'+version)
        output=command(label,['cargo','+'+version,'test','--manifest-path',manifest,'--offline','-p',package,'--test','live_page_sequence','--test','live_native_pagination','--test','live_html_pagination','--no-run','--message-format=json'],dict(CARGO_TARGET_DIR=str(target)))
        artifacts={row['target']['name']:Path(row['executable']) for line in output.splitlines() if line.startswith(b'{') for row in [json.loads(line)] if row.get('executable')}
        assert set(artifacts)=={'live_page_sequence','live_native_pagination','live_html_pagination'};return artifacts
    windows={}
    for version in ['1.99.0','1.85.0']:
        for name,path in build(version+'-baseline-build',version).items():
            dest=retained/(version+'-baseline-'+name+'.exe');shutil.copyfile(path,dest);windows[version,name]=dest
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    container=command('create-mysql',['docker','create','--pull=never','--name','seata-sequence-'+token.replace('_','-'),'--label','seata.fixture.owner='+token,'--mount','type=bind,source='+data.as_posix()+',target=/var/lib/mysql','-p','127.0.0.1:'+str(port)+':3306','-e','MYSQL_ROOT_PASSWORD=page_sequence_fixture','-e','MYSQL_ROOT_HOST=%',MYSQL]).decode().strip()
    sql=['docker','exec','-e','MYSQL_PWD=page_sequence_fixture',container,'mysql','-h127.0.0.1','-uroot','-r','-N','-B','-e']
    def schema(label):
        name='p_'+uuid.uuid4().hex[:12];command(label+'-schema',sql+['CREATE DATABASE '+name]);return name
    def run_windows(label,binary,test=None,rejected=False,physical=None):
        database=schema(label);witness=out/(label+'-witness');witness.mkdir()
        args=[binary,'--ignored','--nocapture']+([test,'--exact'] if test else [])
        output=command(label,args,dict(SEATA_MYSQL_PORT=str(port),SEATA_MYSQL_DATABASE=database,SEATA_MYSQL_PASSWORD='page_sequence_fixture',SEATA_RBATIS_PAGE_SEQUENCE_OUT=str(witness),SEATA_HTML_PAGE_OUT=str(witness)),expected=101 if rejected else 0)
        count=1 if test or 'live_native_pagination' in binary.name else 2
        assert (b'test result: FAILED. 0 passed; 1 failed;' if rejected else ('test result: ok. '+str(count)+' passed; 0 failed;').encode()) in output
        physical_rows=None
        if physical:
            table,expected=physical;raw=command(label+'-independent-rows',sql+['SELECT COUNT(*) FROM '+database+'.'+table]);physical_rows=int(raw.strip());assert physical_rows==expected
            if table=='orm_html_pages':assert int(command(label+'-derived-independent-rows',sql+['SELECT COUNT(*) FROM '+database+'.orm_derived_pages']).strip())==4
        observations.append(dict(label=label,platform='Windows',binary=str(binary),sha256=sha(binary),schema=database,rejected=rejected,passed_tests=0 if rejected else count,physical_rows=physical_rows))
    try:
        command('start-mysql',['docker','start',container]);command('ready-mysql',['docker','exec',container,'mysqladmin','-h127.0.0.1','-uroot','-ppage_sequence_fixture','--wait=60','ping'])
        for version in ['1.99.0','1.85.0']:
            run_windows(version+'-native',windows[version,'live_native_pagination'],physical=('orm_page_items',4))
            run_windows(version+'-sequence',windows[version,'live_page_sequence'],physical=('orm_page_sequence',2))
            run_windows(version+'-html',windows[version,'live_html_pagination'],physical=('orm_html_pages',4))
        # 故障源码只存在于隔离 crate 副本，原事务与维护驱动均使用原工作区依赖。
        target=work/'seata_orm_rbatis';shutil.copytree(ROOT/'crates/seata_orm_rbatis',target)
        manifest=(ROOT/'Cargo.toml').read_text(encoding='utf-8');manifest=re.sub(r'^members = .*$', 'members = ["seata_orm_rbatis"]',manifest,flags=re.M)
        for patch in tomllib.loads(manifest)['patch']['crates-io'].values():manifest=manifest.replace('path = "'+patch['path']+'"','path = "'+(ROOT/patch['path']).as_posix()+'"')
        (work/'Cargo.toml').write_text(manifest,encoding='utf-8');shutil.copyfile(ROOT/'Cargo.lock',work/'Cargo.lock')
        adapter=(target/'Cargo.toml').read_text(encoding='utf-8');adapter=re.sub(r'path = "\.\./([^"]+)"',lambda match:'path = "'+(ROOT/'crates'/match[1]).as_posix()+'"',adapter)
        (target/'Cargo.toml').write_text(adapter,encoding='utf-8');shutil.copyfile(work/'Cargo.toml',out/'controls-workspace.Cargo.toml');shutil.copyfile(target/'Cargo.toml',out/'controls-adapter.Cargo.toml')
        sources={p.relative_to(target).as_posix():p.read_text(encoding='utf-8') for p in target.rglob('*.rs')}
        f='src/rbatis_mysql_page_executor.rs';g='src/rbatis_mysql_page_operation.rs'
        reuse='''self.state
                .compare_exchange(expected, busy, Ordering::AcqRel, Ordering::Acquire)
                .map_err(|_| Error::from("pagination overlap or reuse rejected"))?;'''
        finish='''self.state
            .compare_exchange(self.busy, self.next, Ordering::AcqRel, Ordering::Acquire)
            .map_err(|_| rbatis::Error::from("pagination sequence invalidated"))?;'''
        bounds='if !(1..=1024).contains(&request.page_size) || offset.is_none_or(|n| n > 1_000_000) {'
        admission='''if self.engine.pool.get().is_some() || self.engine.intercepts.len() != 1 {'''
        for file,needle in [(f,reuse),(g,finish),(f,bounds),(f,admission)]:assert sources[file].count(needle)==1,(file,needle)
        controls=[('reuse_sequence',f,reuse,'self.state.store(busy, Ordering::Release); let _ = expected;','live_native_pagination','native_page_macro_uses_original_at_transaction',('orm_page_items',3)),
            ('revive_rejected',g,finish,'self.state.store(self.next, Ordering::Release); let _ = self.busy;','live_page_sequence','overlapping_pages_cannot_revive_a_rejected_sequence',('orm_page_sequence',2)),
            ('skip_bounds',f,bounds,'if false && (offset.is_none() || request.page_size == 0) {','live_native_pagination','native_page_macro_uses_original_at_transaction',('orm_page_items',4)),
            ('allow_extra_interceptor',f,admission,'if self.engine.pool.get().is_some() {','live_native_pagination','native_page_macro_uses_original_at_transaction',('orm_page_items',4))]
        for version in ['1.99.0','1.85.0']:
            for relative,source in sources.items():(target/relative).write_text(source,encoding='utf-8')
            isolated=build(version+'-isolated-baseline-build',version,work/'Cargo.toml')
            for name,binary in isolated.items():
                copy=retained/(version+'-isolated-baseline-'+name+'.exe');shutil.copyfile(binary,copy)
                run_windows(version+'-isolated-'+name,copy,physical=('orm_html_pages',4) if name=='live_html_pagination' else ('orm_page_items',4) if name=='live_native_pagination' else ('orm_page_sequence',2))
            for name,file,before,after,test_target,test,physical in controls:
                for relative,source in sources.items():(target/relative).write_text(source,encoding='utf-8')
                altered=sources[file].replace(before,after);(target/file).write_text(altered,encoding='utf-8');(out/(version+'-'+name+'.rs')).write_text(altered,encoding='utf-8')
                artifacts=build(version+'-'+name+'-build',version,work/'Cargo.toml');copy=retained/(version+'-'+name+'.exe');shutil.copyfile(artifacts[test_target],copy)
                run_windows(version+'-'+name,copy,test,rejected=True,physical=physical)
        # GNU 程序实际加入本次 MySQL 的网络命名空间，通过同一回环地址独立执行。
        for short,version in [('199','1.99.0'),('185','1.85.0')]:
            build_file=Path('D:/Temp')/('seata-derived-page-gnu-'+short+'-build.jsonl');rows=[json.loads(line) for line in text_file(build_file).splitlines() if line.startswith('{')]
            assert any(r.get('reason')=='build-finished' and r['success'] for r in rows)
            for name in ['live_native_pagination','live_page_sequence','live_html_pagination']:
                artifact,=[r for r in rows if r.get('executable') and r['target']['name']==name];binary=Path(artifact['executable']);assert binary.read_bytes().startswith(b'\x7fELF\x02\x01')
                markers={m.decode() for m in re.findall(rb'rustc version[^\x00\n]*',binary.read_bytes())};assert len(markers)==1 and next(iter(markers)).startswith('rustc version '+version+' ')
                label=version+'-GNU-'+name;database=schema(label);witness=out/(label+'-witness');witness.mkdir();owned_binary=work/(label+'-binary');owned_binary.mkdir();copy=owned_binary/'test-native';shutil.copyfile(binary,copy)
                args=['docker','create','--pull=never','--name','page-gnu-'+short+'-'+name.replace('_','-')+'-'+token.replace('_','-'),'--label','seata.page-sequence='+token,'--network','container:'+container,'--read-only','--pids-limit','128','--memory','512m','--mount','type=bind,source='+owned_binary.as_posix()+',target=/b,readonly','--mount','type=bind,source='+witness.as_posix()+',target=/w','-e','SEATA_MYSQL_PORT=3306','-e','SEATA_MYSQL_DATABASE='+database,'-e','SEATA_MYSQL_PASSWORD=page_sequence_fixture','-e','SEATA_RBATIS_PAGE_SEQUENCE_OUT=/w','-e','SEATA_HTML_PAGE_OUT=/w','--entrypoint','/b/test-native',UBUNTU,'--ignored','--nocapture']
                native=command(label+'-create',args).decode().strip();owned.append(native)
                inspection=json.loads(command(label+'-initial',['docker','inspect',native]))[0];assert inspection['Image']==UBUNTU and inspection['HostConfig']['NetworkMode']=='container:'+container
                command(label+'-start',['docker','start',native]);assert command(label+'-wait',['docker','wait',native]).strip()==b'0'
                output=command(label+'-logs',['docker','logs',native]);count=1 if name=='live_native_pagination' else 2;assert ('test result: ok. '+str(count)+' passed; 0 failed;').encode() in output
                stopped=json.loads(command(label+'-stopped',['docker','inspect',native]))[0];assert stopped['State']['ExitCode']==0 and not stopped['State']['OOMKilled']
                table,expected=('orm_html_pages',4) if name=='live_html_pagination' else ('orm_page_items',4) if name=='live_native_pagination' else ('orm_page_sequence',2);physical=int(command(label+'-independent-rows',sql+['SELECT COUNT(*) FROM '+database+'.'+table]).strip());assert physical==expected
                if name=='live_html_pagination':assert int(command(label+'-derived-independent-rows',sql+['SELECT COUNT(*) FROM '+database+'.orm_derived_pages']).strip())==4
                observations.append(dict(label=label,platform='GNU/Linux',Rust=version,binary=str(copy),sha256=sha(copy),schema=database,container_id=native,compiler_marker=next(iter(markers)),rejected=False,passed_tests=count,physical_rows=physical))
            for ext in ['build.jsonl','build.stderr']:
                shutil.copyfile(Path('D:/Temp')/('seata-derived-page-gnu-'+short+'-'+ext),out/('GNU-'+short+'-'+ext))
            shutil.copyfile(Path('D:/Temp')/('seata-derived-page-gnu-'+short+'.ps1'),out/('GNU-'+short+'-executed-build.ps1'))
        assert frozen=={name:sha(ROOT/name) for name in frozen},'Root source drifted'
        save(out/'observations.json',observations);save(out/'result.json',dict(status='passed',compiled_source_controls_rejected=8,windows_root_tests=10,windows_isolated_baseline_tests=10,gnu_tests=10,original_tc_transactions_executed=0,root_source_unchanged=True,whole_plan_complete=False,mysql_data_retained=str(data)))
    finally:
        for native in reversed(owned):
            inspection=json.loads(command('cleanup-'+native,['docker','inspect',native]))[0];assert inspection['Image']==UBUNTU and inspection['Config']['Labels']['seata.page-sequence']==token
            if inspection['State']['Running']:command('stop-'+native,['docker','stop','--time','5',native])
            command('remove-'+native,['docker','rm',native])
        inspection=json.loads(command('cleanup-mysql-inspect',['docker','inspect',container]))[0];assert inspection['Image']==MYSQL and inspection['Config']['Labels']['seata.fixture.owner']==token
        command('stop-mysql',['docker','stop','--time','15',container]);command('remove-mysql',['docker','rm',container])
        shutil.copyfile(__file__,out/'executed-runner.py')
        save(out/'catalog.json',{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'})
    print(out,flush=True)


if __name__=='__main__':main()
