"""Instantiate complete, recataloged TCC recovery evidence counterexamples."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import zlib
from verify_tc250_gnu_tcc_recovery import verify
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
        label=case['folder'];folder=label+'/';runtime=folder+'runtime/'
        yield 'no-actual-death-'+label,obj(folder+'host-killed.json',lambda r:r['state']['State'].update(ExitCode=0))
        yield 'no-business-wait-'+label,obj(folder+'abandoned-sessions.json',lambda r:r.update(business_wait_observed=False))
        if 'UnknownOutcome' in load(base/runtime/'end-result.json')['result']:yield 'unknown-end-forged-known-'+label,obj(runtime+'end-result.json',lambda r:r.update(result='Ok(Finished)'))
        yield 'replaced-second-kernel-process-'+label,obj(folder+'host-recovered-completed.json',lambda r:r['State'].update(Pid=r['State']['Pid']+1))
        yield 'root-host-'+label,obj(folder+'host-started.json',lambda r:r['Config'].update(User='0:0'))
        yield 'writable-host-root-'+label,obj(folder+'host-started.json',lambda r:r['HostConfig'].update(ReadonlyRootfs=False))
        yield 'wrong-replay-namespace-'+label,obj(folder+'formal-pending.json',lambda r:r['started']['HostConfig'].update(NetworkMode='host'))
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
        yield 'business-advanced-before-death-'+label,{fact(label+'-killed-business'):b'1\t14\n2\t18\n'}
        yield 'abandoned-session-still-live-'+label,{fact(label+'-abandoned-session-count'):b'1\n'}
        yield 'completed-journal-valid-crc-pending-'+label,{runtime+'host.log':state((base/runtime/'host.log').read_bytes(),1)}
        yield 'pending-journal-valid-crc-completed-'+label,{folder+'pending-journal.bin':state((base/folder/'pending-journal.bin').read_bytes(),3)}
        yield 'formal-pending-wrong-state-'+label,obj(folder+'formal-pending.json',lambda r:r['result'].update(state='Completed'))
        yield 'formal-completed-wrong-executable-'+label,obj(folder+'formal-completed.json',lambda r:r.update(sha256='00'*32))
        yield 'formal-replay-no-actual-pass-'+label,{next(r['label']+'.stdout' for r in commands if r['label'].startswith(label+'-formal-completed-') and r['argv'][:2]==['docker','logs']):b'test result: FAILED. 0 passed; 1 failed;\n'}
        yield 'missing-actual-terminal-dml-'+label,{fact(label+'-actual-queries'):b''}
        yield 'pending-metrics-missing-'+label,{folder+'pending.metrics':b''}
        yield 'completed-metrics-missing-'+label,{folder+'completed.metrics':b''}
    yield 'missing-cleanup',obj('cleanup.json',lambda rows:rows[0].update(removed=False))


def run(base,work,recheck=False):
    base=Path(base).resolve();work=Path(work).resolve();need(work==Path('D:/codex-builds').resolve()/('tc250-gnu-tcc-controls-'+base.name),'Recovery counterexample work escaped owner')
    positive=verify(base);source_names=['verify_tc250_gnu_tcc_recovery.py','tc250_gnu_tcc_wire.py','tc250_gnu_tcc_lifecycle.py','tc250_gnu_tcc_controls.py'];binding=dict(base=str(base),catalog_sha256=sha(base/'catalog.json'),positive=positive,sources={name:sha(Path(__file__).with_name(name)) for name in source_names})
    if not recheck:
        changes=list(mutations(base));work.mkdir();save(work/'owner.json',binding);shutil.copytree(base,work/'scratch');(work/'deltas').mkdir();definitions=[]
        for name,files in changes:
            record=dict(name=name,changes={path:delta((base/path).read_bytes(),raw) for path,raw in files.items()});save(work/'deltas'/(name+'.json'),record);definitions.append(record)
    else:
        need(load(work/'owner.json')==binding,'Recovery counterexample source or base changed');prior=load(work/'result.json');definitions=[load(work/'deltas'/(r['name']+'.json')) for r in prior['controls']]
    target=work/'scratch';need(verify(target,base)==positive,'Intact recovery counterexample clone did not pass');results=[]
    for definition in definitions:
        modified=[]
        for relative,patch in definition['changes'].items():
            path=(target/relative).resolve();need(path.is_relative_to(target),'Recovery counterexample delta escaped scratch');raw=(base/relative).read_bytes();need(sha(base/relative)==patch['original_sha256'],'Recovery delta baseline differs')
            at=patch['offset'];length=patch['remove_bytes'];need(0<=at<=at+length<=len(raw),'Recovery delta bounds differ');path.write_bytes(raw[:at]+bytes.fromhex(patch['insert_hex'])+raw[at+length:]);need(sha(path)==patch['modified_sha256'],'Recovery instantiated counterexample bytes differ');modified.append(relative)
        catalog(target)
        try:verify(target,base)
        except (ValueError,AssertionError,KeyError) as error:reason=str(error)
        else:raise ValueError('Recovery counterexample accepted: '+definition['name'])
        finally:
            for relative in modified:shutil.copyfile(base/relative,target/relative)
            shutil.copyfile(base/'catalog.json',target/'catalog.json')
        results.append(dict(name=definition['name'],rejected=True,catalog_recomputed=True,reason=reason,delta_sha256=sha(work/'deltas'/(definition['name']+'.json'))))
    need(verify(target,base)==positive and verify(base)==positive,'Recovery original evidence changed during controls')
    result=dict(status='TC250_GNU_TCC_RECATALOGED_COUNTEREXAMPLES_REJECTED',base=binding,rejected=len(results),controls=results,full_counterexamples_instantiated=True,whole_plan_complete=False)
    if recheck:need(result==prior,'Recovery counterexample recheck differs')
    else:save(work/'result.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('work',type=Path);parser.add_argument('--recheck',action='store_true');args=parser.parse_args();result=run(args.packet,args.work,args.recheck);print(json.dumps(dict(status=result['status'],rejected=result['rejected'])))
