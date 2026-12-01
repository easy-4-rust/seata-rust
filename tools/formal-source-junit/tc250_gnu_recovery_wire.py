"""Original GNU AT callback identities, actual EOF/death and retry ordering."""
from verify_tc250_matrix import need,load,original_server_versions
from verify_tcc_host import wire
from tc250_recovery_wire import retry_then_success


def verify_case(folder,case):
    events=load(folder/'proxy-events.json');phase=case['phase'];direction=case['direction'];xid=phase['xid'];branch=phase['branch_id']
    need([r['sequence'] for r in events]==list(range(1,len(events)+1)),'GNU AT native event sequence differs')
    frames=[wire.decode(r)|dict(direction=r['direction']) for r in events if r['event']=='wire'];identified=original_server_versions(frames)
    connected={r['connection']:r for r in events if r['event']=='connected'};need(connected and all(r['connection'] in connected for r in frames),'GNU AT frame lacks original connection')
    rms=[r for r in frames if r['code']==103];cut=load(folder/'host-one-killed.json')['proxy_sequence']
    need(len(rms)>=3 and len({r['connection'] for r in rms})==len(rms) and all(r['resource']==phase['resource'] for r in rms),'GNU AT original RM identity/population differs')
    producer=rms[0]['connection'];first={r['connection'] for r in rms[1:] if r['sequence']<=cut};second={r['connection'] for r in rms[1:] if r['sequence']>cut}
    need(first and second and not first.intersection(second) and 0<cut<len(events),'GNU AT native host generations did not cross actual SIGKILL')
    need(any(r['event']=='eof' and r['connection']==producer and r['direction']=='sdk-to-tc' and r['sequence']<rms[1]['sequence'] for r in events),'GNU AT producer RM was not actually closed before host registration')
    requests={};responses={};maintenance=0
    for row in frames:
        if row['kind'] in [3,4]:continue
        if row['kind']==2:
            need(row['code']==111 and row['direction']=='tc-to-sdk' and row['branch_type']==0 and row['resource']==phase['resource'] and row['save_days']==7,'GNU AT one-way maintenance differs');maintenance+=1;continue
        key=(row['direction'],row['connection'],row['id']);target=requests if row['kind']==0 else responses
        need(row['kind'] in [0,1] and key not in target,'GNU AT synchronous native identity duplicated');target[key]=row
    unknown=load(folder/'runtime/end-result.json')['unknown'];pairs=[];interrupted=[];unanswered_ends=0
    for key,request in requests.items():
        opposite='tc-to-sdk' if key[0]=='sdk-to-tc' else 'sdk-to-tc';reply=responses.pop((opposite,key[1],key[2]),None)
        if reply is None:
            if request['code'] in [3,5] and request['connection'] in first and request['sequence']<=cut:interrupted.append(request);continue
            need(unknown is True and request['code']==(7 if direction=='commit' else 9),'GNU AT unanswered request lacks observed death or original unknown End');unanswered_ends+=1;continue
        need(reply['code']==request['code']+1,'GNU AT synchronous response changed original request correlation')
        if 'result' in reply and request['code'] not in [7,9]:need(reply['result']==1 and reply.get('error',0)==0,'GNU AT original RPC rejected')
        pairs.append((request,reply))
    def of(code):return [r for r in requests.values() if r['code']==code]
    begins=of(1);ends=of(7)+of(9);registrations=of(11)
    need(len(begins)==len(ends)==len(registrations)==1 and ends[0]['xid']==xid and ends[0]['code']==(7 if direction=='commit' else 9),'GNU AT replayed original Begin/Register/End or changed direction')
    begin_reply=next(b for a,b in pairs if a is begins[0]);need(begin_reply['xid']==xid,'GNU AT original Begin receipt differs')
    register=registrations[0];registered=next(b for a,b in pairs if a is register)
    need(register['connection']==producer and register['xid']==xid and register['branch_type']==0 and register['resource']==phase['resource'] and register['lock_key']==phase['lock'] and register['application_data']=='' and registered['branch_id']==branch,'GNU AT original registration receipt/parameters differ')
    reports=of(13);need(len(reports)==1 and reports[0]['xid']==xid and reports[0]['branch_id']==branch and reports[0]['branch_type']==0 and reports[0]['status']==2,'GNU AT original phase-one report differs')
    callbacks=of(3)+of(5);code=3 if direction=='commit' else 5
    need(callbacks and all(r['code']==code and r['xid']==xid and r['branch_id']==branch and r['branch_type']==0 and r['resource']==phase['resource'] and r['application_data']=='' and r['connection'] in first|second for r in callbacks),'GNU AT callback changed original identity or host generation')
    replies=[b for a,b in pairs if a['code']==code and a['connection'] in second];need(all(r['xid']==xid and r['branch_id']==branch for r in replies),'GNU AT refusal/success came from another branch')
    outcome=retry_then_success(replies,direction);end=ends[0];late=[]
    for reply in responses.values():
        registries=[r for r in frames if r['code']==101 and r['connection']==reply['connection']]
        need(unknown is True and reply['code']==end['code']+1 and reply['id']==end['id'] and len(registries)==1 and end['sequence']<registries[0]['sequence']<reply['sequence'],'GNU AT extra response lacks actual unknown-End re-registration');late.append(reply)
    end_replies=[b for a,b in pairs if a is end]+late;failed_ends=0
    for reply in end_replies:
        if reply['result']==0:
            need(unknown is True and reply['error']==18 and reply['status']==15,'GNU AT original End rejection lost uncertainty or changed category');failed_ends+=1
        else:need(reply['status'] in ([8,9] if direction=='commit' else [11]),'GNU AT original End cannot establish requested direction')
    need(interrupted,'GNU AT actual interrupted first callback missing')
    errors=[r for r in events if r['event']=='stream_error'];need(all(r['connection'] in first and r['error_type']=='ConnectionResetError' and r['winerror']==10054 and r['pending_bytes']==0 for r in errors),'GNU AT reset was not original host death')
    proxy=load(folder/'proxy-result.json');need(len(proxy['errors'])==len(errors) and proxy['field_translation'] is proxy['fault_injection'] is False,'GNU AT recorder translated or injected frames')
    return dict(frames=len(frames),identifications=identified,connections=len(connected),interrupted_callbacks=len(interrupted),unknown_ends=int(unknown),unanswered_ends=unanswered_ends,failed_end_replies=failed_ends,maintenance_messages=maintenance,**outcome)
