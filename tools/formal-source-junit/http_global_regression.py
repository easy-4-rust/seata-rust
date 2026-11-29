"""Target checks and coherently rehashed evidence controls for the actual HTTP/AT chain."""
import argparse,contextlib,hashlib,io,json,os,shutil,subprocess
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,need,put,save,sha
from validate_java_rust_http_global import verify

def rehash(folder):save(folder/'catalog.json',dict(members=[dict(path=p.relative_to(folder).as_posix(),sha256=sha(p)) for p in sorted(folder.rglob('*')) if p.is_file() and p.name!='catalog.json']))

def controls(packet,out):
    candidate=Path('D:/codex-builds')/('http-global-evidence-controls-'+packet.name)
    shutil.copytree(packet,candidate,ignore=lambda folder,names:['regression'] if Path(folder)==packet else [])
    verify(candidate);base='1.99-shared-response_lost/';results=[]
    definitions=[('out-of-band-xid','java-config.json','Java received identity outside HTTP'),('wrong-http-owner','http-events.json','HTTP actual actor ownership differs'),('lost-response-delivered','http-events.json','Original HTTP response loss differs'),('response-released-early','held-boundary.json','HTTP response escaped independent held-state observation'),('unknown-treated-received','http-observation.json','HTTP unknown outcome/global decision differs'),('business-retried','http-result.json','HTTP request retried or recorder failed'),('java-context-leak','java-phase.json','Original HTTP context binding/cleanup differs'),('wrong-http-xid','http-original-request.http','HTTP identity differs from original Begin')]
    for name,relative,expected in definitions:
        paths=[candidate/base/relative]
        if name=='wrong-http-xid':paths += [candidate/base/'rust-http-request.http',candidate/base/'http-events.json']
        originals={p:p.read_bytes() for p in paths};path=paths[0]
        if relative.endswith('.json'):
            value=json.loads(path.read_bytes())
            if name=='out-of-band-xid':value['xid']='forbidden-file-identity'
            elif name=='wrong-http-owner':value[0]['server_pid']=value[0]['client_pid']
            elif name=='lost-response-delivered':value[-1]['delivered_bytes']=len((candidate/base/'http-original-response.http').read_bytes())
            elif name=='response-released-early':value['http_sequence']=4
            elif name=='unknown-treated-received':value['outcome']='received'
            elif name=='business-retried':value['connections']=2
            elif name=='java-context-leak':value['context_after']=value['xid']
            save(path,value)
        else:
            xid=json.loads((candidate/base/'rust-phase.json').read_bytes())['xid'];altered=originals[path].replace(xid.encode(),('x'+xid[1:]).encode())
            path.write_bytes(altered);paths[1].write_bytes(altered);events=json.loads(originals[paths[2]]);events[1]['sha256']=hashlib.sha256(altered).hexdigest();events[1]['bytes']=len(altered);save(paths[2],events)
        rehash(candidate);error=None
        try:
            with contextlib.redirect_stdout(io.StringIO()):verify(candidate)
        except ValueError as caught:error=str(caught)
        need(error and expected in error,'HTTP evidence control accepted or failed for unrelated reason: '+name+' '+str(error))
        for index,p in enumerate(paths):put(out/'evidence-controls'/name/(str(index)+'-original.bin'),originals[p]);put(out/'evidence-controls'/name/(str(index)+'-altered.bin'),p.read_bytes());p.write_bytes(originals[p])
        results.append(dict(name=name,path=base+relative,rejected=True,reason=error,catalog_rehashed=True,related_hash_updated=name=='wrong-http-xid'));save(out/'evidence-controls.json',results)
    return results

def run(packet):
    verify(packet);out=packet/'regression';out.mkdir()
    frozen=json.loads((packet/'source-inputs.json').read_bytes());frozen[Path(__file__).relative_to(ROOT).as_posix()]=sha(Path(__file__));save(out/'source-inputs.json',frozen);put(out/'http_global_regression.py',Path(__file__).read_bytes())
    commands=[];env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    for version in ['1.99','1.85']:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
        base=['cargo','+'+version+'.0'];checks=[('strict',base+['clippy','--offline','--locked','-p','seata-client','--features','experimental_changed_commit','--test','live_java_http_global','--','-D','warnings']),('default',base+['check','--offline','--locked','-p','seata-client','--test','live_java_http_global'])]
        for label,argv in checks:
            label=version+'-'+label;print(label,flush=True);value=subprocess.run(argv,cwd=ROOT,env=env,capture_output=True,timeout=300,creationflags=subprocess.CREATE_NO_WINDOW)
            put(out/(label+'.stdout'),value.stdout);put(out/(label+'.stderr'),value.stderr);commands.append(dict(label=label,argv=argv,exit_code=value.returncode));save(out/'commands.json',commands);need(value.returncode==0,'HTTP chain target check failed: '+label+' '+value.stderr.decode(errors='replace')[-3000:])
    items=controls(packet,out)
    need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Actual HTTP chain source drift')
    save(out/'source-end.json',frozen);save(out/'result.json',dict(status='passed',globals=16,registered_branches=28,http_response_losses=4,evidence_controls=len(items),production_runtime_changed=False,whole_workspace_repeated=False,baseline_commit='45feb1c6c39563c4feab24cf6c4360a6b840e692'))
    rehash(packet);print('HTTP_GLOBAL_REGRESSION_PASS '+str(packet),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);run(parser.parse_args().packet.resolve())
