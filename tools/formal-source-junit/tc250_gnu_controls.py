"""Full two-run GNU evidence counterexamples with synchronized selected copies."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from verify_tc250_gnu_matrix import verify
from verify_tc250_matrix import load,need,sha
from tc250_recovery_controls import save,catalog as run_catalog
from tc250_gnu_bundle import catalog as bundle_catalog
from tcc_load_controls import delta


def catalog(folder):
    for role in ['primary','remainder']:run_catalog(folder/'runs'/role)
    bundle_catalog(folder)


def mutations(base):
    def obj(path,change):
        value=load(base/path);change(value);return {path:(json.dumps(value,indent=2)+'\n').encode()}
    yield 'whole-plan-promoted',obj('result.json',lambda r:r.update(whole_plan_complete=True))
    yield 'repeated-transactions-concealed',obj('assembly.json',lambda r:r.update(runtime_transactions_repeated=True))
    yield 'missing-selected-case',obj('cases.json',lambda rows:rows.pop())
    yield 'missing-origin-folder',obj('assembly.json',lambda r:r['members'][0]['selected_folders'].pop())
    yield 'omitted-source',obj('runs/primary/source-inputs.json',lambda rows:rows.pop())
    yield 'wrong-original-owner',obj('runs/primary/tc-started.json',lambda r:r['Config']['Labels'].update({'seata.tc250.recovery.owner':'foreign'}))
    yield 'writable-original-release',obj('runs/remainder/tc-started.json',lambda r:next(m for m in r['Mounts'] if m['Destination']=='/original-server').update(RW=True))
    yield 'missing-resource-cleanup',obj('runs/primary/cleanup.json',lambda rows:rows[0].update(removed=False))
    yield 'host-platform-artifact',obj('runs/primary/artifacts.json',lambda r:r['1.99-live_tcc_java'].update(target='x86_64-pc-windows-msvc'))
    yield 'omitted-gnu-feature',obj('runs/remainder/artifacts.json',lambda r:r['1.85-live_xa_java']['compiler_artifact'].update(features=[]))
    for version in ['1.99','1.85']:
        yield 'root-path-unit-'+version,obj('runs/primary/gnu-path-units-'+version+'.json',lambda r:r['started']['Config'].update(User='0'))
    for member in load(base/'assembly.json')['members']:
        role=member['role'];prefix='runs/'+role+'/'
        commands=load(base/prefix/'commands.json')
        def fact(name):return prefix+next(r['label']+'.stdout' for r in commands if r['label'].startswith(name+'-'))
        for case in load(base/prefix/'cases.json'):
            label=case['folder'];inside=prefix+label+'/'
            def linked(name,change):
                changes=obj(inside+name,change);changes[label+'/'+name]=changes[inside+name];return changes
            def rehash(rows,code,change):
                row=next(r for r in rows if r.get('payload_type')==code);raw=bytearray.fromhex(row['frame_hex']);change(raw);row.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())
            yield 'root-business-client-'+label,linked('client-started.json',lambda r:r['Config'].update(User='0'))
            yield 'changed-original-version-'+label,linked('proxy-events.json',lambda rows:rehash(rows,102,lambda raw:raw.__setitem__(slice(-5,None),b'2.8.0')))
            def changed_identity(rows):
                row=next(r for r in rows if r.get('payload_type')==(3 if case['direction']=='commit' else 5));raw=bytearray.fromhex(row['frame_hex']);at=int.from_bytes(raw[7:9],'big')+2;length=int.from_bytes(raw[at:at+2],'big');raw[at+2+length-1]^=1;row.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())
            yield 'changed-original-callback-'+label,linked('proxy-events.json',changed_identity)
            if case['branch_type']=='at':
                physical=load(base/inside/'observations/physical-at-observations.json');key=physical[0]['id'];name='observations/'+key+'.undo.json';raw=(base/inside/name).read_bytes()+b' '
                yield 'changed-original-undo-'+label,{inside+name:raw,label+'/'+name:raw}
            elif case['branch_type']=='tcc':
                path=fact(label+'-fence-final');fields=(base/path).read_text(encoding='utf-8').strip().split('\t');fields[2]='1';yield 'nonterminal-fence-'+label,{path:('\t'.join(fields)+'\n').encode()}
            else:
                path=fact(label+'-dml');raw=(base/path).read_bytes();old=b'Query\tXA '+(b'COMMIT ' if case['direction']=='commit' else b'ROLLBACK ');new=b'Query\tXA '+(b'ROLLBACK ' if case['direction']=='commit' else b'COMMIT ');need(old in raw,'GNU XA end control target absent');yield 'wrong-native-end-'+label,{path:raw.replace(old,new)}


def run(base,work,recheck=False):
    base=Path(base).resolve();work=Path(work).resolve();need(work==Path('D:/codex-builds').resolve()/('tc250-gnu-controls-'+base.name),'Recovery counterexample work escaped owner')
    positive=verify(base);source_names=['verify_tc250_gnu_matrix.py','verify_tc250_matrix.py','tc250_gnu_artifact.py','tc250_gnu_controls.py','tc250_gnu_bundle.py','tc250_gnu_remainder.py'];binding=dict(base=str(base),catalog_sha256=sha(base/'catalog.json'),positive=positive,sources={name:sha(Path(__file__).with_name(name)) for name in source_names})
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
            # 双运行包有独立目录摘要；还原文件时也必须还原两份内层摘要。
            for role in ['primary','remainder']:shutil.copyfile(base/'runs'/role/'catalog.json',target/'runs'/role/'catalog.json')
            shutil.copyfile(base/'catalog.json',target/'catalog.json')
        results.append(dict(name=definition['name'],rejected=True,catalog_recomputed=True,reason=reason,delta_sha256=sha(work/'deltas'/(definition['name']+'.json'))))
    need(verify(target,base)==positive and verify(base)==positive,'Recovery original evidence changed during controls')
    result=dict(status='TC250_GNU_RECATALOGED_COUNTEREXAMPLES_REJECTED',base=binding,rejected=len(results),controls=results,full_counterexamples_instantiated=True,whole_plan_complete=False)
    if recheck:need(result==prior,'Recovery counterexample recheck differs')
    else:save(work/'result.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('work',type=Path);parser.add_argument('--recheck',action='store_true');args=parser.parse_args();result=run(args.packet,args.work,args.recheck);print(json.dumps(dict(status=result['status'],rejected=result['rejected'])))
