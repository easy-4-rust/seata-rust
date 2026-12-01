"""Retain byte deltas; instantiate, recatalog and reject each complete counterexample."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from verify_tcc_load import verify, load, sha


def save(path,value):
    path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def catalog(folder):
    save(folder/'catalog.json',[dict(path=p.relative_to(folder).as_posix(),sha256=sha(p)) for p in sorted(folder.rglob('*')) if p.is_file() and p.name!='catalog.json'])


def mutations(base):
    def obj(path,change):
        value=load(base/path);change(value);return {path:(json.dumps(value,indent=2)+'\n').encode()}
    def jsonl(path,change):
        raw=(base/path).read_bytes().splitlines(keepends=True);rows=[json.loads(line) for line in raw]
        fingerprints=[hashlib.sha256(json.dumps(row).encode()).digest() for row in rows];change(rows)
        result=[]
        for index,row in enumerate(rows):
            encoded=json.dumps(row).encode()
            result.append(raw[index] if index<len(raw) and hashlib.sha256(encoded).digest()==fingerprints[index] else encoded+b'\n')
        return {path:b''.join(result)}
    def alter_first_line(path,column,value):
        rows=(base/path).read_text().splitlines();fields=rows[0].split('\t');fields[column]=value;rows[0]='\t'.join(fields);return {path:('\n'.join(rows)+'\n').encode()}
    yield 'short-native-duration',obj('result.json',lambda r:r['completed'].update(duration_ms=1))
    yield 'invalid-requested-duration',obj('result.json',lambda r:r.update(requested_seconds=0))
    yield 'overstated-whole-plan',obj('result.json',lambda r:r.update(whole_plan_complete=True))
    ledger='case/producer/transactions.jsonl'
    yield 'missing-global',jsonl(ledger,lambda rows:rows.pop())
    yield 'duplicate-global',jsonl(ledger,lambda rows:rows[0].update(xid=rows[1]['xid']))
    yield 'wrong-worker-policy',jsonl(ledger,lambda rows:rows[0].update(immediate=not rows[0]['immediate']))
    yield 'producer-retained-callback-owner',jsonl(ledger,lambda rows:rows[0].update(producer_rm_closed=False))
    yield 'wrong-business-terminal',alter_first_line('final-business.stdout',1,'999')
    yield 'pending-fence',alter_first_line('final-fence.stdout',3,'1')
    yield 'changed-fence-original',alter_first_line('final-fence.stdout',4,b'{}'.hex())
    yield 'changed-context-checksum',alter_first_line('final-context.stdout',6,'00'*32)
    yield 'wrong-context-revision',alter_first_line('final-context.stdout',2,'9')
    yield 'pending-original-tc',{'final-tc.stdout':b'1\t0\t0\n'}
    yield 'missing-reopened-journal',obj('case/host/host-stopped.json',lambda r:r.update(replayed_completed_branches=0))
    yield 'forged-concurrent-witness',jsonl('case/rounds.jsonl',lambda rows:rows[0]['request']['globals'].pop())
    yield 'missing-source-inventory',obj('source-inputs.json',lambda rows:rows.pop(0))
    yield 'weakened-tc-tls',obj('case/tc-tls-ready.json',lambda r:r.update(client_auth_required=False))
    yield 'weakened-db-tls',obj('case/host.json',lambda r:r['database']['tls'].update(mode='disabled'))
    yield 'weakened-host-sandbox',obj('case/host-started.json',lambda r:r['HostConfig'].update(ReadonlyRootfs=False))
    yield 'wrong-container-owner',obj('case/host-started.json',lambda r:r['Config']['Labels'].update({'seata.tcc.load.owner':'not-the-owner'}))
    yield 'injected-writer-credential',obj('case/host-started.json',lambda r:r['Config']['Env'].append('SEATA_TCC_WRITER_PASSWORD=forbidden'))
    yield 'forged-probe-status',jsonl('case/samples.jsonl',lambda rows:rows[0]['probes']['readyz'].update(status=503))
    yield 'forged-cpu-observation',jsonl('case/samples.jsonl',lambda rows:rows[0]['stats'][0].update(CPUPerc='99.99%'))
    yield 'missing-table-growth',jsonl('case/samples.jsonl',lambda rows:rows[0]['database_growth'].update(sha256='00'*32))
    def corrupt_wire(rows):
        event=next(r for r in rows if r['event']=='wire' and r['payload_type']==13)
        raw=bytes.fromhex(event['frame_hex']);before=b'1.23000000000000000000000000001';after=b'1.23000000000000000000000000002'
        assert before in raw;raw=raw.replace(before,after);event.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())
    yield 'changed-real-report-rehashed',jsonl('case/native-events.jsonl',corrupt_wire)
    def corrupt_peer(rows):next(r for r in rows if r['event']=='connected').update(peer_sha256='00'*32)
    yield 'unapproved-tc-peer',jsonl('case/native-events.jsonl',corrupt_peer)
    def corrupt_bytes(rows):
        event=next(r for r in rows if r['event']=='closed');event['upstream_bytes']+=1
    yield 'wrong-native-byte-accounting',jsonl('case/native-events.jsonl',corrupt_bytes)
    yield 'missing-container-cleanup',obj('cleanup.json',lambda rows:rows.pop())
    if json.loads((base/'result.json').read_bytes())['requested_seconds']>=3600:
        def maintenance_sync(rows):
            event=next(r for r in rows if r['event']=='wire' and r['payload_type']==111);raw=bytearray.fromhex(event['frame_hex']);raw[9]=0
            event.update(kind=0,frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())
        yield 'maintenance-rewritten-as-sync',jsonl('case/native-events.jsonl',maintenance_sync)
        def maintenance_tcc(rows):
            event=next(r for r in rows if r['event']=='wire' and r['payload_type']==111);raw=bytearray.fromhex(event['frame_hex']);raw[int.from_bytes(raw[7:9],'big')+2]=1
            event.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())
        yield 'maintenance-pretended-tcc',jsonl('case/native-events.jsonl',maintenance_tcc)


def delta(original,changed):
    prefix=0;chunk=1048576;minimum=min(len(original),len(changed))
    while prefix+chunk<=minimum and original[prefix:prefix+chunk]==changed[prefix:prefix+chunk]:prefix+=chunk
    while prefix<min(len(original),len(changed)) and original[prefix]==changed[prefix]:prefix+=1
    suffix=0
    while suffix+chunk<=minimum-prefix and original[len(original)-suffix-chunk:len(original)-suffix]==changed[len(changed)-suffix-chunk:len(changed)-suffix]:suffix+=chunk
    while suffix<min(len(original),len(changed))-prefix and original[-suffix-1]==changed[-suffix-1]:suffix+=1
    return dict(original_sha256=hashlib.sha256(original).hexdigest(),offset=prefix,remove_bytes=len(original)-prefix-suffix,insert_hex=changed[prefix:len(changed)-suffix if suffix else None].hex(),modified_sha256=hashlib.sha256(changed).hexdigest())


def run(base,work,smoke=False,recheck=False):
    base=Path(base).resolve();work=Path(work).resolve()
    assert work.is_relative_to(Path('D:/codex-builds').resolve()) and work.name.startswith('tcc-load-controls-')
    baseline=verify(base,smoke);binding=dict(base=str(base),catalog_sha256=sha(base/'catalog.json'),baseline=baseline,smoke=smoke)
    if not recheck:
        work.mkdir();save(work/'owner.json',binding);shutil.copytree(base,work/'scratch');(work/'deltas').mkdir()
        definitions=[]
        for name,changes in mutations(base):
            record=dict(name=name,changes={path:delta((base/path).read_bytes(),value) for path,value in changes.items()})
            save(work/'deltas'/(name+'.json'),record);definitions.append(record)
    else:
        assert load(work/'owner.json')==binding
        prior=load(work/'result.json');definitions=[load(work/'deltas'/(row['name']+'.json')) for row in prior['controls']]
    target=work/'scratch';results=[]
    for definition in definitions:
        modified=[]
        for relative,patch in definition['changes'].items():
            path=(target/relative).resolve();assert path.is_relative_to(target.resolve())
            original=(base/relative).read_bytes();assert hashlib.sha256(original).hexdigest()==patch['original_sha256']
            at=patch['offset'];length=patch['remove_bytes'];assert 0<=at<=at+length<=len(original)
            raw=original[:at]+bytes.fromhex(patch['insert_hex'])+original[at+length:];assert hashlib.sha256(raw).hexdigest()==patch['modified_sha256'];path.write_bytes(raw);modified.append(relative)
        catalog(target)
        try:
            try:verify(target,smoke)
            except ValueError as error:reason=str(error)
            else:raise RuntimeError('Load counterexample accepted: '+definition['name'])
            if recheck:assert reason==next(row['reason'] for row in prior['controls'] if row['name']==definition['name'])
            results.append(dict(name=definition['name'],reason=reason,rejected=True,catalog_recomputed=True,delta_sha256=sha(work/'deltas'/(definition['name']+'.json'))))
        finally:
            for relative in modified:shutil.copyfile(base/relative,target/relative)
            shutil.copyfile(base/'catalog.json',target/'catalog.json')
    assert verify(target,smoke)==baseline and sha(base/'catalog.json')==binding['catalog_sha256']
    result=dict(base=binding,controls=results,rejected=len(results),retained_work=str(work),full_counterexamples_instantiated=True)
    if recheck:assert result==prior
    else:save(work/'result.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('evidence',type=Path);parser.add_argument('work',type=Path);parser.add_argument('--smoke',action='store_true');parser.add_argument('--recheck',action='store_true');args=parser.parse_args();result=run(args.evidence,args.work,args.smoke,args.recheck);print(json.dumps(dict(rejected=result['rejected'],retained_work=result['retained_work'],rechecked=args.recheck)))
