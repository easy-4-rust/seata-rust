"""Build a separate test overlay; never modify the pinned oracle or original JAR."""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile
from java_writer_jdbc_profile_tc import ROOT, reg

SOURCE='server/src/main/java/org/apache/seata/server/session/SessionHolder.java'
PATCH=ROOT/'compatibility/seata-java/tc-retry-guard/session_holder_retry.patch'
ACTOR=ROOT/'compatibility/seata-java/tc-retry-guard/src/test/java/io/seatarust/compat/tc/TcRetryGuardActor.java'


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def patched_source(original):
    original=original.decode().replace('\r\n','\n')
    start=original.index('    public static boolean distributedLockAndExecute(')
    end=original.index('\n    public static void destroy()',start)
    method=original[start:end]
    updated=method.replace('boolean lock = false;', 'boolean lock = false;\n        boolean executed = false;').replace('func.call();','func.call();\n                executed = true;').replace('return lock;', 'return executed;')
    assert method!=updated and updated.count('executed = true')==1
    replacement=original[:start]+updated+original[end:]
    patch=''.join(difflib.unified_diff(original.splitlines(True),replacement.splitlines(True),fromfile='a/'+SOURCE,tofile='b/'+SOURCE)).encode()
    return replacement.encode(),patch


def build(work,resume=False):
    assert work.resolve().drive.upper() in ['D:','E:']
    assert not work.exists() or (resume and work.name.startswith('tc-retry-guard-') and work.parent.resolve() in [Path('D:/codex-builds').resolve(),Path('E:/codex-builds').resolve()] and not (work/'manifest.json').exists())
    work.mkdir(parents=True,exist_ok=True);(work/'tmp').mkdir(exist_ok=True)
    jar=reg.ORACLE/'server/target/seata-server.jar'
    assert sha(jar)==reg.JAR_SHA
    original=subprocess.check_output(['git','-C',str(reg.ORACLE),'show',reg.PIN+':'+SOURCE])
    updated,patch=patched_source(original);assert PATCH.read_bytes()==patch
    classes=work/'original-classes';libs=work/'libs';overlay=work/'overlay';actor=work/'actor'
    for directory in [classes,libs,overlay,actor]:directory.mkdir(exist_ok=True)
    with zipfile.ZipFile(jar) as archive:
        for name in archive.namelist():
            if name.endswith('/'):continue
            if name.startswith('BOOT-INF/classes/'):destination=classes/name.removeprefix('BOOT-INF/classes/')
            elif name.startswith('BOOT-INF/lib/'):destination=libs/Path(name).name
            else:continue
            destination.parent.mkdir(parents=True,exist_ok=True)
            data=archive.read(name)
            if destination.exists():assert destination.read_bytes()==data
            else:destination.write_bytes(data)
    source=work/'source/SessionHolder.java';source.parent.mkdir(exist_ok=True);source.write_bytes(updated)
    (work/'original-SessionHolder.java').write_bytes(original)
    (work/'actor-file.conf').write_bytes(b'store { mode="file" }\n')
    env=os.environ|dict(TEMP=str(work/'tmp'),TMP=str(work/'tmp'))
    cp=os.pathsep.join(map(str,[classes,*sorted(libs.glob('*.jar'))]));commands=[]
    def run(label,args,expected=0):
        completed=subprocess.run(list(map(str,args)),cwd=work,env=env,capture_output=True,timeout=120)
        (work/(label+'.stdout')).write_bytes(completed.stdout);(work/(label+'.stderr')).write_bytes(completed.stderr)
        commands.append(dict(label=label,args=list(map(str,args)),exit_code=completed.returncode))
        (work/'commands.json').write_text(json.dumps(commands,indent=2)+'\n',encoding='utf-8')
        assert completed.returncode==expected,(label,(completed.stdout+completed.stderr)[-1800:])
        return completed.stdout+completed.stderr
    run('javac-version',[reg.JAVA.with_name('javac.exe'),'-version'])
    run('compile-overlay',[reg.JAVA.with_name('javac.exe'),'--release','8','-encoding','UTF-8','-cp',cp,'-d',overlay,source])
    run('compile-actor',[reg.JAVA.with_name('javac.exe'),'--release','8','-encoding','UTF-8','-cp',cp,'-d',actor,ACTOR])
    args=[reg.JAVA,'-Djava.io.tmpdir='+str(work/'tmp'),'-Duser.home='+str(work),'-cp']
    red=run('original-red',args+[str(actor)+os.pathsep+cp,'io.seatarust.compat.tc.TcRetryGuardActor'],1)
    assert b'callback failure reported as executed; scheduler would stop' in red
    green=run('patched-green',args+[str(overlay)+os.pathsep+str(actor)+os.pathsep+cp,'io.seatarust.compat.tc.TcRetryGuardActor'])
    assert b'TC_RETRY_GUARD_ACTOR_VERIFIED cases=6' in green
    target=work/'tc-retry-guard.jar'
    with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(overlay.rglob('*.class')):archive.writestr(path.relative_to(overlay).as_posix(),path.read_bytes())
    result=dict(status='EXPERIMENTAL_OVERLAY_REGRESSION_VERIFIED',pin=reg.PIN,original_jar_sha256=reg.JAR_SHA,
        source_sha256=hashlib.sha256(original).hexdigest(),patched_source_sha256=sha(source),patch_sha256=sha(PATCH),actor_sha256=sha(ACTOR),
        jar=str(target),jar_sha256=sha(target),classes={p.relative_to(overlay).as_posix():sha(p) for p in sorted(overlay.rglob('*.class'))},
        original_expected_failure=True,patched_regression_cases=6,unmodified_TC_gate_passed=False,test_overlay_only=True)
    assert sha(jar)==reg.JAR_SHA
    (work/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return work/'manifest.json'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('work',type=Path);parser.add_argument('--resume',action='store_true');args=parser.parse_args()
    print(build(args.work,args.resume))
