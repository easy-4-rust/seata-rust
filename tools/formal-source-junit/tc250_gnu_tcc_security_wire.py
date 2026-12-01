"""Original GNU secure TCC reports, real EOF, normal and killed generations."""
from verify_tc250_matrix import need,load,original_server_versions
from verify_tcc_host import wire
from verify_linux_tcc_host import reported_value


def verify_case(folder,case):
    tried=case['tried'];xid=tried['xid'];direction=case['direction'];policy=case['policy']
    branches={int(row['branch_id']):row for row in tried['branches']}
    need(len(branches)==2 and {r['resource_id'] for r in branches.values()}=={'tcc-host-static','tcc-host-reporting'},'TCC original two-action registration differs')
    for index,row in enumerate(tried['branches'],1):
        import json
        need(row['xid']==xid and json.loads(row['application_data'])==dict(actionContext=dict(useTCCFence=True,id=index,amount=7)),'TCC original action input changed')
    reporting=next(r for r in branches.values() if r['resource_id']=='tcc-host-reporting');versions=reporting['reported_versions'];count=1 if policy=='delayed' else 2
    need(len(versions)==count+1 and versions[0]==reporting['application_data'] and versions[-1]==reporting['reported_application_data'] and reporting['context_report']==policy,'TCC original report versions differ')
    for index,value in enumerate(versions[1:],1):reported_value(value,policy=='immediate' and index==2)
    events=load(folder/'proxy-events.json');need([r['sequence'] for r in events]==list(range(1,len(events)+1)),'TCC native event sequence differs')
    frames=[wire.decode(r)|dict(direction=r['direction']) for r in events if r['event']=='wire'];identified=original_server_versions(frames)
    connected={r['connection']:r for r in events if r['event']=='connected'}
    need(connected and all(r['connection'] in connected for r in frames),'GNU TCC frame lacks original connection')
    registrations=[r for r in frames if r['code']==103];recover=case['mode']=='recover'
    need(len(registrations)==(6 if recover else 4),'Secure TCC original RM resource population differs')
    producer_connection=registrations[0]['connection'];host_connections={r['connection'] for r in registrations if r['connection']!=producer_connection}
    cut=load(folder/'host-killed.json')['proxy_sequence'] if recover else 0
    first_connections={r['connection'] for r in registrations if r['connection']!=producer_connection and r['sequence']<=cut}
    second_connections=host_connections-first_connections
    need(len(host_connections)==(2 if recover else 1) and second_connections and (bool(first_connections) is recover),'Secure TCC actual host generations differ')
    for connection in {r['connection'] for r in registrations}:
        rows=[r for r in registrations if r['connection']==connection]
        need(len(rows)==2 and {r['resource'] for r in rows}=={'tcc-host-static','tcc-host-reporting'},'Secure TCC generation did not identify both resources')
    first_sequence=min(r['sequence'] for r in registrations if r['connection'] in host_connections)
    need(any(r['event']=='eof' and r['connection']==producer_connection and r['direction']=='sdk-to-tc' and r['sequence']<first_sequence for r in events),'Secure TCC producer RM remained before takeover')
    requests={};responses={};maintenance=0
    for row in frames:
        if row['kind'] in [3,4]:continue
        if row['kind']==2:
            need(row['code']==111 and row['direction']=='tc-to-sdk' and row['branch_type']==0 and row['resource'] in ['tcc-host-static','tcc-host-reporting'] and row['save_days']==7,'TCC native maintenance misclassified');maintenance+=1;continue
        key=(row['direction'],row['connection'],row['id']);target=requests if row['kind']==0 else responses
        need(row['kind'] in [0,1] and key not in target,'TCC native synchronous frame duplicated');target[key]=row
    end=load(folder/'runtime/end-result.json');need(end['pid']==tried['pid']==case['completed']['pid']==1 and end['rollback'] is (direction=='rollback'),'TCC original End observation belongs to another producer/direction')
    unknown=end['result'].startswith('Err(UnknownOutcome { operation: '+('Commit' if direction=='commit' else 'Rollback')) and 'ResponseTimeout' in end['result']
    need(unknown or end['result'].startswith(('Ok(Observed {','Err(DefiniteRejected {')),'Secure TCC original typed End category missing')
    pairs=[];interrupted=[];unknown_ends=0
    for key,request in requests.items():
        opposite='tc-to-sdk' if key[0]=='sdk-to-tc' else 'sdk-to-tc';reply=responses.pop((opposite,key[1],key[2]),None)
        if reply is None:
            if request['code'] in [3,5] and request['connection'] in first_connections and request['sequence']<=cut:interrupted.append(request);continue
            need(unknown and request['code']==(7 if direction=='commit' else 9) and request['connection'] not in first_connections|second_connections,'TCC unanswered request has no observed death or typed unknown End');unknown_ends+=1;continue
        need(reply['code']==request['code']+1,'TCC response lost original connection/request pairing')
        if 'result' in reply and request['code'] not in [7,9]:need(reply['result']==1 and reply.get('error',0)==0,'TCC original RPC was rejected')
        pairs.append((request,reply))
    need(not responses and bool(interrupted) is recover,'TCC actual interrupted callback missing or extra response present')
    def requests_of(code):return [r for r in requests.values() if r['code']==code]
    begins=requests_of(1);ends=requests_of(7)+requests_of(9);registered=requests_of(11)
    need(len(begins)==len(ends)==1 and len(registered)==2 and ends[0]['code']==(7 if direction=='commit' else 9) and ends[0]['xid']==xid,'TCC resent original business Begin/Register/End')
    need(next(b for a,b in pairs if a is begins[0])['xid']==xid,'TCC original global receipt differs')
    seen=set()
    for request in registered:
        response=next(b for a,b in pairs if a is request);branch=response['branch_id'];expected=branches.get(branch)
        need(expected is not None and request['xid']==xid and request['branch_type']==1 and request['resource']==expected['resource_id'] and request['lock_key']=='' and request['application_data']==expected['application_data'],'TCC original branch registration/receipt differs');seen.add(branch)
    need(seen==set(branches),'TCC original registered branch population differs')
    reports=requests_of(13);need(len(reports)==count,'TCC delayed/immediate report count differs')
    for index,request in enumerate(reports,1):need(request['branch_type']==1 and request['xid']==xid and request['branch_id']==int(reporting['branch_id']) and request['resource']=='' and request['status']==1 and request['application_data']==versions[index],'TCC original report byte content differs')
    callback_code=3 if direction=='commit' else 5;callbacks=requests_of(3)+requests_of(5);successes=set()
    for request in callbacks:
        expected=branches.get(request['branch_id']);need(expected is not None and request['code']==callback_code and request['branch_type']==1 and request['xid']==xid and request['resource']==expected['resource_id'] and request['application_data']==expected.get('reported_application_data',expected['application_data']) and request['connection'] in first_connections|second_connections,'TCC original callback identity/latest context differs')
    for request,reply in pairs:
        if request['code'] in [3,5]:
            need(request['connection'] in second_connections and reply['xid']==xid and reply['branch_id']==request['branch_id'] and reply['status']==(5 if direction=='commit' else 8),'TCC successful original callback came from another generation/direction');successes.add(reply['branch_id'])
    need(successes==set(branches) and all(r['connection'] in first_connections for r in interrupted),'TCC both original actions did not complete under recovered host')
    end_replies=[b for a,b in pairs if a['code'] in [7,9]]
    if end['result'].startswith('Ok(Observed {'):need(len(end_replies)==1 and end_replies[0]['result']==1 and end_replies[0]['error']==0,'Secure TCC known success lacks actual authoritative response')
    if end['result'].startswith('Err(DefiniteRejected {'):need(len(end_replies)==1 and end_replies[0]['result']==0,'Secure TCC definite rejection lacks authoritative failure')
    errors=[r for r in events if r['event']=='stream_error'];need(all(r['connection'] in first_connections and r['error_type']=='ConnectionResetError' and r['winerror']==10054 and r['pending_bytes']==0 for r in errors),'TCC stream error was not an actual first-host reset')
    proxy=load(folder/'proxy-result.json');need(len(proxy['errors'])==len(errors) and proxy['field_translation'] is proxy['fault_injection'] is False,'TCC recorder substituted or rewrote native frames')
    return dict(globals=1,branches=2,typed_unknown_ends=int(unknown),observed_ends=int(end['result'].startswith('Ok(Observed {')),failed_end_replies=sum(r['result']==0 for r in end_replies),context_reports=count,frames=len(frames),connections=len(connected),identifications=identified,interrupted_callbacks=len(interrupted),unknown_ends=unknown_ends,maintenance_messages=maintenance)
