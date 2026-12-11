"""Deterministic original RED and isolated Getty heartbeat candidate GREEN; no original cohort mutation."""
import difflib
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import time
import uuid
import zipfile

ROOT=Path(__file__).resolve().parents[2]
PIN='82570d905919c1c66bb025a3a5979f25390de498'
ARCHIVE=Path('D:/codex-builds/seata-go-exact-20261112.tar.gz')
ARCHIVE_SHA='a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'
TARGET='pkg/remoting/processor/client/client_heart_beat_processon.go'
PATCH='0007-getty-heartbeat-future-ownership.patch'
GO=Path('C:/Program Files/Go/bin/go.exe')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,value):p.write_bytes((json.dumps(value,indent=2)+'\n').encode())


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-5/evidence'/('go-heartbeat-future-'+token);work=Path('D:/codex-builds')/('go-heartbeat-future-'+token)
    out.mkdir();work.mkdir();cohort=work/'source';cohort.mkdir();commands=[]
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',GOCACHE='D:/codex-builds/seata-go-cache',GOPATH='D:/codex-builds/seata-go-path',
        GOMODCACHE='D:/codex-builds/seata-go-path/pkg/mod',GOTMPDIR='D:/Temp',GOTOOLCHAIN='local',GOWORK='off',GOENV='off',CGO_ENABLED='0',
        GOPROXY='https://proxy.golang.org',GOSUMDB='sum.golang.org',GOPRIVATE='',GONOSUMDB='',GONOPROXY='',GOFLAGS='-mod=readonly -buildvcs=false')
    def command(label,args):
        result=subprocess.run(list(map(str,args)),cwd=cohort,env=env,capture_output=True,timeout=420,creationflags=subprocess.CREATE_NO_WINDOW)
        (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr)
        commands.append(dict(label=label,argv=list(map(str,args)),exit_code=result.returncode));save(out/'commands.json',commands);return result
    assert sha(ARCHIVE)==ARCHIVE_SHA;shutil.copyfile(ARCHIVE,out/'original-go.tar.gz');expected={}
    with tarfile.open(ARCHIVE,'r:gz') as archive:
        for member in archive:
            if not member.isfile():continue
            name='/'.join(member.name.split('/')[1:]);path=cohort/name;assert path.resolve().is_relative_to(cohort.resolve())
            raw=archive.extractfile(member).read();path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw);expected[name]=hashlib.sha256(raw).hexdigest()
    assert len(expected)==845
    owned={
        'pkg/remoting/getty/export_heartbeat_owned_test.go':'GoHeartbeatFutureExport_test.go',
        'pkg/remoting/getty/heartbeat_future_owned_test.go':'GoHeartbeatFutureRegression_test.go'}
    for path,asset in owned.items():shutil.copyfile(ROOT/'tools/formal-source-junit'/asset,cohort/path)
    def snapshot(label,patched=False,post=None):
        actual={p.relative_to(cohort).as_posix() for p in cohort.rglob('*') if p.is_file()}
        # 原 SDK 日志只允许在自有测试包目录生成；这些文件单独保留，不计为原源码。
        generated={name for name in actual if '/logs/' in name or name.endswith('.log')}
        assert actual-generated==set(expected)|set(owned)
        rows=[]
        for path,digest in expected.items():
            current=sha(cohort/path);assert current==(post if patched and path==TARGET else digest)
            rows.append(dict(path=path,sha256=current,original_sha256=digest))
        for path,asset in owned.items():assert (cohort/path).read_bytes()==(ROOT/'tools/formal-source-junit'/asset).read_bytes()
        save(out/(label+'.json'),rows)
    inputs=[Path(__file__),ROOT/'tools/formal-source-junit/GoHeartbeatFutureExport_test.go',ROOT/'tools/formal-source-junit/GoHeartbeatFutureRegression_test.go',ROOT/'docs/phase-5/go-heartbeat-future-contract.md']
    save(out/'source-inputs.json',[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in inputs])
    with zipfile.ZipFile(out/'source-inputs.zip','w',zipfile.ZIP_DEFLATED) as z:
        for path in inputs:z.write(path,path.relative_to(ROOT).as_posix())
    save(out/'profile.json',dict(go_pin=PIN,compiler=str(GO),compiler_sha256=sha(GO),environment={key:env[key] for key in ['GOCACHE','GOMODCACHE','GOFLAGS','CGO_ENABLED']},production_changes='Getty heartbeat response cleanup only',test_owned_files=owned))
    print('GO_HEARTBEAT_FUTURE '+str(out),flush=True)
    try:
        assert command('go-version',[GO,'version']).returncode==0
        snapshot('original-before')
        args=[GO,'test','-count=1','-run','^TestOwnedHeartbeatCannotRemoveSameIDBusinessFuture$','./pkg/remoting/getty']
        red=command('original-red',args);text=(red.stdout+red.stderr).decode(errors='replace')
        assert red.returncode!=0 and '--- FAIL: TestOwnedHeartbeatCannotRemoveSameIDBusinessFuture' in text and 'PONG removed the pending business future' in text and '[build failed]' not in text
        snapshot('original-after');print('GO_HEARTBEAT_ORIGINAL_BEHAVIOR_RED',flush=True)
        original=(cohort/TARGET).read_text(encoding='utf-8')
        old='\tmsgFuture := getty.GetGettyRemotingClient().GetMessageFuture(rpcMessage.ID)\n\tif msgFuture != nil {\n\t\tgetty.GetGettyRemotingClient().RemoveMessageFuture(rpcMessage.ID)\n\t}\n'
        new='\t// Getty heartbeats have no response callback and use an independent ID domain.\n\t// A PONG must not delete a pending business future with the same numeric ID.\n'
        assert original.count(old)==1;patched=original.replace(old,new);post=hashlib.sha256(patched.encode()).hexdigest()
        patch=''.join(difflib.unified_diff(original.splitlines(keepends=True),patched.splitlines(keepends=True),fromfile='a/'+TARGET,tofile='b/'+TARGET))
        location=ROOT/'compatibility/seata-go'/PIN/PATCH
        if location.exists():assert location.read_bytes()==patch.encode()
        else:location.write_bytes(patch.encode())
        manifest=dict(go_pin=PIN,patch=PATCH,patch_sha256=sha(location),requires={},files=[dict(path=TARGET,parent_sha256=expected[TARGET],patched_sha256=post)],
            candidate_only=True,grpc_unchanged=True,wire_unchanged=True,whole_plan_complete=False,original_failure='docs/phase-5/evidence/go-rust-rm-at-20261211_110302_dba7291c')
        manifest_path=location.with_name('heartbeat_future_manifest.json')
        if manifest_path.exists():assert json.loads(manifest_path.read_bytes())==manifest
        else:save(manifest_path,manifest)
        shutil.copyfile(location,out/PATCH);save(out/'patch-manifest.json',manifest)
        assert command('patch-check',['git','-c','core.autocrlf=false','apply','--check',location]).returncode==0
        assert command('patch-apply',['git','-c','core.autocrlf=false','apply',location]).returncode==0
        snapshot('candidate-before',True,post)
        green=command('candidate-green',args);assert green.returncode==0 and green.stdout.split()[0]==b'ok'
        regression=command('candidate-regression',[GO,'test','-count=1','-run','TestOwnedHeartbeat|TestSyncCallback|TestSendAsync|TestClientHeartBeatProcessor','./pkg/remoting/getty','./pkg/remoting/processor/client'])
        assert regression.returncode==0
        snapshot('candidate-after',True,post)
        save(out/'result.json',dict(status='GETTY_HEARTBEAT_FUTURE_CANDIDATE_TDD_VERIFIED',original_behavior_red=True,candidate_green=True,original_files=845,patched_original_files=1,owned_test_files=2,whole_plan_complete=False))
        print('GO_HEARTBEAT_CANDIDATE_GREEN '+str(out),flush=True)
    except BaseException as error:save(out/'failure.json',dict(type=type(error).__name__,message=str(error)));raise
    finally:save(out/'catalog.json',[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json'])


if __name__=='__main__':main()
