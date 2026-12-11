"""Reject corrupted copies of TCC evidence without touching a live SDK or database."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import uuid
from java250_tcc_tc_crash_verify import verify
from java250_rm_wire_verify import frame


def main():
    original=Path(sys.argv[1]).resolve();work=Path('D:/codex-builds')/('java-tcc-crash-checker-'+uuid.uuid4().hex[:12]);work.mkdir()
    shutil.copytree(original/'actor',work/'actor')
    for pattern in ['*.json','*.stdout']:
        for path in original.glob(pattern):shutil.copyfile(path,work/path.name)
    verify(work);controls=[]

    def rejected(name,changes):
        changes=dict(changes)
        for path,raw in list(changes.items()):
            delivered=path.parent/'delivered'/path.name
            if path.parent==work/'actor/wire' and delivered.exists():changes[delivered]=raw
        before={p:p.read_bytes() for p in changes}
        try:
            for p,raw in changes.items():p.write_bytes(raw)
            try:verify(work)
            except (AssertionError,KeyError,ValueError):controls.append(name)
            else:raise AssertionError('accepted corrupt TCC evidence: '+name)
        finally:
            for p,raw in before.items():p.write_bytes(raw)

    def group_change(label,group,transform):
        path=work/(label+'-'+group+'.stdout');changed=[b'\t'.join(transform(r.split(b'\t'))) for r in path.read_bytes().splitlines()]
        snapshot=work/(label+'-snapshot.stdout');iterator=iter(changed);raw=[]
        for line in snapshot.read_bytes().splitlines():
            key,value=line.split(b'\t',1);raw.append(key+b'\t'+(next(iterator) if key.decode()==group else value))
        return {path:b''.join(r+b'\n' for r in changed),snapshot:b''.join(r+b'\n' for r in raw)}

    def branch_change(field,value):
        def transform(r):
            body=json.loads(bytes.fromhex(r[2].decode()));body[field]=value;raw=json.dumps(body,separators=(',',':')).encode()
            return r[:2]+[raw.hex().upper().encode(),hashlib.sha256(raw).hexdigest().upper().encode()]
        return group_change('commit-prepared','branches',transform)
    rejected('tcc_branch_changed_to_at',branch_change('branch_type',0))
    rejected('wrong_branch_owner',branch_change('client_id','other-owner'))
    rejected('resource_replaced_with_dsn',branch_change('resource_id','mysql-dsn'))
    phase=json.loads((work/'actor/commit-phase-one.json').read_bytes());body=dict(actionContext={k:v for k,v in phase['action_context'].items() if k!='receipt'})
    old=json.dumps(body,separators=(',',':'),ensure_ascii=False)
    rejected('persisted_receipt_lost',branch_change('application_data',old))
    callback=next(p for p in (work/'actor/wire').glob('[0-9]*-server-*.bin') if frame(p).get('kind')==3)
    value=frame(callback);raw=callback.read_bytes();blob=value['application_data'].encode();at=raw.index(blob);assert at+len(blob)==len(raw) and int.from_bytes(raw[at-4:at],'big')==len(blob)
    replacement=old.encode();changed=raw[:at-4]+len(replacement).to_bytes(4,'big')+replacement;changed=changed[:3]+len(changed).to_bytes(4,'big')+changed[7:]
    rejected('callback_uses_registration_context',{callback:changed})
    at=28+len(value['xid'].encode());assert raw[at]==1;changed=raw[:at]+b'\x00'+raw[at+1:]
    rejected('callback_changed_to_at',{callback:changed})
    response=next(p for p in (work/'actor/wire').glob('[0-9]*-client-*.bin') if frame(p).get('kind')==6)
    value=frame(response);raw=response.read_bytes();at=22+len(value['xid'].encode());changed=raw[:at]+(value['branch_id']+1).to_bytes(8,'big')+raw[at+8:]
    rejected('wrong_callback_branch',{response:changed})
    path=work/'commit-final-globals.stdout';rejected('derived_snapshot_mismatch',{path:path.read_bytes().replace(b'\t9\t',b'\t11\t',1)})
    rejected('fence_committed_before_decision',group_change('commit-prepared','business',lambda r:r[:-1]+[b'2'] if r[0]==b'fence' else r))
    rejected('wrong_cancel_fence_state',group_change('rollback-final','business',lambda r:r[:-1]+[b'2'] if r[0]==b'fence' and r[-1]==b'3' else r))
    rejected('missing_try_journal',group_change('commit-prepared','business',lambda r:r[:3]+[b'confirm']+r[4:] if r[0]==b'action' else r))
    rejected('wrong_journal_delta',group_change('commit-prepared','business',lambda r:r[:-1]+[b'0'] if r[0]==b'action' else r))
    rejected('cancel_business_left_debited',group_change('rollback-final','business',lambda r:[b'2',b'193'] if len(r)==2 and r[0]==b'2' else r))
    query=work/'mysql-query-audit.stdout';lines=query.read_bytes().splitlines();xid=phase['xid'].encode()
    def sql_change(predicate,transform):
        changed=[];count=0
        for line in lines:
            row=line.split(b'\t');statement=bytes.fromhex(row[2].decode())
            if count==0 and row[1]!=b'Prepare' and predicate(statement):row=transform(row,statement);count+=1
            changed.append(b'\t'.join(row))
        assert count==1
        return {query:b'\n'.join(changed)+b'\n'}
    is_fence=lambda s:s.lower().replace(b'  ',b' ').startswith(b'insert into tcc_fence_log ') and xid in s
    rejected('missing_original_fence_insert',sql_change(is_fence,lambda r,s:r[:2]+[b'SELECT 1'.hex().encode()]))
    rejected('fence_and_business_separate_transactions',sql_change(is_fence,lambda r,s:[b'999999']+r[1:]))
    rejected('missing_locked_fence_read',sql_change(lambda s:s.lower().startswith(b'select xid, branch_id, status') and xid in s,lambda r,s:r[:2]+[b'SELECT 1'.hex().encode()]))
    update=next(line for line in lines if bytes.fromhex(line.split(b'\t')[2].decode())==b'UPDATE orders SET amount=amount+-7 WHERE id=1')
    rejected('business_update_replayed',{query:query.read_bytes()+update+b'\n'})
    rejected('missing_cancel_update',sql_change(lambda s:s==b'UPDATE orders SET amount=amount+7 WHERE id=2',lambda r,s:r[:2]+[b'SELECT 1'.hex().encode()]))
    path=work/'actor/commit-finished.json';value=json.loads(path.read_bytes());value['global_status']='Rollbacked'
    rejected('wrong_terminal_status',{path:json.dumps(value).encode()})
    for request in (work/'actor/wire').glob('[0-9]*-client-*.bin'):
        parsed=frame(request)
        if parsed.get('kind')==59 and len(parsed['children'])==1 and parsed['children'][0]['kind']==13:
            raw=request.read_bytes();assert raw[-5]==0
            rejected('default_at_report_rewritten_to_tcc',{request:raw[:-5]+b'\x01'+raw[-4:]});break
    else:raise AssertionError('original default AT report absent')
    changes={}
    for request in (work/'actor/wire').glob('[0-9]*-client-*.bin'):
        parsed=frame(request)
        if parsed.get('kind')!=59 or len(parsed['children'])!=1 or parsed['children'][0]['kind'] not in [7,9]:continue
        old=parsed['children'][0]['kind'];raw=request.read_bytes();assert int.from_bytes(raw[24:26],'big')==old
        changes[request]=raw[:24]+(9 if old==7 else 7).to_bytes(2,'big')+raw[26:]
    assert len(changes)==2
    rejected('swapped_tm_decisions_between_xids',changes)
    drop=work/'actor/wire/dropped-4.bin';raw=drop.read_bytes();parsed=frame(drop)
    original_name=next(p.name for p in (work/'actor/wire').glob('[0-9]*-client-*.bin') if p.read_bytes()==raw)
    # 首次丢弃帧的已转发副本本不存在；以改写交付清单声明另一帧为丢包，必须拒绝。
    delivered=work/'actor/wire/delivered'
    delivered_path=delivered/original_name
    delivered_path.write_bytes(raw)
    try:
        try:verify(work)
        except (AssertionError,KeyError,ValueError):controls.append('dropped_response_was_actually_delivered')
        else:raise AssertionError('accepted fake loss')
    finally:delivered_path.unlink()
    rejected('drop_record_replaced',{drop:raw[:-1]+bytes([raw[-1]^1])})
    def retry_task_change(r):
        return r[:3]+[b'0']+r[4:] if bytes.fromhex(r[0].decode()).decode()==phase['xid'] else r
    rejected('pending_retry_attempt_erased',group_change('commit-retry-pending','schedule',retry_task_change))
    rejected('early_terminal_retry_task',group_change('commit-response-lost','schedule',lambda r:r[:2]+[b'2']+r[3:]))
    def premature(r):
        body=json.loads(bytes.fromhex(r[4].decode()));body['status']=9;blob=json.dumps(body,separators=(',',':')).encode()
        return r[:1]+[b'9']+r[2:4]+[blob.hex().upper().encode(),hashlib.sha256(blob).hexdigest().upper().encode()]
    rejected('global_terminal_before_retry_reply',group_change('commit-retry-pending','globals',premature))
    requests=sorted([p for p in (work/'actor/wire').glob('[0-9]*-server-*.bin') if frame(p).get('kind')==3],key=lambda p:int(p.stem.split('-')[2]));assert len(requests)==2
    first,second=requests;old=second.read_bytes();v=frame(second);at=20+len(v['xid'].encode());changed=old[:at]+(v['branch_id']+1).to_bytes(8,'big')+old[at+8:]
    rejected('retry_uses_other_branch',{second:changed})
    query=work/'mysql-query-audit.stdout';lines=query.read_bytes().splitlines()
    duplicate_reads=[(i,l) for i,l in enumerate(lines) if bytes.fromhex(l.split(b'\t')[2].decode()).lower().startswith(b'select xid, branch_id, status') and phase['xid'].encode() in bytes.fromhex(l.split(b'\t')[2].decode())]
    assert len(duplicate_reads)==2
    index,line=duplicate_reads[1];fields=line.split(b'\t');fields[2]=b'SELECT 1'.hex().encode();changed=list(lines);changed[index]=b'\t'.join(fields)
    rejected('missing_duplicate_fence_read',{query:b'\n'.join(changed)+b'\n'})
    path=work/'actor/commit-decision-returned.json';value=json.loads(path.read_bytes());value['unknown_outcome']=False
    rejected('unknown_tm_outcome_claimed_acknowledged',{path:json.dumps(value).encode()})
    record=work/'commit-tc-crash.json';value=json.loads(record.read_bytes());value['signal']='TERM'
    commands=work/'commands.json';cmds=json.loads(commands.read_bytes())
    for r in cmds:
        if r['label']=='commit-tc-sigkill':r['argv'][3]='TERM'
    rejected('graceful_signal_claimed_sigkill',{record:json.dumps(value).encode(),commands:json.dumps(cmds).encode()})
    value=json.loads(record.read_bytes());value['stopped']['State']['ExitCode']=0;value['exit_code']=0
    inspected=work/'commit-tc-killed-state.stdout';inspect=json.loads(inspected.read_bytes());inspect[0]['State']['ExitCode']=0
    wait=work/'commit-tc-kill-wait.stdout'
    rejected('normal_exit_claimed_sigkill',{record:json.dumps(value).encode(),inspected:json.dumps(inspect).encode(),wait:b'0\n'})
    value=json.loads(record.read_bytes());value['after']['State']['Pid']=value['before']['State']['Pid']
    inspected=work/'commit-post-restart-state.stdout';inspect=json.loads(inspected.read_bytes());inspect[0]['State']['Pid']=value['before']['State']['Pid']
    generation=work/'tc-generation-1.json';gen=json.loads(generation.read_bytes());gen['container']['State']['Pid']=value['before']['State']['Pid']
    rejected('restart_keeps_old_kernel_pid',{record:json.dumps(value).encode(),inspected:json.dumps(inspect).encode(),generation:json.dumps(gen).encode()})
    cmds=json.loads(commands.read_bytes());a=next(i for i,r in enumerate(cmds) if r['label']=='commit-tc-stopped-snapshot');b=next(i for i,r in enumerate(cmds) if r['label']=='tc-start-1');cmds[a],cmds[b]=cmds[b],cmds[a]
    rejected('offline_snapshot_after_restart',{commands:json.dumps(cmds).encode()})
    def changed_offline(r):
        body=json.loads(bytes.fromhex(r[2].decode()));body['application_data']='{}';raw=json.dumps(body,separators=(',',':')).encode()
        return r[:2]+[raw.hex().upper().encode(),hashlib.sha256(raw).hexdigest().upper().encode()]
    rejected('offline_persisted_context_rewritten',group_change('commit-tc-stopped','branches',changed_offline))
    verify(work);assert len(controls)==34
    report=dict(kind='offline copied evidence only',all_rejected=True,controls=controls,tool_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (original/'verifier-negative-controls.json').write_bytes((json.dumps(report,indent=2)+'\n').encode());print(json.dumps(report))


if __name__=='__main__':main()
