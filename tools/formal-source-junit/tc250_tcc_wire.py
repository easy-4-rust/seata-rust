"""Original TCC report/callback bytes and kernel-owned generations for 2.5 recovery."""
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
    producer=load(folder/'producer-command.json');first=load(folder/'host-command.json');second=load(folder/'host-recovered-command.json');killed=load(folder/'host-killed.json')
    owners={producer['pid'],first['pid'],second['pid']};need(len(owners)==3 and producer['pid']==tried['pid']==case['completed']['pid'] and first['pid']==case['host_one']['pid']==killed['pid'] and second['pid']==case['host_two']['pid'],'TCC actor generations differ')
    connected={r['connection']:r for r in events if r['event']=='connected'}
    need(connected and all(r['client_pid'] in owners and r['owner_api']=='GetExtendedTcpTable/TCP_TABLE_OWNER_PID_ALL' for r in connected.values()) and all(r['connection'] in connected for r in frames),'TCC native connection is not kernel-bound to an owned process')
    registrations=[r for r in frames if r['code']==103];roles=[connected[r['connection']]['client_pid'] for r in registrations];ranks={producer['pid']:0,first['pid']:1,second['pid']:2}
    need(len(registrations)>=6 and roles[0]==producer['pid'] and roles.count(producer['pid'])==2 and set(roles)==owners and [ranks[p] for p in roles]==sorted(ranks[p] for p in roles),'TCC RM registration generation/order differs')
    for connection in {r['connection'] for r in registrations}:
        rows=[r for r in registrations if r['connection']==connection]
        need(len(rows)==2 and {r['resource'] for r in rows}=={'tcc-host-static','tcc-host-reporting'},'TCC RM generation did not identify both actual resources')
    first_connections={r['connection'] for r in registrations if connected[r['connection']]['client_pid']==first['pid']};second_connections={r['connection'] for r in registrations if connected[r['connection']]['client_pid']==second['pid']}
    cut=killed['proxy_sequence'];need(0<cut<len(events) and all(r['sequence']<=cut for r in registrations if r['connection'] in first_connections) and all(r['sequence']>cut for r in registrations if r['connection'] in second_connections),'TCC RM re-registration crossed actual host death')
    requests={};responses={};maintenance=0
    for row in frames:
        if row['kind'] in [3,4]:continue
        if row['kind']==2:
            need(row['code']==111 and row['direction']=='tc-to-sdk' and row['branch_type']==0 and row['resource'] in ['tcc-host-static','tcc-host-reporting'] and row['save_days']==7,'TCC native maintenance misclassified');maintenance+=1;continue
        key=(row['direction'],row['connection'],row['id']);target=requests if row['kind']==0 else responses
        need(row['kind'] in [0,1] and key not in target,'TCC native synchronous frame duplicated');target[key]=row
    end=load(folder/'runtime/end-result.json');need(end['pid']==producer['pid'] and end['rollback'] is (direction=='rollback'),'TCC original End observation belongs to another producer/direction')
    unknown=end['result'].startswith('Err(UnknownOutcome { operation: '+('Commit' if direction=='commit' else 'Rollback')) and 'ResponseTimeout' in end['result']
    pairs=[];interrupted=[];unknown_ends=0
    for key,request in requests.items():
        opposite='tc-to-sdk' if key[0]=='sdk-to-tc' else 'sdk-to-tc';reply=responses.pop((opposite,key[1],key[2]),None)
        if reply is None:
            if request['code'] in [3,5] and request['connection'] in first_connections and request['sequence']<=cut:interrupted.append(request);continue
            need(unknown and request['code']==(7 if direction=='commit' else 9) and connected[request['connection']]['client_pid']==producer['pid'],'TCC unanswered request has no observed death or typed unknown End');unknown_ends+=1;continue
        need(reply['code']==request['code']+1,'TCC response lost original connection/request pairing')
        if 'result' in reply:need(reply['result']==1 and reply.get('error',0)==0,'TCC original RPC was rejected')
        pairs.append((request,reply))
    need(not responses and interrupted,'TCC actual interrupted callback missing or extra response present')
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
    need(successes==set(branches) and all(connected[r['connection']]['client_pid']==first['pid'] for r in interrupted),'TCC both original actions did not complete under recovered host')
    errors=[r for r in events if r['event']=='stream_error'];need(all(r['connection'] in first_connections and r['error_type']=='ConnectionResetError' and r['winerror']==10054 and r['pending_bytes']==0 for r in errors),'TCC stream error was not an actual first-host reset')
    proxy=load(folder/'proxy-result.json');need(len(proxy['errors'])==len(errors) and proxy['field_translation'] is proxy['fault_injection'] is False,'TCC recorder substituted or rewrote native frames')
    return dict(globals=1,branches=2,context_reports=count,frames=len(frames),connections=len(connected),identifications=identified,interrupted_callbacks=len(interrupted),unknown_ends=unknown_ends,maintenance_messages=maintenance)
