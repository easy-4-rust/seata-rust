"""Read original observer bytes and prove delivery faults without inferring Finished as success."""
import hashlib
import json
from pathlib import Path
import subprocess
from java_writer_jdbc_profile_tc import ROOT, reg


def need(value,reason):
    if not value:raise ValueError(reason)


def parse(case,wire,mode):
    result=[];summaries={};all_events={}
    processes=json.loads((case/'proxy-processes.json').read_bytes())
    cleanup=json.loads((case/'proxy-cleanup.json').read_bytes())
    need({r['role'] for r in processes}=={'RM','TM'} and len(processes)==2
        and len({r['pid'] for r in processes})==2,'Owned proxy processes differ')
    need(len(cleanup)==2 and all(r['stopped'] and r['exit_code']==0 for r in cleanup)
        and {(r['role'],r['pid']) for r in cleanup}=={(r['role'],r['pid']) for r in processes},'Owned proxy cleanup differs')
    for role in ['RM','TM']:
        events=[json.loads(line) for line in (case/(role+'-frames.jsonl')).read_bytes().splitlines()]
        ready=[r for r in events if r['event']=='ready'];summary=[r for r in events if r['event']=='summary']
        process,=[r for r in processes if r['role']==role]
        need(len(ready)==1 and ready[0]['pid']==process['pid'] and ready[0]['role']==role,'Actual proxy readiness differs')
        need(len(summary)==1 and summary[0]['succeeded'] and not summary[0]['errors']
             and summary[0]['mode']==(mode if role=='RM' else 'basic')
             and summary[0]['faults']==(1 if role=='RM' else 0),'Actual proxy fault summary differs')
        summaries[role]=summary[0];all_events[role]=events
        for event in events:
            if event['event']!='frame':continue
            raw=bytes.fromhex(event['frame_hex'])
            value=wire.decode(dict(frame_hex=event['frame_hex'],id=event['request_id'],kind=event['request_type'],
                payload_type=event['kind'],sha256=hashlib.sha256(raw).hexdigest(),connection=(role,event['connection']),sequence=event['monotonic_ns']))
            value.update(action=event['action'],delivery_count=event['delivery_count'],role=role,
                recorded=event,body=raw[int.from_bytes(raw[7:9],'big'):])
            result.append(value)
    for role in ['RM','TM']:
        need(any(r['role']==role and r['code'] is None and r['kind']==3 for r in result)
             and any(r['role']==role and r['code'] is None and r['kind']==4 for r in result),'Native heartbeat request/response missing')
    return sorted(result,key=lambda r:r['sequence']),summaries,all_events


def callbacks(out,case,frames,summaries,events,mode,commit,xid,branch,resource):
    callback_kind,reply_kind=(3,4) if commit else (5,6)
    callbacks=[r for r in frames if r['code']==callback_kind]
    replies=[r for r in frames if r['code']==reply_kind]
    need(callbacks and replies and not any(r['code'] in ([5,6] if commit else [3,4]) for r in frames),'Original fault callback coverage differs')
    key=lambda r:(r['connection'],r['id'])
    need(len({key(r) for r in callbacks})==len(callbacks),'Original callback request key repeated')
    for callback in callbacks:
        need(callback['role']=='RM' and callback['xid']==xid and callback['branch_id']==branch
             and callback['branch_type']==3 and callback['resource']==resource and callback['application_data']=='','Original fault callback identity differs')
    for reply in replies:
        matches=[r for r in callbacks if key(r)==key(reply)]
        need(len(matches)==1 and matches[0]['sequence']<reply['sequence'] and reply['role']=='RM'
             and reply['xid']==xid and reply['branch_id']==branch and reply['result']==1 and reply['error']==0
             and reply['status']==(5 if commit else 8),'Original fault completion differs')
    summary=summaries['RM']
    if mode=='duplicate':
        chosen=[r for r in callbacks if r['action']=='duplicate_original']
        need(len(chosen)==1 and chosen[0]['delivery_count']==2 and summary['released']==1 and summary['closed']==0,'Original callback duplication differs')
        selected=[r for r in replies if key(r)==key(chosen[0])]
        need(len(selected)==2 and [r['action'] for r in selected]==['hold','release_original']
             and [r['delivery_count'] for r in selected]==[0,1]
             and selected[0]['frame']==selected[1]['frame']==bytes.fromhex(selected[1]['recorded']['released_frame_hex']),'Original duplicated reply release differs')
        for callback in callbacks:
            need(sum(key(r)==key(callback) for r in replies)==callback['delivery_count'],'Original duplicate reply coverage differs')
        exceptional=chosen+selected
    else:
        dropped=[r for r in replies if r['action']=='drop_and_close']
        need(len(dropped)==1 and dropped[0]['delivery_count']==0 and summary['closed']==1 and summary['released']==0
             and summary['connections']>=2 and len([r for r in events['RM'] if r['event']=='fault_close'])==1,'Original terminal loss/connection close differs')
        first,=[r for r in callbacks if key(r)==key(dropped[0])]
        later=[r for r in callbacks if r['connection'][1]>first['connection'][1] and r['body']==first['body']]
        need(later and any(any(key(r)==key(callback) and r['action']=='forward' and r['delivery_count']==1 for r in replies) for callback in later),'Original callback was not retried after reconnect')
        for callback in later:
            connection=callback['connection']
            need(any(r['code']==103 and r['connection']==connection and r['sequence']<callback['sequence'] for r in frames)
                 and any(r['code']==104 and r['connection']==connection and r.get('identified') is True and r['sequence']<callback['sequence'] for r in frames),'Actual RM re-registration differs')
        for callback in callbacks:
            count=sum(key(r)==key(callback) for r in replies)
            need(count<=callback['delivery_count'] and (callback['connection']==first['connection'] or count==callback['delivery_count']),'Reconnect callback reply coverage differs')
        exceptional=dropped
    need(all(any(r is selected for selected in exceptional) or (r['action']=='forward' and r['delivery_count']==1) for r in frames),'Unselected original frame delivery changed')
    source=subprocess.check_output(['git','-C',str(reg.ORACLE),'show',reg.PIN+':server/src/main/java/org/apache/seata/server/coordinator/DefaultCore.java'])
    need((out/'original-DefaultCore.java').read_bytes()==source,'Original terminal log source differs')
    branch_log=('Commit' if commit else 'Rollback')+' branch transaction successfully, xid = '+xid+' branchId = '+str(branch)
    global_log=('Committing global transaction is successfully done, xid = ' if commit else 'Rollback global transaction successfully, xid = ')+xid+'.'
    logs=(case/'tc-stdout.log').read_bytes()
    need(branch_log.encode() in logs and global_log.encode() in logs,'Original TC branch/global completion logs differ')
