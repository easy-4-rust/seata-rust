"""Full recataloged host-recovery counterexamples with retained exact byte deltas."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import zlib
from verify_tc250_recovery import verify
from verify_tc250_matrix import load,need,sha
from tcc_load_controls import delta


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def catalog(folder):save(folder/'catalog.json',[dict(path=p.relative_to(folder).as_posix(),sha256=sha(p)) for p in sorted(folder.rglob('*')) if p.is_file() and p.name!='catalog.json'])


def mutations(base):
    def obj(path,change):
        value=load(base/path);change(value);return {path:(json.dumps(value,indent=2)+'\n').encode()}
    yield 'promoted-whole-plan',obj('result.json',lambda r:r.update(whole_plan_complete=True))
    yield 'missing-recovery-case',obj('cases.json',lambda r:r.pop())
    yield 'substituted-launcher',obj('tc-started.json',lambda r:r['Args'].__setitem__(r['Args'].index('org.springframework.boot.loader.PropertiesLauncher'),'org.springframework.boot.loader.launch.PropertiesLauncher'))
    yield 'writable-original-release',obj('tc-started.json',lambda r:next(m for m in r['Mounts'] if m['Destination']=='/original-server').update(RW=True))
    yield 'wrong-runtime-owner',obj('tc-started.json',lambda r:r['Config']['Labels'].update({'seata.tc250.recovery.owner':'foreign'}))
    yield 'omitted-source',obj('source-inputs.json',lambda r:r.pop(0))
    yield 'experimental-normal-host',obj('artifacts.json',lambda r:r['1.99-seata-mysql-rm-host']['compiler_artifact'].update(features=['experimental_changed_commit']))
    def edit_frames(path,change):
        def edit(rows):
            change(rows)
            for index,row in enumerate(rows,1):row['sequence']=index
        return obj(path,edit)
    def rehash(row,change):
        raw=bytearray.fromhex(row['frame_hex']);change(raw);row.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())
    yield 'newer-server-on-original-wire',edit_frames('1.99-commit/proxy-events.json',lambda rows:rehash(next(r for r in rows if r.get('payload_type')==102),lambda raw:raw.__setitem__(slice(-5,None),b'2.8.0')))
    yield 'successful-exit-instead-of-kill',obj('1.99-commit/host-one-killed.json',lambda r:r.update(exit_code=0))
    yield 'no-live-pending-before-kill',obj('1.99-rollback/host-one-killed.json',lambda r:r.update(pending_observed=False))
    yield 'pending-already-completed',obj('1.85-rollback/runtime/pending-reopened.json',lambda r:r.update(state='Completed'))
    undo='1.99-commit/runtime/original.undo.json';yield 'rewritten-original-undo',{undo:(base/undo).read_bytes()+b' '}
    commands=load(base/'commands.json')
    def fact(prefix):return next(r['label']+'.stdout' for r in commands if r['label'].startswith(prefix+'-'))
    corrupt=fact('1.99-commit-corrupt-undo');raw=(base/corrupt).read_bytes();yield 'stored-corruption-not-original-alteration',{corrupt:raw.strip()+b'20\n'}
    yield 'wrong-restored-sha',obj('1.85-commit/runtime/restored.json',lambda r:r.update(sha256='0'*64))
    business=fact('1.99-rollback-rejected-business');yield 'business-advanced-during-refusal',{business:b'10\n'}
    control=fact('1.85-commit-rejected-control');fields=(base/control).read_bytes().split(b'\t');fields[2]=b'1'
    changes={control:b'\t'.join(fields)};changes.update(obj('cases.json',lambda rows:next(r for r in rows if r['folder']=='1.85-commit')['rejected_control'].__setitem__(2,'1')))
    yield 'premature-terminal-control',changes
    def replace_last_state(raw,state):
        raw=bytearray(raw);at=8
        while at<len(raw):
            length=struct.unpack('>I',raw[at:at+4])[0];start=at+4
            if start+length==len(raw):raw[start+8]=state;raw[start+length-4:start+length]=struct.pack('>I',zlib.crc32(raw[start:start+length-4]))
            at=start+length
        return bytes(raw)
    ledger='1.99-rollback/runtime/branches.log';yield 'pending-final-journal-with-valid-crc',{ledger:replace_last_state((base/ledger).read_bytes(),1)}
    pending='1.85-commit/runtime/pending-journal.bin';ledger='1.85-commit/runtime/branches.log';before=(base/pending).read_bytes();changed=replace_last_state(before,3)
    yield 'premature-completed-journal-with-valid-crc',{pending:changed,ledger:changed+(base/ledger).read_bytes()[len(before):]}
    yield 'replaced-second-host-pid',obj('1.85-rollback/host-two-command.json',lambda r:r.update(pid=r['pid']+1))
    yield 'replaced-journal-path',obj('1.99-commit/runtime/host-two-host.json',lambda r:r['journal'].update(path=r['journal']['path']+'.replacement'))
    path='1.85-rollback/rejected.metrics';raw=(base/path).read_bytes();old=b'seata_rm_journal_branches{phase="rollback",state="completed"} 0';need(old in raw,'Recovery metric control target missing')
    yield 'completed-while-undo-corrupt',{path:raw.replace(old,old[:-1]+b'1',1)}
    path='1.99-commit/completed.metrics';raw=(base/path).read_bytes();changed,count=re.subn(rb'(seata_rm_resource_attempts_total\{phase="commit",operation="recover"\}) \d+',rb'\g<1> 0',raw);need(count==1,'Recovery attempt control target missing')
    yield 'missing-actual-resource-recovery',{path:changed}
    yield 'missing-container-cleanup',obj('cleanup.json',lambda rows:rows[0].update(removed=False))
    yield 'resent-business-end-metadata',obj('1.85-commit/runtime/end-started.json',lambda r:r.update(attempts=2))
    def duplicate_end(rows):
        request=next(r for r in rows if r.get('payload_type')==7);reply=next(r for r in rows if r.get('payload_type')==8 and r['connection']==request['connection'] and r['id']==request['id']);identifier=request['id']+100000
        for source in [request,reply]:
            row=copy.deepcopy(source);row['id']=identifier;rehash(row,lambda raw:raw.__setitem__(slice(12,16),identifier.to_bytes(4,'big',signed=True)));rows.append(row)
    yield 'resent-actual-original-end',edit_frames('1.99-commit/proxy-events.json',duplicate_end)
    yield 'self-reported-socket-owner',obj('1.99-rollback/proxy-events.json',lambda rows:next(r for r in rows if r['event']=='connected').update(owner_api='metadata-only'))
    for case in load(base/'cases.json'):
        path=case['folder']+'/proxy-events.json';code=4 if case['direction']=='commit' else 6;failed,success=(6,5) if case['direction']=='commit' else (9,8)
        def change_identity(rows,code=code):
            row=next(r for r in rows if r.get('payload_type')==code)
            def branch(raw):
                at=int.from_bytes(raw[7:9],'big')+4;at+=2+int.from_bytes(raw[at:at+2],'big');raw[at+7]^=1
            rehash(row,branch)
        yield 'changed-original-reply-'+case['folder'],edit_frames(path,change_identity)
        def no_refusal(rows,code=code,failed=failed,success=success):
            changed=0
            for row in rows:
                if row.get('payload_type')==code and bytes.fromhex(row['frame_hex'])[-1]==failed:rehash(row,lambda raw:raw.__setitem__(-1,success));changed+=1
            need(changed>0,'Recovery original refusal control target missing')
        yield 'missing-original-refusal-'+case['folder'],edit_frames(path,no_refusal)


def run(base,work,recheck=False):
    base=Path(base).resolve();work=Path(work).resolve();need(work==Path('D:/codex-builds').resolve()/('tc250-recovery-controls-'+base.name),'Recovery counterexample work escaped owner')
    positive=verify(base);source_names=['verify_tc250_recovery.py','tc250_recovery_wire.py','tc250_recovery_controls.py'];binding=dict(base=str(base),catalog_sha256=sha(base/'catalog.json'),positive=positive,sources={name:sha(Path(__file__).with_name(name)) for name in source_names})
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
    result=dict(status='TC250_RECOVERY_RECATALOGED_COUNTEREXAMPLES_REJECTED',base=binding,rejected=len(results),controls=results,full_counterexamples_instantiated=True,whole_plan_complete=False)
    if recheck:need(result==prior,'Recovery counterexample recheck differs')
    else:save(work/'result.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('work',type=Path);parser.add_argument('--recheck',action='store_true');args=parser.parse_args();result=run(args.packet,args.work,args.recheck);print(json.dumps(dict(status=result['status'],rejected=result['rejected'])))
