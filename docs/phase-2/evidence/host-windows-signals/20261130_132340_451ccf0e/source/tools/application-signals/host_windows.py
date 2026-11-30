"""Deliver real early Windows events only inside an owned hidden console."""
import argparse,hashlib,json,os,shutil,subprocess,sys,time,uuid
from pathlib import Path
from run import ROOT, deliver_windows, environment, wait_json

TEST='signal_before_first_wait_is_retained_and_wait_cancellation_is_safe'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--versions',nargs='+',choices=['1.99','1.85'],default=['1.99','1.85'])
    parser.add_argument('--expect-red',action='store_true')
    parser.add_argument('--deliver',nargs=2,type=int)
    args=parser.parse_args()
    if args.deliver:
        deliver_windows(*args.deliver);return
    if os.name!='nt':raise ValueError('Real Windows console required')
    stamp=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/host-windows-signals'/stamp;out.mkdir(parents=True)
    work=Path('E:/codex-builds')/('host-windows-signals-'+stamp);work.mkdir()
    print(out,flush=True)
    def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
    sources=['examples/mysql_rm_host/src/process_control.rs','examples/mysql_rm_host/tests/process_signals.rs',
        'docs/phase-1/mysql-rm-host-windows-signals-contract.md','tools/application-signals/host_windows.py','tools/application-signals/run.py',
        'Cargo.lock','Cargo.toml','examples/mysql_rm_host/Cargo.toml','examples/mysql_rm_host/src/host_error.rs','examples/mysql_rm_host/src/lib.rs']
    source_inputs=[]
    for name in sources:
        target=out/'source'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,target)
        source_inputs.append(dict(path=name,sha256=sha(ROOT/name)))
    save(out/'source-inputs.json',source_inputs)
    rows=[]
    for version in args.versions:
        env=environment(version)|dict(CARGO_PROFILE_DEV_DEBUG='0',CARGO_BUILD_JOBS='2')
        for key in ['RUSTC','RUSTDOC','RUSTC_WRAPPER','RUSTC_WORKSPACE_WRAPPER','RUSTFLAGS','CARGO_ENCODED_RUSTFLAGS']:env.pop(key,None)
        compiler=subprocess.run(['rustc','+'+version+'.0','--version'],env=env,capture_output=True,check=True,timeout=30)
        (out/(version+'-rustc.stdout')).write_bytes(compiler.stdout)
        argv=['cargo','+'+version+'.0','test','--manifest-path',ROOT/'Cargo.toml','--offline','--locked','-p','seata-mysql-rm-host','--test','process_signals','--no-run','--message-format=json']
        result=subprocess.run(list(map(str,argv)),cwd=ROOT,env=env,capture_output=True,timeout=300)
        (out/(version+'-build.jsonl')).write_bytes(result.stdout);(out/(version+'-build.stderr')).write_bytes(result.stderr)
        save(out/(version+'-build-command.json'),dict(argv=list(map(str,argv)),exit_code=result.returncode))
        assert result.returncode==0,result.stderr[-2000:]
        artifacts=[json.loads(line) for line in result.stdout.splitlines() if line.startswith(b'{')]
        binary,=[Path(r['executable']) for r in artifacts if r.get('executable') and r['target']['name']=='process_signals']
        retained=work/(version+'.exe');shutil.copyfile(binary,retained)
        for event in [0,1]:
            folder=out/(version+'-'+str(event));folder.mkdir()
            startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
            child_env=env|dict(SEATA_PROCESS_SIGNAL_OUT=str(folder))
            with (folder/'stdout').open('wb') as stdout,(folder/'stderr').open('wb') as stderr:
                child=subprocess.Popen([str(retained),'--exact',TEST,'--ignored','--nocapture'],cwd=ROOT,env=child_env,
                    stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,startupinfo=startup,creationflags=subprocess.CREATE_NEW_CONSOLE)
                deliveries=[]
                def deliver(kind):
                    before=time.monotonic_ns()
                    invocation=[sys.executable,'-B',str(Path(__file__).resolve()),'--deliver',str(child.pid),str(kind)]
                    sent=subprocess.run(invocation,env=env,capture_output=True,timeout=10)
                    deliveries.append(dict(event=kind,pid=child.pid,before_ns=before,after_ns=time.monotonic_ns(),exit_code=sent.returncode,
                        stdout=sent.stdout.decode(errors='replace'),stderr=sent.stderr.decode(errors='replace')))
                    assert sent.returncode==0,(kind,sent.stderr[-1000:])
                try:
                    ready=wait_json(child,folder/'ready.json')
                    assert ready==dict(pid=child.pid,first_wait_polled=False) and child.poll() is None
                    assert not (folder/'poll').exists() and not (folder/'completed.json').exists()
                    deliver(event);release=time.monotonic_ns();(folder/'poll').write_bytes(b'first real event was sent')
                    if args.expect_red:
                        code=child.wait(timeout=10);assert code!=0
                        output=(folder/'stdout').read_bytes()
                        assert code in [-1073741510,3221225786] or b'signal delivered before first poll must be retained' in output,(code,output[-1000:])
                    else:
                        deadline=time.monotonic()+10
                        while not (folder/'again').exists():
                            assert child.poll() is None and time.monotonic()<deadline,'cancelled-wait marker missing'
                            time.sleep(.02)
                        deliver(1-event)
                        completed=wait_json(child,folder/'completed.json');code=child.wait(timeout=10)
                        assert completed==dict(received_before_first_poll=True,cancelled_wait_reused=True) and code==0
                    rows.append(dict(version=version,event=event,pid=child.pid,binary=str(retained),binary_sha256=sha(retained),
                        command=[str(retained),'--exact',TEST,'--ignored','--nocapture'],ready=ready,deliveries=deliveries,
                        poll_release_ns=release,exit_code=code,expected_red=args.expect_red,
                        creationflags=subprocess.CREATE_NEW_CONSOLE,hidden_console=True))
                    save(folder/'observed.json',rows[-1])
                finally:
                    if child.poll() is None:child.kill();child.wait(timeout=5)
    assert all(sha(ROOT/r['path'])==r['sha256'] for r in source_inputs)
    save(out/'result.json',dict(status='expected_red' if args.expect_red else 'passed',cases=rows,whole_plan_complete=False))
    save(out/'catalog.json',{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'})
    print('HOST_WINDOWS_SIGNALS_'+('RED' if args.expect_red else 'PASS'),flush=True)


if __name__=='__main__':main()
