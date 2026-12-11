"""Mutate copied COMMIT-loss evidence; these controls never alter a live SDK or database."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import uuid
from go_at_commit_ack_timeout_verify import verify
from java250_rm_wire_verify import frame


def main():
    original = Path(sys.argv[1]).resolve(); work = Path('D:/codex-builds') / ('go-commit-timeout-checker-' + uuid.uuid4().hex[:12]); work.mkdir()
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
    for stage in ['commit-ack-held','local-error','sdk-lost','new-rm-registered']+([] if candidate else ['timeout-recovered','final']):
        changes.update(group_change(stage,'business',lambda r:r[:3]+[blob]+r[4:] if len(r)==5 else r))
    rejected('coherent_undo_before_image',changes)
    rejected('database_not_committed_at_hold',group_change('commit-ack-held','business',lambda r:[b'2',b'200'] if len(r)==2 and r[0]==b'2' else r))
    derived=work/'final-globals.stdout';raw=derived.read_bytes();rejected('snapshot_derived_mismatch',{derived:raw.replace(b'\t13\t',b'\t9\t',1)})
    returned=work/'actor/prepare/commit-returned.json';value=json.loads(returned.read_bytes());value['error_type']='RustUnknownOutcome'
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
    path=work/'clock-after-timeout.stdout';r=path.read_bytes().splitlines();r[0]=str(proof['begin_time']+proof['timeout_ms']-1).encode()
    rejected('timeout_before_deadline',{path:b'\n'.join(r)+b'\n'})
    path=work/'timeout-schedule.stdout';r=path.read_bytes().split(b'\t');r[2]=b'0'
    rejected('timeout_task_not_closed',{path:b'\t'.join(r)})
    path=work/'sdk-crash.json';value=json.loads(path.read_bytes());value['tc_after']['State']['StartedAt']='different-start'
    rejected('tc_restarted',{path:json.dumps(value).encode()})
    path=work/'actor/recover/finished.json';value=json.loads(path.read_bytes());value['pid']=json.loads((work/'actor/prepare/process.json').read_bytes())['pid']
    rejected('same_old_new_pid',{path:json.dumps(value).encode()})
    request=next(p for p in (work/'bridge/wire').glob('*-client-*.bin') if frame(p).get('kind')==15)
    old=frame(request);reply=next(p for p in (work/'bridge/wire').glob('*-server-*.bin') if frame(p).get('kind')==16 and frame(p)['id']==old['id'] and p.name.split('-')[0]==request.name.split('-')[0])
    changes={}
    for path,kind in [(request,9),(reply,10)]:
        raw=path.read_bytes();at=int.from_bytes(raw[7:9],'big');changed=raw[:at]+kind.to_bytes(2,'big')+raw[at+2:]
        changes[path]=changed;changes[path.parent/'delivered'/path.name]=changed
    rejected('tm_rollback_instead_of_timeout',changes)
    changes={}
    for kind in [102,104]:
        old=work/('go-prepare-'+str(kind)+'.json');new=work/('go-recover-'+str(kind)+'.json')
        a=json.loads(old.read_bytes());b=json.loads(new.read_bytes());a['response_files'],b['response_files']=b['response_files'],a['response_files']
        changes[old]=json.dumps(a).encode();changes[new]=json.dumps(b).encode()
    rejected('swapped_process_connections',changes)
    path=work/'go-recover-104.json';value=json.loads(path.read_bytes());value['response_files']=json.loads((work/'go-prepare-104.json').read_bytes())['response_files']
    rejected('reused_old_registration_channel',{path:json.dumps(value).encode()})
    path=work/'go-prepare-102.json';value=json.loads(path.read_bytes());value['sdk_pid']+=1
    rejected('wrong_registration_pid',{path:json.dumps(value).encode()})
    verify(work);assert len(controls)==(22 if candidate else 19)
    (original/'verifier-negative-controls.json').write_bytes((json.dumps(dict(kind='offline copied evidence only',candidate=candidate,all_rejected=True,controls=controls,
        tool_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()),indent=2)+'\n').encode())
    print('GO_COMMIT_TIMEOUT_CONTROLS_PASS',candidate,controls)


if __name__=='__main__': main()
