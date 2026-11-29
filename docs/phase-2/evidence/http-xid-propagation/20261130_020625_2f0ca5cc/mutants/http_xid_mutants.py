"""Execute actual isolated propagation defects; compilation failures do not count as rejection."""
import argparse,hashlib,json,os,shutil,subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
def need(value,message):
    if not value:raise AssertionError(message)

def run(packet):
    out=packet/'mutants';out.mkdir();work=Path('D:/codex-builds')/('http-xid-mutants-'+packet.name)
    shutil.copytree(packet/'source',work)
    extra={}
    for source in (ROOT/'examples').rglob('*'):
        if source.is_file():
            name=source.relative_to(ROOT);target=work/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(source.read_bytes());extra[name.as_posix()]=sha(source)
    save(out/'extra-workspace-inputs.json',extra);save(out/'driver-input.json',dict(path=Path(__file__).relative_to(ROOT).as_posix(),sha256=sha(Path(__file__))))
    shutil.copyfile(__file__,out/'http_xid_mutants.py')
    target=work/'crates/seata_tm/src/context/http_xid_propagation.rs';original=target.read_bytes();source=original.decode()
    cases=[
        ('accept-duplicate','if xid.is_some() {','if false {','ambiguous_invalid_and_unsupported_headers_are_rejected_without_value_disclosure'),
        ('keep-stale-outbound','headers.retain(|(name, _)| !name.eq_ignore_ascii_case(Self::XID_HEADER));','headers.retain(|_| true);','inject_replaces_all_old_headers_clears_absent_context_and_is_atomic_on_error'),
        ('inherit-absent-inbound','let context = Self::extract(headers)?;','let context = Self::extract(headers)?.or_else(RootContext::capture);','inbound_factory_runs_inside_scope_and_absence_clears_then_restores_outer'),
    ]
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[];results=[]
    def execute(label,argv):
        print(label,flush=True);value=subprocess.run(argv,cwd=work,env=env,capture_output=True,timeout=300,creationflags=subprocess.CREATE_NO_WINDOW)
        (out/(label+'.stdout')).write_bytes(value.stdout);(out/(label+'.stderr')).write_bytes(value.stderr);commands.append(dict(label=label,argv=argv,cwd=str(work),exit_code=value.returncode));save(out/'commands.json',commands);return value
    for version in ['1.99','1.85']:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
        base=['cargo','+'+version+'.0','test','--offline','--locked','-p','seata-tm','--test','http_propagation']
        target.write_bytes(original);baseline=execute(version+'-baseline',base)
        need(baseline.returncode==0 and b'6 passed; 0 failed' in baseline.stdout,'Isolated baseline failed')
        for name,before,after,test in cases:
            need(source.count(before)==1,'Mutation target differs');mutated=source.replace(before,after);target.write_text(mutated,encoding='utf-8')
            prefix=version+'-'+name;(out/(prefix+'.rs')).write_bytes(target.read_bytes())
            result=execute(prefix,base+[test,'--','--exact','--nocapture'])
            need(result.returncode==101 and (test+' ... FAILED').encode() in result.stdout and b'test result: FAILED. 0 passed; 1 failed;' in result.stdout and b'could not compile' not in result.stderr,'Product mutation was not rejected by executed target assertion')
            results.append(dict(version=version,mutation=name,test=test,source_sha256=sha(target),exit_code=result.returncode))
            target.write_bytes(original)
        fixed=execute(version+'-restored',base);need(fixed.returncode==0 and b'6 passed; 0 failed' in fixed.stdout,'Restored isolated baseline failed')
    need(target.read_bytes()==original,'Isolated source restoration differs')
    save(out/'result.json',dict(status='passed',actual_product_mutants=results,production_root_modified=False))
    save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p)) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('HTTP_XID_MUTANTS_PASS '+str(out),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);run(parser.parse_args().packet.resolve())
