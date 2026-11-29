"""Owned loopback HTTP original Java interceptor and formal Rust AT propagation gate."""
import datetime,hashlib,json,os,shutil,subprocess,time,uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
ORACLE=ROOT.parent/'seata-java-phase09-oracle'
PIN='cba73e180fd8896a99df6415b859d275122feaa7'
JAVA=Path('D:/Java/jdk-17.0.12/bin/java.exe')
BASE=ROOT/'docs/phase-2/evidence/java-rust-same-global/20261130_013802_96bd28e5'
TEST='original_java_http_roundtrip_preserves_xid_and_clears_both_workers'

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
def need(value,message):
    if not value:raise AssertionError(message)

def run():
    stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/http-xid-propagation'/stamp;out.mkdir(parents=True)
    work=Path('D:/codex-builds')/('http-xid-'+stamp);work.mkdir(parents=True)
    print('HTTP_XID_GATE '+str(out),flush=True)
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2',PYTHONDONTWRITEBYTECODE='1')
    for key in ['JAVA_TOOL_OPTIONS','JDK_JAVA_OPTIONS','_JAVA_OPTIONS']:env.pop(key,None)
    commands=[]
    def command(label,argv,cwd=ROOT,timeout=900,extra=None):
        print(label,flush=True);result=subprocess.run(list(map(str,argv)),cwd=cwd,env=env| (extra or {}),capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr)
        commands.append(dict(label=label,argv=list(map(str,argv)),cwd=str(cwd),exit_code=result.returncode));save(out/'commands.json',commands)
        need(result.returncode==0,label+': '+(result.stdout+result.stderr)[-3500:].decode(errors='replace'));return result.stdout
    inputs=[ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__),ROOT/'tools/formal-source-junit/JavaHttpXidOracle.java',ROOT/'docs/phase-2/http-xid-propagation-contract.md']
    for directory in ['crates','third_party']:inputs += [p for p in (ROOT/directory).rglob('*') if p.is_file()]
    frozen={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(inputs))};save(out/'source-inputs.json',frozen)
    for name in frozen:
        target=out/'source'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((ROOT/name).read_bytes())
    red=Path('D:/Temp/seata-http-xid/red.log');(out/'tdd-red.log').write_bytes(red.read_bytes());need(b'E0432' in red.read_bytes(),'Missing absent-API red result')
    totals={};native=[]
    try:
        need(command('java-pin',['git','-C',ORACLE,'rev-parse','HEAD']).decode().strip()==PIN,'Original pin differs')
        jars=[]
        for row in json.loads((BASE/'dependencies.json').read_bytes()):
            path=Path(row['path'])
            if path.name=='seata-server.jar' or path.name.startswith(('spring-','mockito-','byte-buddy-','objenesis-','lombok-')):continue
            need(sha(path)==row['sha256'],'Original dependency changed');jars.append(path)
        for artifact in ['spring-webmvc','spring-web','spring-core','spring-context','spring-beans','spring-expression','spring-jcl']:
            source=Path('C:/Users/hnxyh/.m2/repository/org/springframework')/artifact/'5.3.39'/(artifact+'-5.3.39.jar')
            target=work/source.name;shutil.copyfile(source,target);jars.append(target)
        save(out/'dependencies.json',[dict(path=str(p),sha256=sha(p)) for p in jars])
        sources=[ROOT/'tools/formal-source-junit/JavaHttpXidOracle.java'];oracle_inputs={}
        for name in ['TransactionPropagationInterceptor','HandlerInterceptorAdapter','XidResource']:
            relative='extensions/rpc/seata-http/src/main/java/org/apache/seata/integration/http/'+name+'.java'
            raw=command('original-'+name,['git','-C',ORACLE,'show',PIN+':'+relative]);target=work/'oracle'/relative;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw);sources.append(target)
            oracle_inputs[relative]=dict(sha256=sha(target),snapshot='original-'+name+'.stdout')
        save(out/'oracle-inputs.json',oracle_inputs)
        classes=work/'classes';classes.mkdir();cp=os.pathsep.join(map(str,jars));args=work/'compile.args'
        args.write_text('\n'.join('"'+str(p).replace('\\','/')+'"' for p in ['-encoding','UTF-8','-cp',cp,'-d',classes,*sources]),encoding='utf-8')
        command('compile-java',[JAVA.with_name('javac.exe'),'@'+str(args)])
        for path in classes.rglob('*.class'):
            target=out/'classes'/path.relative_to(classes);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(path.read_bytes())
        for version in ['1.99','1.85']:
            env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
            base=['cargo','+'+version+'.0'];command(version+'-rustc',['rustc','+'+version+'.0','--version'])
            raw=command(version+'-build',base+['test','--offline','--locked','-p','seata-tm','--test','live_http_propagation','--no-run','--message-format=json'])
            executable=next(Path(r['executable']) for line in raw.splitlines() if (r:=json.loads(line)).get('executable'))
            binary=work/(version+'-http.exe');shutil.copyfile(executable,binary)
            case=out/version;case.mkdir();javawork=work/version;javawork.mkdir()
            classlog=(case/'java-class-load.log').resolve().as_posix();process=subprocess.Popen([str(JAVA),'-Xlog:class+load=info:file='+classlog,'-cp',str(classes)+os.pathsep+cp,'JavaHttpXidOracle',str(javawork)],cwd=javawork,env=env,stdout=(case/'java.stdout').open('wb'),stderr=(case/'java.stderr').open('wb'),creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                deadline=time.monotonic()+30
                while not (javawork/'ready').exists():
                    need(process.poll() is None,'Original HTTP oracle exited');need(time.monotonic()<deadline,'Original HTTP oracle startup deadline');time.sleep(.05)
                port=int((javawork/'ready').read_text());command(version+'-native',[binary,'--exact',TEST,'--ignored','--nocapture'],extra=dict(SEATA_HTTP_ORACLE_PORT=str(port),SEATA_HTTP_ORACLE_OUT=str(case)))
                (javawork/'stop').touch();need(process.wait(timeout=20)==0,'Java HTTP oracle failed')
                shutil.copyfile(javawork/'java-events.json',case/'java-events.json')
                events=json.loads((case/'java-events.json').read_bytes());expected=['127.0.0.1:8091:9007199254740993','Opaque%3AIdentity:CaseSensitive',None,'final:identity']
                need(len(events)==4,'Native scope differs')
                for event,xid in zip(events,expected):
                    need(event['pid']==process.pid and event['before'] is None and event['after'] is None and event['incoming']==event['bound']==xid and event['callback']=='rust:'+(xid or '-') and 'error' not in event and 'cleanup_error' not in event,'Original Java context leaked or changed')
                load=(case/'java-class-load.log').read_text(encoding='utf-8')
                for symbol,origin in [('org.apache.seata.integration.http.TransactionPropagationInterceptor',classes.as_posix()),('org.apache.seata.integration.http.XidResource',classes.as_posix()),('org.apache.seata.core.context.RootContext','seata-core-2.8.0-SNAPSHOT.jar')]:
                    need(any(' '+symbol+' source: ' in line and origin in line.replace('file:/D:','D:') for line in load.splitlines()),'Original HTTP class origin absent: '+symbol)
                native.append(dict(version=version,cases=4,java_pid=process.pid,binary=str(binary),binary_sha256=sha(binary),java_port=port,classes=str(classes)))
            finally:
                if process.poll() is None:
                    (javawork/'stop').touch()
                    try:process.wait(timeout=10)
                    except subprocess.TimeoutExpired:process.terminate();process.wait(timeout=10)
            command(version+'-tm-clippy',base+['clippy','--offline','--locked','-p','seata-tm','--all-targets','--all-features','--','-D','warnings'])
            command(version+'-tm-default',base+['test','--offline','--locked','-p','seata-tm'])
            raw=command(version+'-workspace',base+['test','--offline','--locked','--workspace','--all-features'],timeout=1800)
            import re
            counts=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',raw);total=[sum(int(r[i]) for r in counts) for i in range(3)];need(total[0]>921 and total[1]==0,'Workspace regression scope differs');totals[version]=total
        need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Inputs changed during native/regression')
        save(out/'result.json',dict(status='passed',native=native,workspace=totals,production_runtime_changed=True,original_java_pin=PIN,tc_or_database_executed=False))
        print('HTTP_XID_GATE_PASS '+str(out),flush=True)
    finally:
        save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))

if __name__=='__main__':run()
