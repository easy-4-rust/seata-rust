"""Mutate copied COMMIT-loss evidence; these controls never alter a live SDK or database."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import uuid
from go_at_commit_ack_wire_verify import verify
from java250_rm_wire_verify import frame


def main():
    original = Path(sys.argv[1]).resolve(); work = Path('D:/codex-builds') / ('go-commit-ack-checker-' + uuid.uuid4().hex[:12]); work.mkdir()
    for name in ['actor','bridge']: shutil.copytree(original / name,work / name)
    for pattern in ['*.json','*.stdout']:
        for path in original.glob(pattern): shutil.copyfile(path,work / path.name)
    proof = verify(work); candidate = proof['candidate']; controls = []

    def rejected(name,changes):
        before = {p:p.read_bytes() for p in changes}
        try:
            for path,raw in changes.items(): path.write_bytes(raw)
            try: verify(work)
            except (AssertionError,KeyError,ValueError): controls.append(name)
            else: raise AssertionError('checker accepted corruption: ' + name)
        finally:
            for path,raw in before.items(): path.write_bytes(raw)

    def mysql_change(transform):
        changed = {}
        for name in ['mysql-wire.json','mysql-wire-at-hold.json']:
            path = work / name; value = json.loads(path.read_bytes()); value['events'] = transform(value['events']); changed[path] = json.dumps(value).encode()
        return changed

    target = proof['mysql_target_connection']
    def forwarded(events):
        at = next(i for i,e in enumerate(events) if e['kind']=='commit_reply_dropped') + 1
        reply = next(e for e in events if e['kind']=='commit_reply' and e['connection']==target)
        return events[:at]+[dict(connection=target,kind='commit_reply_forwarded',wire_hex=reply['wire_hex'],qpc_ns=reply['qpc_ns']+1)]+events[at:]
    rejected('dropped_ok_falsely_forwarded',mysql_change(forwarded))
    def wrong_ok(events):
        for e in events:
            if e['kind']=='commit_reply' and e['connection']==target:
                raw=bytes.fromhex(e['wire_hex']);raw=raw[:4]+b'\xff'+raw[5:];e.update(wire_hex=raw.hex(),payload_hex=raw[4:].hex(),sha256=hashlib.sha256(raw[4:]).hexdigest(),ok=False)
        return events
    rejected('not_original_success_ok',mysql_change(wrong_ok))
    rejected('commit_not_forwarded',mysql_change(lambda es:[e for e in es if not (e['kind']=='commit_forwarded' and e['connection']==target)]))
    def wrong_physical(events):
        for e in events:
            if e['kind']=='greeting' and e['connection']==target: e['mysql_connection_id']+=1
        return events
    rejected('wrong_physical_connection',mysql_change(wrong_physical))
    def wrong_statement(events):
        for e in events:
            if e['kind']=='execute' and e['connection']==target and e.get('sql','').startswith('INSERT INTO undo_log('):
                e['statement']+=1;raw=bytes.fromhex(e['wire_hex']);e['wire_hex']=(raw[:5]+e['statement'].to_bytes(4,'little')+raw[9:]).hex()
        return events
    rejected('wrong_prepared_undo_statement',mysql_change(wrong_statement))

    def group_change(label,group,transform):
        path=work/(label+'-'+group+'.stdout');changed=[b'\t'.join(transform(r.split(b'\t'))) for r in path.read_bytes().splitlines()]
        snapshot=work/(label+'-snapshot.stdout');iterator=iter(changed);raw=[]
        for line in snapshot.read_bytes().splitlines():
            key,value=line.split(b'\t',1);raw.append(key+b'\t'+(next(iterator) if key.decode()==group else value))
        return {path:b''.join(r+b'\n' for r in changed),snapshot:b''.join(r+b'\n' for r in raw)}

    rows=(work/'commit-ack-held-business.stdout').read_bytes().splitlines();record=next(r.split(b'\t') for r in rows if len(r.split(b'\t'))==5)
    undo=json.loads(bytes.fromhex(record[3].decode()));next(f for f in undo['sqlUndoLogs'][0]['beforeImage']['rows'][0]['fields'] if f['name']=='amount')['value']=201
    blob=json.dumps(undo,separators=(',',':')).encode().hex().upper().encode();changes={}
    for stage in ['commit-ack-held','local-error']+([] if candidate else ['global-returned','final']):
        changes.update(group_change(stage,'business',lambda r:r[:3]+[blob]+r[4:] if len(r)==5 else r))
    rejected('coherent_undo_before_image',changes)
    rejected('database_not_committed_at_hold',group_change('commit-ack-held','business',lambda r:[b'2',b'200'] if len(r)==2 and r[0]==b'2' else r))
    derived=work/'final-globals.stdout';raw=derived.read_bytes();rejected('snapshot_derived_mismatch',{derived:raw.replace(b'\t11\t',b'\t9\t',1)})
    returned=work/'actor/commit-returned.json';value=json.loads(returned.read_bytes());value['error_type']='RustUnknownOutcome'
    rejected('invented_public_error_type',{returned:json.dumps(value).encode()})
    query=work/'mysql-query-audit.stdout';lines=query.read_bytes().splitlines()
    forward=next(i for i,line in enumerate(lines) if line.split(b'\t')[1]!=b'Prepare' and bytes.fromhex(line.split(b'\t')[2].decode())==b'UPDATE orders SET amount=amount-7 WHERE id=2')
    rejected('business_update_replayed',{query:b'\n'.join(lines[:forward+1]+[lines[forward]]+lines[forward+1:])+b'\n'})
    if candidate:
        reverse=list(lines);split=list(lines);found=False;deleted=False
        for i,line in enumerate(lines):
            r=line.split(b'\t');statement=bytes.fromhex(r[2].decode())
            if r[1]!=b'Prepare' and statement.startswith(b'UPDATE `business`.`orders` SET amount = 200'):
                assert not found;row=list(r);row[2]=b'SELECT 1'.hex().encode();reverse[i]=b'\t'.join(row);found=True
            if r[1]!=b'Prepare' and statement.upper().startswith(b'DELETE FROM UNDO_LOG '):
                assert not deleted;row=list(r);row[0]=b'999998';split[i]=b'\t'.join(row);deleted=True
        assert found and deleted
        rejected('missing_compensation',{query:b'\n'.join(reverse)+b'\n'})
        rejected('undo_delete_separate_transaction',{query:b'\n'.join(split)+b'\n'})
        def failed_branch(r):
            value=json.loads(bytes.fromhex(r[2].decode()));value['status']=3;blob=json.dumps(value,separators=(',',':')).encode()
            return r[:2]+[blob.hex().upper().encode(),hashlib.sha256(blob).hexdigest().upper().encode()]
        rejected('unknown_reported_as_phase_one_failed',group_change('local-error','branches',failed_branch))
        callback=next(p for p in (work/'bridge/wire').glob('*-client-*.bin') if frame(p).get('kind')==6)
        value=frame(callback);raw=callback.read_bytes();at=22+len(value['xid'].encode());changed=raw[:at]+(value['branch_id']+1).to_bytes(8,'big')+raw[at+8:]
        rejected('wrong_callback_branch',{callback:changed,callback.parent/'delivered'/callback.name:changed})
    else:
        path=work/'profile.json';value=json.loads(path.read_bytes());value['commit_unknown_candidate']=True;value['baseline_only']=False
        rejected('unsafe_baseline_declared_candidate',{path:json.dumps(value).encode()})
    verify(work);assert len(controls)==(14 if candidate else 11)
    (original/'verifier-negative-controls.json').write_bytes((json.dumps(dict(kind='offline copied evidence only',candidate=candidate,all_rejected=True,controls=controls,
        tool_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()),indent=2)+'\n').encode())
    print('GO_COMMIT_ACK_CONTROLS_PASS',candidate,controls)


if __name__=='__main__': main()
