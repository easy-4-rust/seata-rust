"""Actual recataloged GNU AT death/refusal/restoration evidence counterexamples."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import zlib
from verify_tc250_gnu_at_recovery import verify
from verify_tc250_matrix import load,need,sha
from tc250_recovery_controls import save,catalog
from tcc_load_controls import delta


def mutations(base):
    def obj(path,change):
        value=load(base/path);change(value);return {path:(json.dumps(value,indent=2)+'\n').encode()}
    commands=load(base/'commands.json')
    def fact(prefix):return next(r['label']+'.stdout' for r in commands if r['label'].startswith(prefix+'-'))
    yield 'promoted-whole-plan',obj('result.json',lambda r:r.update(whole_plan_complete=True))
    yield 'wrong-platform',obj('result.json',lambda r:r.update(platform='Windows'))
    yield 'missing-case',obj('cases.json',lambda rows:rows.pop())
    yield 'wrong-original-owner',obj('tc-started.json',lambda r:r['Config']['Labels'].update({'seata.tc250.recovery.owner':'foreign'}))
    yield 'writable-original-release',obj('tc-started.json',lambda r:next(m for m in r['Mounts'] if m['Destination']=='/original-server').update(RW=True))
    yield 'experimental-host',obj('artifacts.json',lambda r:r['1.99-seata-mysql-rm-host']['compiler_artifact'].update(features=['experimental_changed_commit']))
    yield 'omitted-source',obj('source-inputs.json',lambda rows:rows.pop())
    yield 'missing-cleanup',obj('cleanup.json',lambda rows:rows[0].update(removed=False))
    def final_state(raw,value):
        raw=bytearray(raw);at=8
        while at<len(raw):
            size=int.from_bytes(raw[at:at+4],'big');start=at+4
            if start+size==len(raw):raw[start+8]=value;raw[start+size-4:start+size]=struct.pack('>I',zlib.crc32(raw[start:start+size-4]))
            at=start+size
        return bytes(raw)
    for case in load(base/'cases.json'):
        label=case['folder'];folder=label+'/';runtime=folder+'runtime/'
        yield 'clean-exit-instead-of-sigkill-'+label,obj(folder+'host-one-killed.json',lambda r:r['state']['State'].update(ExitCode=0))
        yield 'replaced-second-process-'+label,obj(folder+'host-two-completed.json',lambda r:r['State'].update(Pid=r['State']['Pid']+1))
        yield 'failed-original-producer-'+label,obj(folder+'producer-ended.json',lambda r:r['State'].update(ExitCode=101))
        path=runtime+'original.undo.json';yield 'rewritten-original-undo-'+label,{path:(base/path).read_bytes()+b' '}
        path=runtime+'tampered-undo.bin';yield 'no-actual-undo-corruption-'+label,{path:(base/runtime/'original.undo.json').read_bytes()}
        yield 'business-advanced-while-refused-'+label,{fact(label+'-rejected-business'):b'10\n'}
        yield 'pending-not-formally-reopened-'+label,obj(runtime+'pending-reopened.json',lambda r:r.update(state='Completed'))
        path=runtime+'branches.log';yield 'unfinished-final-valid-crc-'+label,{path:final_state((base/path).read_bytes(),1)}
        yield 'wrong-restored-original-sha-'+label,obj(runtime+'restored.json',lambda r:r.update(sha256='00'*32))
        yield 'writable-host-configuration-'+label,obj(folder+'host-one-started.json',lambda r:next(m for m in r['Mounts'] if m['Destination']=='/config').update(RW=True))
        yield 'missing-real-control-wait-'+label,obj(folder+'abandoned-sessions.json',lambda r:r.update(control_wait_observed=False))
        yield 'changed-host-journal-'+label,obj(runtime+'config/host.json',lambda r:r['journal'].update(path='/journal/replacement.log'))
        path=fact(label+'-listener-closed');command=next(r for r in commands if r['label']+'.stdout'==path)
        yield 'forged-listener-closure-'+label,obj('commands.json',lambda rows:next(r for r in rows if r['label']==command['label'])['argv'].__setitem__(-1,'echo closed'))
        def change_callback(rows):
            row=next(r for r in rows if r.get('payload_type')==(3 if case['direction']=='commit' else 5));raw=bytearray.fromhex(row['frame_hex']);at=int.from_bytes(raw[7:9],'big')+2;length=int.from_bytes(raw[at:at+2],'big');raw[at+2+length-1]^=1;row.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())
        yield 'changed-original-callback-'+label,obj(folder+'proxy-events.json',change_callback)
        path=folder+'rejected.metrics';raw=(base/path).read_bytes();needle=('seata_mysql_control_total{operation="'+case['direction']+'",outcome="before_commit_error"} ').encode();pattern=re.escape(needle)+rb'\d+'
        changed,count=re.subn(pattern,lambda m:needle+b'0'*(len(m.group())-len(needle)),raw);need(count==1 and changed!=raw,'GNU AT real refusal metric control target missing')
        http=fact(label+'-rejected-metrics');original_http=(base/http).read_bytes();need(raw in original_http,'GNU AT actual HTTP response did not retain contiguous metric body')
        yield 'no-real-checksum-refusal-'+label,{path:changed,http:original_http.replace(raw,changed)}
        if case['direction']=='rollback':yield 'unknown-end-forged-known-'+label,obj(runtime+'end-result.json',lambda r:r.update(unknown=False))


def run(base,work,recheck=False):
    base=Path(base).resolve();work=Path(work).resolve();need(work==Path('D:/codex-builds').resolve()/('tc250-gnu-at-controls-'+base.name),'Recovery counterexample work escaped owner')
    positive=verify(base);source_names=['verify_tc250_gnu_at_recovery.py','tc250_gnu_recovery_wire.py','tc250_gnu_at_lifecycle.py','tc250_gnu_at_controls.py'];binding=dict(base=str(base),catalog_sha256=sha(base/'catalog.json'),positive=positive,sources={name:sha(Path(__file__).with_name(name)) for name in source_names})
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
    result=dict(status='TC250_GNU_AT_RECATALOGED_COUNTEREXAMPLES_REJECTED',base=binding,rejected=len(results),controls=results,full_counterexamples_instantiated=True,whole_plan_complete=False)
    if recheck:need(result==prior,'Recovery counterexample recheck differs')
    else:save(work/'result.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('work',type=Path);parser.add_argument('--recheck',action='store_true');args=parser.parse_args();result=run(args.packet,args.work,args.recheck);print(json.dumps(dict(status=result['status'],rejected=result['rejected'])))
