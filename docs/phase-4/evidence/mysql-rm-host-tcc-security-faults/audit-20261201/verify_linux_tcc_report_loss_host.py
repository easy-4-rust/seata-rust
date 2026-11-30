"""Original TC report success lost before Try commit, then normal-host empty rollback."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import verify_linux_tcc_host as shared
from verify_tcc_host import journal,wire

need=shared.need


def verify_case(out,version,direction,mode,context_report):
    need(direction=='rollback' and context_report in ['delayed','immediate'],'Unknown report-loss test scope')
    label='-'.join([version,direction,mode]);case=out/label
    load=lambda name:json.loads((case/name).read_bytes())
    tried,completed=load('tried.json'),load('completed.json')
    need(tried['pid']==completed['pid']==1 and tried['branches']==completed['branches'],'Original producer/receipt changed')
    result=json.loads((out/'result.json').read_bytes())
    cancelled=result.get('report_fault')=='report_cancel'
    rejected=result.get('report_fault')=='report_reject'
    need(tried['try_committed'] is False and tried['report_error_unknown'] is (not cancelled and not rejected) and tried.get('report_definitely_rejected',False) is rejected and tried.get('try_future_cancelled',False) is cancelled and tried['original_receipt_retained'] is True and tried['producer_rm_closed'] is True,'Unknown report result lost or Try committed')
    branches={int(b['branch_id']):b for b in tried['branches']}
    need(len(branches)==2 and {b['resource_id'] for b in branches.values()}=={'tcc-host-static','tcc-host-reporting'},'Two original actions missing')
    dynamic=next(b for b in branches.values() if b['resource_id']=='tcc-host-reporting')
    for index,b in enumerate(tried['branches']):
        need(b['xid']==tried['xid'] and json.loads(b['application_data'])==dict(actionContext=dict(useTCCFence=True,id=index+1,amount=7)),'Original registration data changed')
    versions=dynamic['reported_versions']
    need(len(versions)==2 and versions[0]==dynamic['application_data'] and versions[1]==dynamic['reported_application_data'],'Original/latest reporting versions differ')
    shared.reported_value(versions[1],False)
    need((out/(label+'-tc.stdout')).read_text().strip()=='0\t0\t0','Original global not terminal')
    need(not completed['business'] and not (out/(label+'-business.stdout')).read_text().strip(),'Unconfirmed Try or cancelled business survived')
    fence=[line.split('\t') for line in (out/(label+'-fence.stdout')).read_text().splitlines()]
    need(len(fence)==2,'Original Fence population differs')
    for xid,branch_id,resource,status in fence:
        b=branches[int(branch_id)]
        need(bytes.fromhex(xid).decode()==b['xid'] and bytes.fromhex(resource).decode()==b['resource_id'] and int(status)==(4 if b is dynamic else 3),'Same branch empty rollback/Fence differs')
    context=[line.split('\t') for line in (out/(label+'-context.stdout')).read_text().splitlines()]
    need(len(context)==2,'Reported context durability missing')
    for revision,row in enumerate(context):
        xid,branch_id,rev,resource,original,current,server_uuid,schema,checksum=row
        need(bytes.fromhex(xid).decode()==dynamic['xid'] and int(branch_id)==int(dynamic['branch_id']) and int(rev)==revision and schema=='1' and bytes.fromhex(resource).decode()==dynamic['resource_id'] and bytes.fromhex(original).decode()==versions[0] and bytes.fromhex(current).decode()==versions[revision],'Durable report identity/version changed')
        digest=hashlib.sha256(b'seata-rs-tcc-context-v1')
        for value in [xid,resource,original,current,server_uuid]:
            raw=bytes.fromhex(value);digest.update(len(raw).to_bytes(8,'big'));digest.update(raw)
        digest.update(int(branch_id).to_bytes(8,'big',signed=True));digest.update(revision.to_bytes(2,'big'))
        need(digest.hexdigest().upper()==checksum,'Reported context checksum differs')
    rows=load('proxy-events.json');frames=[dict(wire.decode(r),direction=r['direction'],sequence=r['sequence'],action=r.get('action'),delivery_count=r.get('delivery_count')) for r in rows if r['event']=='wire']
    outbound=[r for r in frames if r['direction']=='sdk-to-tc']
    need(sum(r['code']==1 for r in outbound)==1 and sum(r['code']==11 for r in outbound)==2 and sum(r['code'] in [7,9] for r in outbound)==1 and sum(r['code']==9 for r in outbound)==1,'Begin/register/End replayed')
    registered=[r for r in outbound if r['code']==11]
    need({r['resource'] for r in registered}=={b['resource_id'] for b in branches.values()} and all(r['xid']==tried['xid'] and r['branch_type']==1 and r['lock_key']=='' and r['application_data']==next(b['application_data'] for b in branches.values() if b['resource_id']==r['resource']) for r in registered),'Original registration identity/data changed')
    need({r['branch_id'] for r in frames if r['direction']=='tc-to-sdk' and r['code']==12}==set(branches),'Original successful receipt branch IDs changed')
    reports=[r for r in outbound if r['code']==13]
    need(len(reports)==1,'Report replayed or missing')
    report=reports[0]
    need(report['xid']==dynamic['xid'] and report['branch_id']==int(dynamic['branch_id']) and report['status']==1 and report['branch_type']==1 and report['application_data']==versions[1],'Original Registered report changed')
    acks=[r for r in frames if r['direction']=='tc-to-sdk' and r['code']==14]
    if rejected:
        need(len(acks)==1 and acks[0]['connection']==report['connection'] and acks[0]['id']==report['id'] and acks[0]['result']==0 and acks[0]['error']==18 and 'UPDATE command denied' in acks[0]['message'] and acks[0]['action']=='forward' and acks[0]['delivery_count']==1,'Original TC FailedStore response missing')
        proxy=load('proxy-result.json');observed=load('report-response-observed.json');held=load('report-request-held.json')
        need(proxy['errors']==[] and proxy['field_translation'] is False and proxy['fault_injection'] is False and proxy['synthetic_responses']==0 and proxy['request_gating'] is True and proxy['requests_gated']==1,'Transparent original rejection evidence differs')
        need(observed['connection']==report['connection'] and observed['request_id']==report['id'] and observed['result']==0 and observed['error']==18 and observed['frame_hex']==next(r['frame_hex'] for r in rows if r.get('payload_type')==14) and held['frame_hex']==next(r['frame_hex'] for r in rows if r.get('payload_type')==13),'Original request/response gate correlation differs')
        need(dynamic['tc_application_data']==versions[0],'Rejected report was promoted to TC current data')
        tc_rows=[line.split('\t') for line in (out/(label+'-tc-data-after-reject.stdout')).read_text().splitlines()]
        need(len(tc_rows)==2 and all(bytes.fromhex(x).decode()==tried['xid'] and int(bid) in branches and bt=='TCC' and status=='1' and bytes.fromhex(app).decode()==branches[int(bid)]['application_data'] for x,bid,bt,status,app in tc_rows),'Rejected report changed TC persisted data')
        commands=json.loads((out/'commands.json').read_bytes());by_name={r['label']:r for r in commands}
        need(by_name[label+'-tc-write-denied']['exit_code']!=0 and b'ERROR 1142' in (out/(label+'-tc-write-denied.stderr')).read_bytes() and by_name[label+'-tc-write-restored']['exit_code']==0,'Actual TC account revoke/restore boundary missing')
        revoked=(out/(label+'-tc-revoked-grants.stdout')).read_text().splitlines();restored=(out/(label+'-tc-restored-grants.stdout')).read_text().splitlines()
        before=[r for r in revoked if 'ON `admission`.`branch_table`' in r];after=[r for r in restored if 'ON `admission`.`branch_table`' in r]
        need(len(before)==len(after)==1 and 'UPDATE' not in before[0] and 'UPDATE' in after[0] and all('ON `admission`.*' not in r and 'ALL PRIVILEGES' not in r for r in revoked+restored),'TC table-only privilege fault differs')
        sessions=[line.split('\t') for line in (out/(label+'-tc-account-sessions.stdout')).read_text().splitlines()]
        need(sessions and all(int(identifier)>0 and user==('tcc_tc' if json.loads((out/'result.json').read_bytes()).get('database_security') else 'tc_report_writer') for identifier,user in sessions),'Physical original TC account not observed')
    else:
        need(len(acks)==1 and acks[0]['connection']==report['connection'] and acks[0]['id']==report['id'] and acks[0]['result']==1 and acks[0]['action']=='drop_and_close' and acks[0]['delivery_count']==0,'Actual successful report response was not lost once')
        proxy=load('proxy-result.json')
        need(proxy['fault']==('report_cancel' if cancelled else 'report_lost') and proxy['errors']==[] and proxy['fault_injection'] is True and proxy['field_translation'] is False and proxy['synthetic_responses']==0 and proxy['report_responses_dropped']==1 and proxy['old_connections_closed']==[report['connection']],'Fault correlation/closure evidence differs')
    callbacks=[r for r in frames if r['direction']=='tc-to-sdk' and r['code'] in [3,5]]
    need({r['branch_id'] for r in callbacks}==set(branches),'Original TC did not cancel both branches')
    for row in callbacks:
        b=branches[row['branch_id']]
        need(row['code']==5 and row['branch_type']==1 and row['xid']==b['xid'] and row['resource']==b['resource_id'] and row['application_data']==b.get('tc_application_data',b.get('reported_application_data',b['application_data'])) and row['action']=='forward' and row['delivery_count']==1,'Original Cancel identity/current context changed')
    replies=[r for r in outbound if r['code']==6 and r['status']==8]
    need({r['branch_id'] for r in replies}==set(branches),'Successful Cancel replies missing')
    records=journal((case/'host.log').read_bytes())
    need({r['branch_id'] for r in records}==set(branches),'Journal branches changed')
    for branch,b in branches.items():
        history=[r for r in records if r['branch_id']==branch]
        need([r['state'] for r in history]==[1,3] and all(r['kind']==5 and r['branch_type']==1 and r['xid']==b['xid'] and r['resource']==b['resource_id'] and r['data']==b['application_data'] for r in history),'Original journal identity/history changed')
    first=shared.process(load('host-container-started.json'),version)
    need(shared.process(load('producer-started.json'),version)!=first,'Producer and host process not isolated')
    for name in ['producer-stopped.json','host-container-stopped.json']:
        state=load(name)['State'];need(not state['Running'] and state['ExitCode']==0,'Normal actor did not complete')
    health=load('health.json')
    need(health['kernel_pid']==first and [r['observations'][-1]['status'] for r in health['checks']]==[200,503,200,503,200],'Host readiness did not recover')
    queries=[(int(t),k,bytes.fromhex(s)) for t,k,s in (line.split('\t') for line in (out/(label+'-queries.stdout')).read_text().splitlines())]
    dml=[(t,s) for t,k,s in queries if k=='Execute' and s.startswith((b'INSERT INTO tcc_managed',b'UPDATE tcc_managed',b'DELETE FROM tcc_managed'))]
    committed=[];uncommitted=[]
    for thread,sql in dml:
        session=[(k,s) for t,k,s in queries if t==thread]
        need(session.count(('Query',b'BEGIN'))==1,'Business transaction Begin differs')
        if ('Query',b'COMMIT') in session:
            need(session.count(('Query',b'COMMIT'))==1,'Business COMMIT replayed');committed.append(sql)
        else:uncommitted.append((thread,sql,session))
    need(collections.Counter(committed)==collections.Counter([b'INSERT INTO tcc_managed(id,v) VALUES(1,7)',b'DELETE FROM tcc_managed WHERE id=1']),'Unconfirmed Try committed or effect replayed')
    failed=[row for row in uncommitted if row[1]==b'INSERT INTO tcc_managed(id,v) VALUES(2,7)']
    need(len(failed)==1,'Original unconfirmed Try did not roll back')
    if cancelled:
        held=load('report-held.json');cancel=load('try-cancelled.json');retired=load('cancellation-retirement.json')
        need(held['frame_hex']==next(r['frame_hex'] for r in rows if r.get('payload_type')==14) and held['connection']==report['connection'] and held['request_id']==report['id'] and held['branch_id']==dynamic['branch_id'] and held['xid']==dynamic['xid'] and held['application_data']==versions[1] and held['request_frame_sha256']==next(r['sha256'] for r in rows if r.get('payload_type')==13),'Original successful response not held for cancellation')
        need(cancel['task_cancelled'] is True and cancel['branch_id']==dynamic['branch_id'] and cancel['xid']==dynamic['xid'] and retired['connection_id']==failed[0][0] and retired['remaining_sessions']==0 and retired['task_cancelled_before_release'] is True,'Original pending Try not cancelled/retired')
        need((out/(label+'-held-business.stdout')).read_text().strip()=='1\t7' and (out/(label+'-held-fence.stdout')).read_text().strip()=='1' and (out/(label+'-held-context.stdout')).read_bytes()==(out/(label+'-context.stdout')).read_bytes(),'Uncommitted held-response boundary differs')
        held_tc=[line.split('\t') for line in (out/(label+'-held-tc.stdout')).read_text().splitlines()]
        need(len(held_tc)==2 and all(bytes.fromhex(x).decode()==tried['xid'] and int(bid) in branches and bt=='TCC' and status=='1' and bytes.fromhex(app).decode()==branches[int(bid)].get('reported_application_data',branches[int(bid)]['application_data']) for x,bid,bt,status,app in held_tc),'Original TC held-success state differs')
        need((out/(label+'-held-business-thread.stdout')).read_text().strip()==str(retired['connection_id']),'Cancelled original SQL connection changed')
        commands=json.loads((out/'commands.json').read_bytes())
        observed=[r for r in commands if r['label'].startswith(label+'-cancelled-session-') and r['argv'][-1]=='SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID='+str(retired['connection_id'])]
        need(observed and observed[-1]['exit_code']==0 and (out/(observed[-1]['label']+'.stdout')).read_text().strip()=='0','Cancelled original SQL session remains')
    else:
        need(('Query',b'ROLLBACK') in failed[0][2],'Original unconfirmed Try did not roll back')
    abandoned=[row for row in uncommitted if row not in failed]
    if mode=='recover':
        killed=load('host-killed.json');need(killed['Id']==load('host-container-started.json')['Id'] and killed['State']['ExitCode']==137 and not killed['State']['Running'],'Real SIGKILL missing')
        need(shared.process(load('recovered-container-started.json'),version)!=first,'Host kernel PID did not change')
        pending_bytes=(case/'pending-journal.bin').read_bytes();pending=journal(pending_bytes);need(any(r['state']==1 for r in pending) and (case/'host.log').read_bytes().startswith(pending_bytes),'Durable Pending not observed/preserved')
        wait=load('abandoned-mysql-session.json')
        need(wait['business_wait_observed'] is True and len(abandoned)==1 and abandoned[0][0]==wait['connection_id'] and abandoned[0][1]==b'DELETE FROM tcc_managed WHERE id=1','Abandoned attempt not bound to business wait')
        need((out/(label+'-abandoned-session-count.stdout')).read_text().strip()=='0' and (out/(label+'-killed-business.stdout')).read_text().strip()=='1\t7','Killed attempt committed business or left session')
    else:need(not abandoned,'Normal case abandoned extra business DML')
    return dict(globals=1,branches=2,context_reports=1,lost_report_responses=int(not rejected),cancelled_report_waits=int(cancelled),definite_report_rejections=int(rejected),takeovers=int(mode=='recover'),health_transitions=4)


def verify(out,full=True):
    result=json.loads((out/'result.json').read_bytes())
    need((result['report_lost'] is True or result.get('report_fault') in ['report_cancel','report_reject']) and result['directions']==['rollback'] and result['context_report'] in ['delayed','immediate'],'Unexpected loss scope')
    if full:need(result['versions']==['199','185'] and result['modes']==['normal','recover'] and result['globals']==4,'Full dual-Rust report-loss host matrix missing')
    original=shared.verify_case
    try:
        shared.verify_case=verify_case
        return shared.verify(out,False)
    finally:shared.verify_case=original


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('evidence',type=Path);parser.add_argument('--partial',action='store_true');args=parser.parse_args()
    print(json.dumps(verify(args.evidence,not args.partial),sort_keys=True))
