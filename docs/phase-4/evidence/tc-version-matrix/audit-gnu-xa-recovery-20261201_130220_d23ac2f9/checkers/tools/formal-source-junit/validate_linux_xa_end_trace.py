"""Join the actual typed end result with read-only TM counters and original End frames."""
import json


def need(condition,reason):
    if not condition:raise ValueError(reason)


STATUS_NAMES=['Unknown','Begin','Committing','CommitRetrying','Rollbacking','RollbackRetrying','TimeoutRollbacking','TimeoutRollbackRetrying','AsyncCommitting','Committed','CommitFailed','Rollbacked','RollbackFailed','TimeoutRollbacked','TimeoutRollbackFailed','Finished','CommitRetryTimeout','RollbackRetryTimeout']
FIELDS=['active','observed','tc_rejected','unknown','not_sent','local_rejected','cancelled','protocol_errors']


def verify_case(case,frames,operation,xid,request_timeout_ms):
    path=case/'observations/proof/original-java-xa-end-result.json'
    need(path.is_file(),'Typed initial end observation missing')
    value=json.loads(path.read_bytes());observation=value['observation'];kind=observation['kind']
    need(type(value['elapsed_ms']) is int and value['elapsed_ms']>=0,'Typed end elapsed observation invalid')
    need(value['schema_version']==1 and value['operation']==operation and value['xid']==xid
         and value['request_timeout_ms']==request_timeout_ms,'Typed initial end identity/budget differs')
    ends=[r for r in frames if r['code'] in [7,9]]
    need(len(ends)==1 and ends[0]['code']==(7 if operation=='Commit' else 9) and ends[0]['xid']==xid,'Typed initial end request differs')
    end=ends[0];all_replies=[r for r in frames if r['code'] in [8,10]]
    replies=[r for r in all_replies if r['connection']==end['connection'] and r['id']==end['id'] and r['sequence']>end['sequence']]
    # Only the first causally matching response can settle this call; retain every raw event.
    replies=replies[:1]
    for reply in all_replies:
        if reply['sequence']<end['sequence'] or reply['connection']==end['connection']:continue
        registrations=[r for r in frames if r['code']==101 and r['connection']==reply['connection']]
        need(kind in ['unknown','protocol_failure'] and reply['id']==end['id'] and reply['code']==end['code']+1
             and len(registrations)==1 and end['sequence']<registrations[0]['sequence']<reply['sequence'],
             'Uncorrelated late End response lacks actual re-registration')
    need(len(replies)<=1 and all(r['connection']==end['connection'] and r['id']==end['id'] for r in replies),'Typed end response correlation differs')
    need(value['metrics_before']==dict.fromkeys(FIELDS,0) and value['opposite_metrics']==dict.fromkeys(FIELDS,0),'Initial/opposite TM metrics differ')
    expected=dict.fromkeys(FIELDS,0)
    need(kind in ['observed','unknown','definite_rejected','protocol_failure'],'Unexpected typed initial end result')
    expected[{'observed':'observed','unknown':'unknown','definite_rejected':'tc_rejected','protocol_failure':'unknown'}[kind]]=1
    if kind=='protocol_failure':expected['protocol_errors']=1
    need(value['metrics_after']==expected,'Typed result and TM settlement metrics disagree')
    need(observation['xid']==xid,'Typed result lost original XID')
    if kind=='unknown':
        need(observation['operation']==operation and observation['request_id']==end['id']
             and observation['source_unknown'] is True,'Unknown end lost sent request identity')
    elif kind=='protocol_failure':
        need(observation['operation']==operation and observation['may_have_effect'] is True
             and observation['reason']=='invalid protocol response'
             and observation['request_id']==end['id'] and observation['source_unknown'] is True,
             'Protocol failure lost actual sent request uncertainty')
        need(len(replies)==1 and replies[0]['code']!=end['code']+1,
             'Typed protocol failure lacks original mismatched response')
    else:
        need(len(replies)==1,'Typed authoritative response missing')
        reply=replies[0]
        need(reply['code']==end['code']+1,'Authoritative typed result used wrong response type')
        need(reply['result']==(1 if kind=='observed' else 0) and observation['result_code']==reply['result']
             and observation['exception_code']==reply['error'] and observation['status_code']==reply['status'],'Typed response prefix/status differs')
        need(0<=reply['status']<len(STATUS_NAMES) and observation['status']==STATUS_NAMES[reply['status']],'Typed response status name differs')
        need(observation['message']==(reply.get('message') or None),'Typed response optional message differs')
        if kind=='definite_rejected':need(observation['operation']==operation,'Rejected operation differs')
    return kind
