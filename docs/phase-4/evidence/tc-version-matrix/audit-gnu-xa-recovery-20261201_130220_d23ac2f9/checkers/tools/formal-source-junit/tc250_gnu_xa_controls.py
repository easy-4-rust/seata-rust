"""Instantiate full recataloged original XA recovery counterexamples."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import zlib
from verify_tc250_gnu_xa_recovery import verify
from verify_tc250_matrix import load,need,sha
from tc250_recovery_controls import save,catalog
from tcc_load_controls import delta


def mutations(base):
    def obj(path,change):
        value=load(base/path);change(value);return {path:(json.dumps(value,indent=2)+'\n').encode()}
    commands=load(base/'commands.json')
    def fact(prefix):return next(r['label']+'.stdout' for r in commands if r['label'].startswith(prefix+'-'))
    def column(path,index,value):
        rows=(base/path).read_text(encoding='utf-8').splitlines();fields=rows[0].split('\t');fields[index]=value;rows[0]='\t'.join(fields);return {path:('\n'.join(rows)+'\n').encode()}
    def state(raw,value):
        raw=bytearray(raw);at=8
        while at<len(raw):
            length=struct.unpack('>I',raw[at:at+4])[0];start=at+4
            if start+length==len(raw):raw[start+8]=value;raw[start+length-4:start+length]=struct.pack('>I',zlib.crc32(raw[start:start+length-4]))
            at=start+length
        return bytes(raw)
    yield 'promoted-whole-plan',obj('result.json',lambda r:r.update(whole_plan_complete=True))
    yield 'missing-cell',obj('cases.json',lambda rows:rows.pop())
    yield 'wrong-owner',obj('tc-started.json',lambda r:r['Config']['Labels'].update({'seata.tc250.recovery.owner':'foreign'}))
    yield 'writable-original',obj('tc-started.json',lambda r:next(m for m in r['Mounts'] if m['Destination']=='/original-server').update(RW=True))
    yield 'wrong-launcher',obj('tc-started.json',lambda r:r['Args'].__setitem__(-1,'SubstituteLauncher'))
    yield 'omitted-source',obj('source-inputs.json',lambda rows:rows.pop())
    yield 'experimental-normal-host',obj('artifacts.json',lambda r:r['1.99-seata-mysql-rm-host']['compiler_artifact'].update(features=['experimental_changed_commit','xa']))
    yield 'missing-cleanup',obj('cleanup.json',lambda rows:rows[0].update(removed=False))
    for case in load(base/'cases.json'):
        label=case['folder'];folder=label+'/';runtime=folder+'runtime/'
        yield 'no-actual-kill-'+label,obj(folder+'host-killed.json',lambda r:r['state']['State'].update(ExitCode=0))
        yield 'no-control-wait-'+label,obj(folder+'abandoned-sessions.json',lambda r:r.update(control_wait_observed=False))
        yield 'replaced-second-kernel-process-'+label,obj(folder+'host-two-completed.json',lambda r:r['State'].update(Pid=r['State']['Pid']+1))
        yield 'root-host-'+label,obj(folder+'host-one-started.json',lambda r:r['Config'].update(User='0:0'))
        yield 'writable-host-config-'+label,obj(folder+'host-one-started.json',lambda r:next(m for m in r['Mounts'] if m['Destination']=='/config').update(RW=True))
        yield 'third-host-failed-'+label,obj(folder+'host-three-ended.json',lambda r:r['State'].update(ExitCode=1))
        def frame(rows,code,old,new):
            row=next(r for r in rows if r.get('payload_type')==code and old in bytes.fromhex(r['frame_hex']));raw=bytes.fromhex(row['frame_hex']).replace(old,new);row.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())
        yield 'wrong-original-wire-version-'+label,obj(folder+'proxy-events.json',lambda rows:frame(rows,102,b'2.5.0',b'2.8.0'))
        xid=case['checkpoint']['xid'].encode();changed=xid[:-1]+(b'1' if xid[-1:]!=b'1' else b'2')
        yield 'changed-original-callback-'+label,obj(folder+'proxy-events.json',lambda rows:frame(rows,3 if case['direction']=='commit' else 5,xid,changed))
        yield 'typed-unknown-forged-observed-'+label,obj(runtime+'proof/original-java-xa-end-result.json',lambda r:r['observation'].update(kind='observed'))
        yield 'lost-original-unknown-counter-'+label,obj(runtime+'proof/original-java-xa-end-result.json',lambda r:r['metrics_after'].update(unknown=0))
        yield 'wrong-prepared-format-'+label,column(fact(label+'-prepared'),0,'9753')
        yield 'wrong-prepared-gtrid-length-'+label,column(fact(label+'-prepared'),1,'1')
        yield 'lost-prepared-at-death-'+label,{fact(label+'-killed-prepared'):b''}
        yield 'visible-before-native-end-'+label,{fact(label+'-killed-business'):b'1\t42\n'}
        yield 'physical-control-not-terminal-'+label,column(fact(label+'-final-control'),3,'0')
        path=fact(label+'-final-witness');yield 'wrong-physical-witness-'+label,{path:b'' if case['direction']=='commit' else b'forged\n'}
        yield 'wrong-engine-binding-'+label,column(fact(label+'-final-auxiliary'),6,b'00000000-0000-0000-0000-000000000000'.hex())
        path=fact(label+'-actual-queries');lines=(base/path).read_text(encoding='utf-8').splitlines();changes=0
        for index,line in enumerate(lines):
            fields=line.split('\t');raw=bytes.fromhex(fields[2])
            if raw.startswith(b'XA COMMIT ') or raw.startswith(b'XA ROLLBACK '):
                fields[2]=raw.replace(b',9752',b',9753').hex();lines[index]='\t'.join(fields);changes+=1
        need(changes==1,'XA native end control target differs');yield 'changed-native-end-identity-'+label,{path:('\n'.join(lines)+'\n').encode()}
        old=(base/folder/'pending-journal.bin').read_bytes();new=state(old,3);final=runtime+'branches.log'
        yield 'premature-completed-valid-crc-'+label,{folder+'pending-journal.bin':new,final:new+(base/final).read_bytes()[len(old):]}
        yield 'unfinished-final-valid-crc-'+label,{final:state((base/final).read_bytes(),1)}
        for name,state_name in [('reopened-pending.metrics','pending'),('reopened-completed.metrics','completed')]:
            path=folder+name;raw=(base/path).read_bytes();needle=('seata_rm_journal_branches{phase="'+case['direction']+'",state="'+state_name+'"} 1\n').encode();need(needle in raw,'XA reopened metric target missing')
            yield 'missing-'+state_name+'-formal-reopen-'+label,{path:raw.replace(needle,needle[:-2]+b'0\n')}
        yield 'recovered-host-substituted-'+label,obj(folder+'host-two-command.json',lambda r:r.update(sha256='00'*32))
        path=folder+'host-three.stdout';lines=(base/path).read_bytes().splitlines(keepends=True);value=json.loads(lines[-1]);value['clean']=False;lines[-1]=json.dumps(value).encode()+b'\n'
        yield 'completed-reopen-not-clean-'+label,{path:b''.join(lines)}
        path=runtime+'producer-journal/branches.log';yield 'producer-retained-callback-journal-'+label,{path:(base/path).read_bytes()+b'x'}
        yield 'tc-still-active-'+label,{fact(label+'-final-tc'):b'1\t0\t0\n'}


def run(base,work,recheck=False):
    base=Path(base).resolve();work=Path(work).resolve();need(work==Path('D:/codex-builds').resolve()/('tc250-gnu-xa-controls-'+base.name),'Recovery counterexample work escaped owner')
    positive=verify(base);source_names=['verify_tc250_gnu_xa_recovery.py','tc250_xa_identity.py','tc250_gnu_xa_wire.py','tc250_gnu_xa_lifecycle.py','tc250_gnu_xa_controls.py','validate_linux_xa_end_trace.py'];binding=dict(base=str(base),catalog_sha256=sha(base/'catalog.json'),positive=positive,sources={name:sha(Path(__file__).with_name(name)) for name in source_names})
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
    result=dict(status='TC250_GNU_XA_RECATALOGED_COUNTEREXAMPLES_REJECTED',base=binding,rejected=len(results),controls=results,full_counterexamples_instantiated=True,whole_plan_complete=False)
    if recheck:need(result==prior,'Recovery counterexample recheck differs')
    else:save(work/'result.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('work',type=Path);parser.add_argument('--recheck',action='store_true');args=parser.parse_args();result=run(args.packet,args.work,args.recheck);print(json.dumps(dict(status=result['status'],rejected=result['rejected'])))
