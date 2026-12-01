"""Materialize complete recataloged counterexamples and retain lossless byte deltas."""
import argparse
import json
from pathlib import Path
import shutil
import struct
import zlib
from verify_tc250_matrix import verify,load,sha,need
from tcc_load_controls import delta


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def catalog(folder):save(folder/'catalog.json',[dict(path=p.relative_to(folder).as_posix(),sha256=sha(p)) for p in sorted(folder.rglob('*')) if p.is_file() and p.name!='catalog.json'])


def mutations(base):
    def obj(path,change):
        value=load(base/path);change(value);return {path:(json.dumps(value,indent=2)+'\n').encode()}
    yield 'promoted-whole-plan',obj('result.json',lambda r:r.update(whole_plan_complete=True))
    yield 'missing-case',obj('cases.json',lambda r:r.pop())
    yield 'wrong-launcher',obj('tc-started.json',lambda r:r['Args'].__setitem__(r['Args'].index('org.springframework.boot.loader.PropertiesLauncher'),'org.springframework.boot.loader.launch.PropertiesLauncher'))
    yield 'writable-original-library',obj('tc-started.json',lambda r:next(m for m in r['Mounts'] if m['Destination']=='/original-server').update(RW=True))
    yield 'wrong-image',obj('tc-started.json',lambda r:r.update(Image='sha256:'+'0'*64))
    yield 'wrong-owner',obj('tc-started.json',lambda r:r['Config']['Labels'].update({'seata.tc250.owner':'foreign'}))
    yield 'public-database-port',obj('mysql-started.json',lambda r:r['HostConfig']['PortBindings']['3306/tcp'][0].update(HostIp='0.0.0.0'))
    yield 'wrong-compiler-features',obj('artifacts.json',lambda r:next(iter(r.values()))['compiler_artifact'].update(features=[]))
    yield 'omitted-source-input',obj('source-inputs.json',lambda r:r.pop(0))
    def frame(path,code,change):
        def alter(rows):
            row=next(row for row in rows if row.get('event')=='wire' and row['payload_type']==code)
            raw=bytearray.fromhex(row['frame_hex']);change(raw);import hashlib
            row.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())
        return obj(path,alter)
    yield 'newer-server-on-real-wire',frame('1.99-at-commit/proxy-events.json',102,lambda raw:raw.__setitem__(slice(-5,None),b'2.8.0'))
    yield 'finished-instead-of-explicit-end',frame('1.99-tcc-commit/proxy-events.json',8,lambda raw:raw.__setitem__(-1,15))
    undo='1.99-at-rollback/observations/entity_insert.undo.json'
    raw=(base/undo).read_bytes();need(b'"value":25' in raw,'TC250 Undo control target missing');yield 'changed-actual-undo',{undo:raw.replace(b'"value":25',b'"value":26',1)}
    commands=load(base/'commands.json')
    def sql_name(prefix):return next(r['label']+'.stdout' for r in commands if r['label'].startswith(prefix+'-'))
    witness=sql_name('1.85-at-rollback-entity_insert-phase-undo');fields=(base/witness).read_bytes().split(b'\t');fields[1]=b'0'*64
    yield 'changed-persisted-undo-sha',{witness:b'\t'.join(fields)}
    fence=sql_name('1.99-tcc-commit-fence-final');fields=(base/fence).read_bytes().split(b'\t');fields[2]=b'1'
    yield 'pending-physical-fence',{fence:b'\t'.join(fields)}
    xa=sql_name('1.85-xa-rollback-xa-final');fields=(base/xa).read_bytes().split(b'\t');fields[3]=b'0'
    yield 'pending-physical-xa',{xa:b'\t'.join(fields)}
    commands_xa=sql_name('1.99-xa-commit-dml');raw=(base/commands_xa).read_bytes();need(b'XA PREPARE ' in raw,'TC250 native control target missing')
    yield 'missing-native-xa-prepare',{commands_xa:raw.replace(b'XA PREPARE ',b'XA START ',1)}
    ledger='1.99-tcc-rollback/observations/java-journal/branches.log';raw=bytearray((base/ledger).read_bytes());at=8
    while at<len(raw):
        length=struct.unpack('>I',raw[at:at+4])[0];start=at+4
        if start+length==len(raw):raw[start+8]=1;raw[start+length-4:start+length]=struct.pack('>I',zlib.crc32(raw[start:start+length-4]))
        at=start+length
    yield 'pending-journal-with-valid-crc',{ledger:bytes(raw)}
    for case in load(base/'cases.json'):
        # 正常成功响应的原分支号改写后仍是合法帧，必须由身份核验拒绝。
        def branch(raw):
            at=int.from_bytes(raw[7:9],'big')+4;at+=2+int.from_bytes(raw[at:at+2],'big');raw[at+7]^=1
        yield 'changed-callback-identity-'+case['folder'],frame(case['folder']+'/proxy-events.json',4 if case['direction']=='commit' else 6,branch)


def run(base,work,recheck=False):
    base=Path(base).resolve();work=Path(work).resolve();need(work==Path('D:/codex-builds').resolve()/('tc250-normal-controls-'+base.name),'TC250 control work escaped owner')
    positive=verify(base);binding=dict(base=str(base),catalog_sha256=sha(base/'catalog.json'),positive=positive,verifier_sha256=sha(Path(__file__).with_name('verify_tc250_matrix.py')),control_source_sha256=sha(Path(__file__)))
    if not recheck:
        work.mkdir();save(work/'owner.json',binding);shutil.copytree(base,work/'scratch');(work/'deltas').mkdir();definitions=[]
        for name,changes in mutations(base):
            record=dict(name=name,changes={path:delta((base/path).read_bytes(),value) for path,value in changes.items()});save(work/'deltas'/(name+'.json'),record);definitions.append(record)
    else:
        need(load(work/'owner.json')==binding,'TC250 counterexample source or base changed');prior=load(work/'result.json');definitions=[load(work/'deltas'/(r['name']+'.json')) for r in prior['controls']]
    target=work/'scratch';need(verify(target,base)==positive,'TC250 intact counterexample clone did not pass');results=[]
    for definition in definitions:
        modified=[]
        for relative,patch in definition['changes'].items():
            path=(target/relative).resolve();need(path.is_relative_to(target),'TC250 delta escaped scratch');original=(base/relative).read_bytes();need(sha(base/relative)==patch['original_sha256'],'TC250 delta base differs')
            at=patch['offset'];length=patch['remove_bytes'];need(0<=at<=at+length<=len(original),'TC250 delta range invalid')
            path.write_bytes(original[:at]+bytes.fromhex(patch['insert_hex'])+original[at+length:]);need(sha(path)==patch['modified_sha256'],'TC250 altered bytes differ');modified.append(relative)
        catalog(target)
        try:verify(target,base)
        except (ValueError,AssertionError,KeyError) as error:reason=str(error)
        else:raise ValueError('TC250 counterexample accepted: '+definition['name'])
        finally:
            for relative in modified:shutil.copyfile(base/relative,target/relative)
            shutil.copyfile(base/'catalog.json',target/'catalog.json')
        results.append(dict(name=definition['name'],rejected=True,catalog_recomputed=True,reason=reason,delta_sha256=sha(work/'deltas'/(definition['name']+'.json'))))
    need(verify(target,base)==positive and verify(base)==positive,'TC250 baseline changed during controls')
    result=dict(status='TC250_RECATALOGED_COUNTEREXAMPLES_REJECTED',base=binding,rejected=len(results),controls=results,full_counterexamples_instantiated=True,whole_plan_complete=False)
    if recheck:need(result==prior,'TC250 counterexample recheck differs')
    else:save(work/'result.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('work',type=Path);parser.add_argument('--recheck',action='store_true');args=parser.parse_args();result=run(args.packet,args.work,args.recheck);print(json.dumps(dict(status=result['status'],rejected=result['rejected'])))
