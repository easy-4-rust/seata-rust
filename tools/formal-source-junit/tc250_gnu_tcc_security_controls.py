"""Instantiate complete, recataloged TCC recovery evidence counterexamples."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import shutil
import struct
import zlib
from concurrent.futures import ProcessPoolExecutor
from verify_tc250_gnu_tcc_security import verify
from verify_tc250_matrix import load,need,sha
from tc250_recovery_controls import save,catalog
from tcc_load_controls import delta


def mutations(base):
    def obj(path,change):
        value=load(base/path);change(value);return {path:(json.dumps(value,indent=2)+'\n').encode()}
    yield 'promoted-whole-plan',obj('result.json',lambda r:r.update(whole_plan_complete=True))
    yield 'missing-cell',obj('cases.json',lambda rows:rows.pop())
    yield 'wrong-owner',obj('tc-started.json',lambda r:r['Config']['Labels'].update({'seata.tc250.recovery.owner':'foreign'}))
    yield 'writable-original',obj('tc-started.json',lambda r:next(m for m in r['Mounts'] if m['Destination']=='/original-server').update(RW=True))
    yield 'wrong-launcher',obj('tc-started.json',lambda r:r['Args'].__setitem__(-1,'SubstituteLauncher'))
    yield 'omitted-source',obj('source-inputs.json',lambda rows:rows.pop())
    commands=load(base/'commands.json')
    def fact(prefix):return next(r['label']+'.stdout' for r in commands if r['label'].startswith(prefix+'-'))
    def column(path,index,value):
        rows=(base/path).read_text().splitlines();fields=rows[0].split('\t');fields[index]=value;rows[0]='\t'.join(fields);return {path:('\n'.join(rows)+'\n').encode()}
    def state(raw,value):
        raw=bytearray(raw);at=8
        while at<len(raw):
            length=struct.unpack('>I',raw[at:at+4])[0];start=at+4
            if start+length==len(raw):raw[start+8]=value;raw[start+length-4:start+length]=struct.pack('>I',zlib.crc32(raw[start:start+length-4]))
            at=start+length
        return bytes(raw)
    for case in load(base/'cases.json'):
        label=case['folder'];folder=label+'/';runtime=folder+'runtime/';recover=case['mode']=='recover';active='host-recovered' if recover else 'host'
        if recover:yield 'no-actual-death-'+label,obj(folder+'host-killed.json',lambda r:r['state']['State'].update(ExitCode=0))
        if recover:yield 'no-business-wait-'+label,obj(folder+'abandoned-sessions.json',lambda r:r.update(business_wait_observed=False))
        if 'UnknownOutcome' in load(base/runtime/'end-result.json')['result']:yield 'unknown-end-forged-known-'+label,obj(runtime+'end-result.json',lambda r:r.update(result='Ok(Finished)'))
        yield 'replaced-second-kernel-process-'+label,obj(folder+active+'-completed.json',lambda r:r['State'].update(Pid=r['State']['Pid']+1))
        yield 'root-host-'+label,obj(folder+'host-started.json',lambda r:r['Config'].update(User='0:0'))
        yield 'writable-host-root-'+label,obj(folder+'host-started.json',lambda r:r['HostConfig'].update(ReadonlyRootfs=False))
        if recover:yield 'wrong-replay-namespace-'+label,obj(folder+'formal-pending.json',lambda r:r['started']['HostConfig'].update(NetworkMode='host'))
        def frame(rows,code,old,new):
            row=next(r for r in rows if r.get('payload_type')==code and old in bytes.fromhex(r['frame_hex']));raw=bytes.fromhex(row['frame_hex']);need(old in raw,'TCC wire control target absent');raw=raw.replace(old,new);row.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())
        yield 'wrong-original-version-'+label,obj(folder+'proxy-events.json',lambda rows:frame(rows,102,b'2.5.0',b'2.8.0'))
        yield 'rounded-report-rehashed-'+label,obj(folder+'proxy-events.json',lambda rows:frame(rows,13,b'1.23000000000000000000000000001',b'1.23000000000000000000000000002'))
        yield 'changed-latest-callback-'+label,obj(folder+'proxy-events.json',lambda rows:frame(rows,3 if case['direction']=='commit' else 5,b'1.23000000000000000000000000001',b'1.23000000000000000000000000002'))
        yield 'fence-not-terminal-'+label,column(fact(label+'-final-fence'),3,'1')
        yield 'context-corrupt-sha-'+label,column(fact(label+'-final-context'),8,'00'*32)
        yield 'context-wrong-revision-'+label,column(fact(label+'-final-context'),2,'9')
        yield 'context-wrong-engine-'+label,column(fact(label+'-final-context'),6,b'00000000-0000-0000-0000-000000000000'.hex())
        yield 'tc-still-active-'+label,{fact(label+'-final-tc'):b'1\t0\t0\n'}
        if recover:yield 'business-advanced-before-death-'+label,{fact(label+'-killed-business'):b'1\t14\n2\t18\n'}
        if recover:yield 'abandoned-session-still-live-'+label,{fact(label+'-abandoned-session-count'):b'1\n'}
        yield 'completed-journal-valid-crc-pending-'+label,{runtime+'host.log':state((base/runtime/'host.log').read_bytes(),1)}
        if recover:yield 'pending-journal-valid-crc-completed-'+label,{folder+'pending-journal.bin':state((base/folder/'pending-journal.bin').read_bytes(),3)}
        if recover:yield 'formal-pending-wrong-state-'+label,obj(folder+'formal-pending.json',lambda r:r['result'].update(state='Completed'))
        yield 'formal-completed-wrong-executable-'+label,obj(folder+'formal-completed.json',lambda r:r.update(sha256='00'*32))
        yield 'formal-replay-no-actual-pass-'+label,{next(r['label']+'.stdout' for r in commands if r['label'].startswith(label+'-formal-completed-') and r['argv'][:2]==['docker','logs']):b'test result: FAILED. 0 passed; 1 failed;\n'}
        yield 'missing-actual-terminal-dml-'+label,{fact(label+'-actual-queries'):b''}
        if recover:yield 'pending-metrics-missing-'+label,{folder+'pending.metrics':b''}
        yield 'completed-metrics-missing-'+label,{folder+'completed.metrics':b''}
    yield 'missing-cleanup',obj('cleanup.json',lambda rows:rows[0].update(removed=False))


    yield 'server-secure-transport-off',{fact('tcc-security-server-policy'):(base/fact('tcc-security-server-policy')).read_bytes().replace(b'1\tTLSv1.3',b'0\tTLSv1.3',1)}
    yield 'tc-database-not-verify-identity',{'application.yml':(base/'application.yml').read_bytes().replace(b'VERIFY_IDENTITY',b'PREFERRED')}
    for version in ['1.99','1.85']:
        for user in ['tcc_tls_writer','tcc_rm_one','tcc_rm_two']:
            path=fact(version+'-grants-'+user);yield 'broad-role-'+version+'-'+user,{path:(base/path).read_bytes()+('GRANT ALL PRIVILEGES ON `admission`.* TO `'+user+'`@`%`\n').encode()}
            path='privileges/'+version+'-'+user+'-probes.json';yield 'forbidden-fence-identity-admitted-'+version+'-'+user,obj(path,lambda rows:next(r for r in rows if r['name']=='fence_identity').update(allowed=True,exit_code=0))
        for scenario in ['wrong_root','wrong_san','missing_client','wrong_client','wrong_password']:
            path='tls-refusals/'+version+'-tls-'+scenario+'/result.json'
            yield 'refusal-contacted-tc-'+version+'-'+scenario,obj(path,lambda r:r.update(tc_contacted=True))
            yield 'refusal-opened-journal-'+version+'-'+scenario,obj(path,lambda r:r.update(journal_exists=True))
            yield 'wrong-refusal-stage-'+version+'-'+scenario,obj(path,lambda r:r['error'].update(stage='journal_open'))
    def observed(change):
        value=load(base/'independent-observer/result.json');change(value);return {'independent-observer/result.json':(json.dumps(value,indent=2)+'\n').encode(),'independent-observer/actors.json':(json.dumps(value['actors'],indent=2)+'\n').encode()}
    yield 'actual-role-environment-wrong-digest',observed(lambda r:next(a for a in r['actors'] if 'SEATA_TCC_WRITER_PASSWORD' in a['credential_environment_sha256'])['credential_environment_sha256'].update(SEATA_TCC_WRITER_PASSWORD='00'*32))
    yield 'actual-environment-observer-not-complete',observed(lambda r:r.update(credential_actors=49))
    for case in load(base/'cases.json'):
        label=case['folder'];folder=label+'/';path=fact(label+'-role-tls-sessions');raw=(base/path).read_bytes();yield 'actual-session-not-tls13-'+label,{path:raw.replace(b'TLSv1.3',b'TLSv1.2',1)}
        yield 'actual-role-sessions-leaked-'+label,{fact(label+'-role-sessions-closed'):b'999\ttcc_rm_one\n'}
        yield 'actual-tc-db-not-tls13-'+label,{fact(label+'-tc-tls-sessions'):(base/fact(label+'-tc-tls-sessions')).read_bytes().replace(b'TLSv1.3',b'TLSv1.2',1)}
        role='host-recovered' if case['mode']=='recover' else 'host'
        yield 'host-used-writer-principal-'+label,obj(folder+role+'-host-config.json',lambda r:r['database'].update(user='tcc_tls_writer'))
    owner=load(base/'tc-started.json')['Config']['Labels']['seata.tc250.recovery.owner'];work=Path('D:/codex-builds')/('tc250-gnu-tcc-security-'+owner);private=(work/'runtime/application.yml').read_text(encoding='utf-8');password,=re.findall(r'^      password: (.+)$',private,re.M);path=fact('mysql-java-truststore')
    yield 'actual-private-password-exported',{path:(base/path).read_bytes()+password.encode()+b'\n'}
    key=next(p for p in (work/'mysql-server-tls').glob('*.key.pem'));yield 'actual-private-key-exported',{path:(base/path).read_bytes()+key.read_bytes()}


def worker(base,work,index,definitions,positive):
    base=Path(base);work=Path(work);target=work/('scratch-'+str(index));need(verify(target,base)==positive,'Intact complete secure counterexample clone did not pass');results=[]
    for definition in definitions:
        modified=[]
        for relative,patch in definition['changes'].items():
            path=(target/relative).resolve();need(path.is_relative_to(target),'Secure counterexample escaped owned clone');raw=(base/relative).read_bytes();need(hashlib.sha256(raw).hexdigest()==patch['original_sha256'],'Secure counterexample original bytes changed');at=patch['offset'];size=patch['remove_bytes'];need(0<=at<=at+size<=len(raw),'Secure counterexample delta bounds invalid');path.write_bytes(raw[:at]+bytes.fromhex(patch['insert_hex'])+raw[at+size:]);need(sha(path)==patch['modified_sha256'],'Secure counterexample instantiation differs');modified.append(relative)
        catalog(target)
        try:verify(target,base)
        except (ValueError,AssertionError,KeyError) as error:reason=str(error)
        else:raise ValueError('Secure counterexample accepted: '+definition['name'])
        finally:
            for relative in modified:shutil.copyfile(base/relative,target/relative)
            shutil.copyfile(base/'catalog.json',target/'catalog.json')
        results.append(dict(name=definition['name'],rejected=True,catalog_recomputed=True,reason=reason,delta_sha256=sha(work/'deltas'/(definition['name']+'.json')),worker=index));save(work/('worker-'+str(index)+'-progress.json'),results)
    need(verify(target,base)==positive,'Restored secure full clone did not pass');return results


def run(base,work,recheck=False):
    base=Path(base).resolve();work=Path(work).resolve();need(work==Path('D:/codex-builds').resolve()/('tc250-gnu-tcc-security-controls-'+base.name),'Secure counterexamples escaped owner');positive=verify(base)
    names=['verify_tc250_gnu_tcc_security.py','tc250_gnu_tcc_security_wire.py','tc250_gnu_tcc_security_lifecycle.py','tc250_gnu_tcc_security_database.py','tc250_gnu_tcc_security_controls.py','tc250_gnu_tcc_security_observer.py','verify_linux_tcc_security.py','verify_linux_tcc_host.py'];binding=dict(base=str(base),catalog_sha256=sha(base/'catalog.json'),positive=positive,sources={name:sha(Path(__file__).with_name(name)) for name in names})
    if not recheck:
        changes=list(mutations(base));need(len({name for name,files in changes})==len(changes),'Duplicate secure counterexample name');work.mkdir();save(work/'owner.json',binding);(work/'deltas').mkdir();definitions=[]
        for name,files in changes:
            definition=dict(name=name,changes={path:delta((base/path).read_bytes(),raw) for path,raw in files.items()});save(work/'deltas'/(name+'.json'),definition);definitions.append(definition)
        for index in range(4):shutil.copytree(base,work/('scratch-'+str(index)))
    else:
        need(load(work/'owner.json')==binding,'Secure counterexample source/base changed');prior=load(work/'result.json');definitions=[load(work/'deltas'/(row['name']+'.json')) for row in prior['controls']]
    results=[]
    with ProcessPoolExecutor(max_workers=4) as executor:
        futures=[executor.submit(worker,str(base),str(work),index,definitions[index::4],positive) for index in range(4)]
        for future in futures:results.extend(future.result())
    by_name={r['name']:r for r in results};ordered=[by_name[r['name']] for r in definitions];need(verify(base)==positive,'Secure original evidence changed during counterexamples');result=dict(status='TC250_GNU_TCC_SECURITY_FULL_COUNTEREXAMPLES_REJECTED',base=binding,rejected=len(ordered),controls=ordered,workers=4,full_counterexamples_instantiated=True,whole_plan_complete=False)
    if recheck:need(result==prior,'Secure full counterexample replay differs')
    else:save(work/'result.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('work',type=Path);parser.add_argument('--recheck',action='store_true');args=parser.parse_args();result=run(args.packet,args.work,args.recheck);print(json.dumps(dict(status=result['status'],rejected=result['rejected'],workers=4)),flush=True)
