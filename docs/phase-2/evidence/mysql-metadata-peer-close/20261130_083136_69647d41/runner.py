"""Owned real MySQL QUIT barrier and Windows TCP close-order observations."""
import argparse,hashlib,json,os,shutil,socket,subprocess,time,uuid,zipfile
from pathlib import Path
from windows_tcp_table import tcp_rows
ROOT=Path(__file__).resolve().parents[2]
IMAGE='sha256:a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902'
PASSWORD='seata-mysql-fixture-only'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')


def run(version,legacy,mode):
    assert not legacy or mode=='pass'
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/mysql-metadata-peer-close'/token;out.mkdir(parents=True)
    work=Path('E:/codex-builds')/('mysql-peer-close-'+token);(work/'data').mkdir(parents=True)
    case=Path('D:/codex-builds')/('mysql-peer-close-observations-'+token);case.mkdir()
    print(out,flush=True)
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',DOCKER_CONFIG='D:/Temp/seata-docker-config',PYTHONDONTWRITEBYTECODE='1',
        CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_TARGET_DIR=str(ROOT.parent/('.seata-target-nodebug-185' if version=='1.85' else '.seata-target-nodebug')),
        CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[]
    def command(label,args,timeout=180,check=True):
        result=subprocess.run(list(map(str,args)),cwd=ROOT,env=env,capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr)
        commands.append(dict(label=label,argv=list(map(str,args)),exit_code=result.returncode));save(out/'commands.json',commands)
        if check:assert result.returncode==0,(label,result.stderr[-1000:])
        return result
    inputs={p.relative_to(ROOT).as_posix():sha(p) for directory in ['crates','third_party'] for p in (ROOT/directory).rglob('*') if p.is_file()}
    for p in [ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__),ROOT/'tools/formal-source-junit/windows_tcp_table.py',ROOT/'docs/phase-2/mysql-metadata-peer-close-contract.md',ROOT/'docs/phase-2/mysql-owned-pool-peer-close-contract.md']:inputs[p.relative_to(ROOT).as_posix()]=sha(p)
    save(out/'source-inputs.json',inputs)
    with zipfile.ZipFile(out/'source-inputs.zip','w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name in inputs:archive.writestr(name,(ROOT/name).read_bytes())
    shutil.copyfile(Path(__file__),out/'runner.py')
    name='mysql-peer-close-'+token.lower();created=False;child=None
    try:
        command('compiler',['rustc','+'+version+'.0','--version','--verbose'])
        command('create',['docker','create','--pull=never','--name',name,'--label','seata.peer-close='+token,
            '--mount',f'type=bind,source={work/"data"},target=/var/lib/mysql','-p','127.0.0.1::3306',
            '-e','MYSQL_ROOT_PASSWORD='+PASSWORD,'-e','MYSQL_ROOT_HOST=%','-e','MYSQL_DATABASE=metadata_close',IMAGE]);created=True
        command('start',['docker','start',name])
        sql=['docker','exec','-e','MYSQL_PWD='+PASSWORD,name,'mysql','-h127.0.0.1','-uroot','-N','-B','-e']
        deadline=time.monotonic()+120
        while command('ready-'+str(len(commands)),sql+['SELECT VERSION()'],check=False).returncode:
            assert time.monotonic()<deadline;time.sleep(.3)
        state=json.loads(command('running',['docker','inspect',name]).stdout)[0]
        port=state['NetworkSettings']['Ports']['3306/tcp'][0]['HostPort']
        built=command('build',['cargo','+'+version+'.0','test','--offline','--locked','-p','seata-db-mysql','--test','mysql_metadata_peer_close','--no-run','--message-format=json'])
        rows=[json.loads(line) for line in built.stdout.splitlines() if line.startswith(b'{')]
        binary,=[r['executable'] for r in rows if r.get('reason')=='compiler-artifact' and r['target']['name']=='mysql_metadata_peer_close' and r.get('executable')]
        argv=[binary,'metadata_close_waits_for_original_server_eof','--exact','--ignored','--nocapture']
        with (out/'client.stdout').open('wb') as stdout,(out/'client.stderr').open('wb') as stderr:
            child=subprocess.Popen(argv,cwd=ROOT,env=env|dict(SEATA_PEER_CLOSE_OUT=str(case),SEATA_PEER_CLOSE_CASE=mode,SEATA_MYSQL_PORT=port,SEATA_MYSQL_DATABASE='metadata_close',SEATA_MYSQL_PASSWORD=PASSWORD),stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW)
            save(out/'client-process.json',dict(pid=child.pid,argv=argv,binary_sha256=sha(Path(binary))))
            deadline=time.monotonic()+30
            while True:
                assert child.poll() is None, 'native test exited before the connected observation'
                try:connected=json.loads((case/'connected.json').read_bytes());break
                except (OSError,ValueError):assert time.monotonic()<deadline;time.sleep(.01)
            assert connected['pid']==child.pid
            tcp=tcp_rows(pid=child.pid,remote_port=connected['proxy_port'],state=5)
            save(out/'tcp-established.stdout',tcp)
            assert len(tcp)==1 and tcp[0]['OwningProcess']==child.pid
            save(out/'original-tuple.json',tcp[0]);(case/'allow-close').write_text('actual owned TCP tuple observed\n')
            code=child.wait(timeout=30)
        held=json.loads((case/'held.json').read_bytes());closed=json.loads((case/'closed.json').read_bytes())
        assert held['server_session_alive']==1 and closed['server_session_remaining']==0
        if legacy:
            assert code==101 and held['completed_before_release']
            assert b'close completed before original server EOF' in (out/'client.stderr').read_bytes()
        else:
            assert code==0 and bool(held['completed_before_release'])==(mode in ['default','pool-active'])
            assert closed['outcome']=={'pass':'closed','extra':'unexpected_data_rejected','deadline':'cancelled','tls':'closed_tls','active':'active_transaction_rejected_and_rolled_back','default':'closed_default','pool':'closed_pool','pool-active':'active_fast_closed_and_rolled_back'}[mode]
        command('independent-session-closed',sql+[f"SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID={connected['server_connection_id']}"])
        local=tcp[0]['LocalPort'];remote=tcp[0]['RemotePort']
        after=tcp_rows(local_port=local,remote_port=remote);save(out/'tcp-after-close.stdout',after)
        save(out/'native-tcp-api.json',dict(api='GetExtendedTcpTable',dll='iphlpapi.dll',address_family=2,table_class=5,row_bytes=24,
            established_filter=dict(pid=child.pid,remote_port=remote,state=5),closed_filter=dict(local_port=local,remote_port=remote),
            established=tcp,after_close=after))
        if not legacy and mode in ['pass','tls','pool']:assert not any(row['StateName']=='TimeWait' for row in after)
        if mode=='default':assert any(row['StateName']=='TimeWait' for row in after)
        if mode in ['active','pool-active']:command('independent-business-rollback',sql+['SELECT COUNT(*) FROM metadata_close.peer_close_business'])
        shutil.copytree(case,out/'observations')
        save(out/'result.json',dict(status='expected_red' if legacy else 'passed',Rust=version,mode=mode,native_exit=code,held=held,closed=closed))
    finally:
        if child is not None and child.poll() is None:child.kill();child.wait(timeout=15)
        if created:
            identity=json.loads(command('cleanup-identity',['docker','inspect',name]).stdout)[0]
            assert identity['Image']==IMAGE and identity['Config']['Labels']['seata.peer-close']==token
            assert identity['Id']==(out/'create.stdout').read_text(encoding='utf-8').strip()
            command('final-logs',['docker','logs',name],check=False)
            command('stop',['docker','stop','--time','10',name]);command('stopped',['docker','inspect',name]);command('remove',['docker','rm',name])
            save(out/'cleanup.json',dict(owned_container_removed=True,work=str(work)))
        for path,digest in inputs.items():assert sha(ROOT/path)==digest,path
        save(out/'catalog.json',{p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'})


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--rust',choices=['1.99','1.85'],required=True);parser.add_argument('--case',choices=['pass','extra','deadline','tls','active','default','pool','pool-active'],default='pass');parser.add_argument('--expect-legacy',action='store_true');args=parser.parse_args();run(args.rust,args.expect_legacy,args.case)
