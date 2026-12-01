"""Actual original identities and kernel-owned RM generations across host death."""
from verify_tc250_matrix import need,load,original_server_versions
from verify_tcc_host import wire


def retry_then_success(replies,direction):
    failed,success=(6,5) if direction=='commit' else (9,8)
    need(all(row['status'] in [failed,success] for row in replies),'Recovery reply status changed direction or retryability')
    refusals=[r for r in replies if r['status']==failed];completed=[r for r in replies if r['status']==success]
    need(refusals and completed,'Recovery lacks both original refusal and success')
    need(max(r['sequence'] for r in refusals)<min(r['sequence'] for r in completed),'Recovery refusal/restore order differs')
    return dict(refused=len(refusals),succeeded=len(completed))


def verify_case(folder,case):
    events=load(folder/'proxy-events.json');phase=case['phase'];direction=case['direction'];xid=phase['xid'];branch=phase['branch_id']
    need([r['sequence'] for r in events]==list(range(1,len(events)+1)),'Recovery native event sequence differs')
    frames=[wire.decode(row)|dict(direction=row['direction']) for row in events if row['event']=='wire']
    identifications=original_server_versions(frames)
    producer=load(folder/'producer-command.json');one=load(folder/'host-one-command.json');two=load(folder/'host-two-command.json');killed=load(folder/'host-one-killed.json')
    owners={producer['pid'],one['pid'],two['pid']};need(len(owners)==3,'Recovery process identities overlap')
    need(one['pid']==case['host_one']['pid']==killed['pid'] and two['pid']==case['host_two']['pid'],'Recovery native host PIDs differ')
    connected={r['connection']:r for r in events if r['event']=='connected'}
    need(connected and all(r['client_pid'] in owners and r['owner_api']=='GetExtendedTcpTable/TCP_TABLE_OWNER_PID_ALL' for r in connected.values()),'Recovery socket lacks actual kernel process owner')
    need(all(r['connection'] in connected for r in frames),'Recovery frame has no owned connection')
    rms=[r for r in frames if r['code']==103];rank={producer['pid']:0,one['pid']:1,two['pid']:2}
    roles=[connected[r['connection']]['client_pid'] for r in rms]
    need(len(rms)>=3 and len({r['connection'] for r in rms})==len(rms) and roles[0]==producer['pid'] and roles.count(producer['pid'])==1 and set(roles)==owners and [rank[p] for p in roles]==sorted(rank[p] for p in roles),'Recovery RM generations were replayed or substituted')
    need(all(r['resource']==phase['resource'] for r in rms),'Recovery RM changed original resource')
    first_connections={r['connection'] for r in rms if connected[r['connection']]['client_pid']==one['pid']}
    second_connections={r['connection'] for r in rms if connected[r['connection']]['client_pid']==two['pid']}
    cut=killed['proxy_sequence'];need(0<cut<len(events),'Recovery death sequence missing')
    need(all(r['sequence']<=cut for r in rms if r['connection'] in first_connections) and all(r['sequence']>cut for r in rms if r['connection'] in second_connections),'Recovery RM generation crossed actual first-host death')
    requests={};responses={}
    for row in frames:
        if row['kind'] in [3,4]:continue
        if row['kind']==2:
            need(row['code']==111 and row['branch_type']==0 and row['direction']=='tc-to-sdk','Recovery one-way maintenance misclassified');continue
        need(row['kind'] in [0,1],'Recovery native kind invalid')
        key=(row['direction'],row['connection'],row['id']);target=requests if row['kind']==0 else responses
        need(key not in target,'Recovery synchronous frame duplicated');target[key]=row
    unknown=load(folder/'runtime/end-result.json')['unknown'];pairs=[];unanswered_first=[]
    for key,request in requests.items():
        opposite='tc-to-sdk' if key[0]=='sdk-to-tc' else 'sdk-to-tc';reply=responses.pop((opposite,key[1],key[2]),None)
        if reply is None:
            if request['code'] in [3,5] and request['connection'] in first_connections and request['sequence']<=cut:unanswered_first.append(request);continue
            need(unknown is True and request['code']==(7 if direction=='commit' else 9) and connected[request['connection']]['client_pid']==producer['pid'],'Recovery unpaired request has no actual death/unknown outcome')
            continue
        need(reply['code']==request['code']+1,'Recovery original response request ID differs')
        if 'result' in reply:need(reply['result']==1 and reply.get('error',0)==0,'Recovery original protocol request failed')
        pairs.append((request,reply))
    need(not responses and unanswered_first,'Recovery lacks actual interrupted callback or has unmatched reply')
    def requests_of(code):return [r for r in requests.values() if r['code']==code]
    begins=requests_of(1);ends=requests_of(7)+requests_of(9);registrations=requests_of(11)
    need(len(begins)==len(ends)==len(registrations)==1 and ends[0]['code']==(7 if direction=='commit' else 9) and ends[0]['xid']==xid,'Recovery resent Begin/Register/End or changed direction')
    begin_reply=next(b for a,b in pairs if a is begins[0]);need(begin_reply['xid']==xid,'Recovery original Begin identity differs')
    register=registrations[0];need(register['xid']==xid and register['branch_type']==0 and register['resource']==phase['resource'] and register['lock_key']==phase['lock'] and register['application_data']=='','Recovery original AT registration differs')
    registered=next(b for a,b in pairs if a is register);need(registered['branch_id']==branch,'Recovery original registration receipt differs')
    reports=requests_of(13);need(len(reports)==1 and reports[0]['xid']==xid and reports[0]['branch_id']==branch and reports[0]['branch_type']==0 and reports[0]['status']==2,'Recovery original phase-one report differs')
    callback_code=3 if direction=='commit' else 5;callbacks=requests_of(3)+requests_of(5)
    need(callbacks and all(r['code']==callback_code and r['xid']==xid and r['branch_id']==branch and r['branch_type']==0 and r['resource']==phase['resource'] and r['application_data']=='' and r['connection'] in first_connections|second_connections for r in callbacks),'Recovery original callback identity/direction differs')
    need(any(r['connection'] in first_connections and r['sequence']<=cut for r in callbacks),'Recovery first host had no callback before death')
    replies=[b for a,b in pairs if a['code']==callback_code and a['connection'] in second_connections]
    need(all(r['xid']==xid and r['branch_id']==branch and connected[r['connection']]['client_pid']==two['pid'] for r in replies),'Recovery success/refusal came from another branch or host')
    outcome=retry_then_success(replies,direction)
    for request,reply in pairs:
        if request['code'] in [7,9]:need(reply['status'] in ([8,9] if direction=='commit' else [11]),'Recovery End response cannot prove requested outcome')
    errors=[r for r in events if r['event']=='stream_error']
    need(all(r['connection'] in first_connections and r['error_type']=='ConnectionResetError' and r['winerror']==10054 and r['pending_bytes']==0 for r in errors),'Recovery has unattributed or truncated stream error')
    proxy=load(folder/'proxy-result.json');need(len(proxy['errors'])==len(errors) and proxy['field_translation'] is proxy['fault_injection'] is False,'Recovery proxy changed actual native behavior')
    return dict(frames=len(frames),identifications=identifications,connections=len(connected),interrupted_callbacks=len(unanswered_first),**outcome)
