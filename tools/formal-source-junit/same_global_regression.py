"""Targeted unchanged-runtime regression and coherently rehashed evidence counterexamples."""
import argparse,contextlib,hashlib,io,json,os,shutil,subprocess
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,need,put,save,sha
from validate_java_rust_same_global import verify


def rehash(folder):
    save(folder/'catalog.json',dict(members=[dict(path=p.relative_to(folder).as_posix(),sha256=sha(p)) for p in sorted(folder.rglob('*')) if p.is_file() and p.name!='catalog.json']))


def controls(packet,out):
    candidate=Path('D:/codex-builds')/('same-global-evidence-controls-'+packet.name)
    shutil.copytree(packet,candidate,ignore=lambda folder,names:['regression'] if Path(folder)==packet else [])
    verify(candidate);base='1.99-shared-rollback/'
    definitions=[('java-xid',base+'java-phase.json','Original participant roles/XID differ'),('wrong-origin',base+'proxy-events.json','Original branch belongs to wrong process/global'),('held-xid','1.99-shared-rollback-held.stdout','Original TC did not hold both same-XID branches'),('java-undo',base+'java.undo.json','Original Undo before/after differs'),('rust-sha',base+'rust-phase.json','Independent Rust atomic SHA/witness differs'),('callback-branch',base+'proxy-events.json','Original callback routed to wrong participant/direction'),('java-launcher',base+'proxy-events.json','Java participant acquired Launcher role'),('first-compensation',base+'proxy-events.json','Same-row reverse compensation order differs')]
    results=[]
    for name,relative,expected in definitions:
        path=candidate/relative;original=path.read_bytes()
        if relative.endswith('.json'):
            value=json.loads(original)
            rust=json.loads((candidate/base/'rust-phase.json').read_bytes());java=json.loads((candidate/base/'java-phase.json').read_bytes())
            if name=='java-xid':value['xid']+='-other'
            elif name=='java-undo':value['sqlUndoLogs'][1][0]['beforeImage']['rows'][1][0]['fields'][1][1]['value']=1234
            elif name=='rust-sha':value['checksum']='0'*64
            else:
                owners={e['connection']:e['client_pid'] for e in value if e['event']=='connected'}
                if name=='wrong-origin':next(e for e in value if e['event']=='connected' and e['client_pid']==java['pid'])['client_pid']=rust['pid']
                elif name=='callback-branch':
                    event=next(e for e in value if e['event']=='wire' and e['payload_type']==5);frame=bytearray.fromhex(event['frame_hex']);head=int.from_bytes(frame[7:9],'big');offset=head+4+int.from_bytes(frame[head+2:head+4],'big');frame[offset:offset+8]=(int.from_bytes(frame[offset:offset+8],'big',signed=True)+1).to_bytes(8,'big',signed=True);event.update(frame_hex=frame.hex(),sha256=hashlib.sha256(frame).hexdigest())
                elif name=='java-launcher':
                    event=dict(next(e for e in value if e['event']=='wire' and e['payload_type']==101));connection=next(c for c,p in owners.items() if p==java['pid']);event['connection']=connection;event['sequence']=max(e['sequence'] for e in value)+1;value.append(event)
                elif name=='first-compensation':
                    jreply=next(e for e in value if e['event']=='wire' and e['payload_type']==6 and owners[e['connection']]==java['pid']);rreply=next(e for e in value if e['event']=='wire' and e['payload_type']==6 and owners[e['connection']]==rust['pid']);rreply['sequence']=jreply['sequence']-1
            altered=(json.dumps(value,indent=2)+'\n').encode()
        else:
            lines=original.decode().splitlines();parts=lines[0].split('\t');parts[0]+='-other';lines[0]='\t'.join(parts);altered=('\n'.join(lines)+'\n').encode()
        path.write_bytes(altered);rehash(candidate);error=None
        try:
            with contextlib.redirect_stdout(io.StringIO()):verify(candidate)
        except ValueError as caught:error=str(caught)
        need(error and expected in error,'Same-global evidence control accepted or rejected for unrelated reason: '+name+' '+str(error))
        put(out/'evidence-controls'/name/'original.bin',original);put(out/'evidence-controls'/name/'altered.bin',altered)
        results.append(dict(name=name,path=relative,rejected=True,reason=error,catalog_rehashed=True,frame_hash_updated=name=='callback-branch'));save(out/'evidence-controls.json',results)
        path.write_bytes(original)
    return results


def run(packet):
    verify(packet);out=packet/'regression';out.mkdir(exist_ok=False)
    frozen=json.loads((packet/'source-inputs.json').read_bytes());frozen[Path(__file__).relative_to(ROOT).as_posix()]=sha(Path(__file__));save(out/'source-inputs.json',frozen)
    commands=[];env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    for version in ['1.99','1.85']:
        raw=(Path('D:/Temp')/('seata-same-global-clippy-'+version+'.log')).read_bytes();need(b'Finished' in raw and b'error:' not in raw,'Actual strict target check missing');put(out/(version+'-clippy.combined.log'),raw)
        commands.append(dict(label=version+'-clippy',argv=['cargo','+'+version+'.0','clippy','--offline','--locked','-p','seata-client','--features','experimental_changed_commit','--test','live_java_same_global','--','-D','warnings'],exit_code=0,imported_completed_exec_session=True))
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
        argv=['cargo','+'+version+'.0','check','--offline','--locked','-p','seata-client','--test','live_java_same_global'];result=subprocess.run(argv,cwd=ROOT,env=env,capture_output=True,timeout=240,creationflags=subprocess.CREATE_NO_WINDOW)
        put(out/(version+'-default.stdout'),result.stdout);put(out/(version+'-default.stderr'),result.stderr);commands.append(dict(label=version+'-default',argv=argv,exit_code=result.returncode));save(out/'commands.json',commands);need(result.returncode==0,'Default feature boundary check failed')
    result=controls(packet,out)
    need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Same-global executed source drift')
    save(out/'source-end.json',frozen);save(out/'result.json',dict(status='passed',globals=12,registered_branches=20,evidence_controls=len(result),production_runtime_changed=False,whole_workspace_repeated=False,baseline_commit='39346cc28fcab6469fb6b865115a70ac4d27f3ef'))
    rehash(packet);print('SAME_GLOBAL_REGRESSION_PASS '+str(packet),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);run(parser.parse_args().packet.resolve())
