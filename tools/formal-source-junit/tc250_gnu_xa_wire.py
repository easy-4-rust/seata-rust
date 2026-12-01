"""Original GNU XA registrations, typed End, EOF and actual three-host handoff."""
from verify_tc250_matrix import need,load,original_server_versions
from verify_tcc_host import wire
from validate_linux_xa_end_trace import verify_case as typed_end


class RuntimeObservation:
    """Map the retained runtime to the existing read-only typed End verifier."""
    def __init__(self,folder):self.folder=folder
    def __truediv__(self,path):
        need(path=='observations/proof/original-java-xa-end-result.json','XA typed observation mapping changed')
        return self.folder/'runtime/proof/original-java-xa-end-result.json'


def verify_case(folder,case):
    point=case['checkpoint'];xid=point['xid'];branch=int(point['branch_id']);resource=point['resource_id'];direction=case['direction']
    events=load(folder/'proxy-events.json');need([r['sequence'] for r in events]==list(range(1,len(events)+1)),'XA native event order differs')
    frames=[wire.decode(row)|dict(direction=row['direction']) for row in events if row['event']=='wire'];identified=original_server_versions(frames)
    connected={r['connection']:r for r in events if r['event']=='connected'}
    need(connected and all(r['connection'] in connected for r in frames),'GNU XA frame lacks original connection')
    rms=[r for r in frames if r['code']==103];cut=load(folder/'host-killed.json')['proxy_sequence']
    need(len(rms)==4 and len({r['connection'] for r in rms})==4 and all(r['resource']==resource for r in rms) and rms[1]['sequence']<=cut<rms[2]['sequence']<rms[3]['sequence'],'GNU XA original RM generations/resource differ')
    generations=[{r['connection']} for r in rms]
    for left,right in [(0,1),(2,3)]:
        need(any(r['event']=='eof' and r['connection']==rms[left]['connection'] and r['direction']=='sdk-to-tc' and r['sequence']<rms[right]['sequence'] for r in events),'GNU XA previous RM did not close before next host')
    kind=typed_end(RuntimeObservation(folder),frames,'Commit' if direction=='commit' else 'Rollback',xid,15000)
    requests={};responses={};maintenance=0
    for row in frames:
        if row['kind'] in [3,4]:continue
        if row['kind']==2:
            need(row['code']==111 and row['direction']=='tc-to-sdk' and row['branch_type']==0 and row['resource']==resource and row['save_days']==7,'XA one-way native maintenance differs');maintenance+=1;continue
        key=(row['direction'],row['connection'],row['id']);target=requests if row['kind']==0 else responses
        need(row['kind'] in [0,1] and key not in target,'XA synchronous native identity duplicated');target[key]=row
    pairs=[];interrupted=[];unknown_ends=0
    for key,request in requests.items():
        opposite='tc-to-sdk' if key[0]=='sdk-to-tc' else 'sdk-to-tc';reply=responses.pop((opposite,key[1],key[2]),None)
        if reply is None:
            if request['code'] in [3,5] and request['connection'] in generations[1] and request['sequence']<=cut:interrupted.append(request);continue
            need(kind=='unknown' and request['code']==(7 if direction=='commit' else 9) and request['connection'] in {r['connection'] for r in frames if r['code']==101 and r['connection'] not in set.union(*generations)},'XA unanswered request lacks actual death or typed unknown End');unknown_ends+=1;continue
        need(reply['code']==request['code']+1,'XA original synchronous pairing changed')
        if 'result' in reply and request['code'] not in [7,9]:need(reply['result']==1 and reply.get('error',0)==0,'XA original RPC rejected')
        pairs.append((request,reply))
    need(not responses and interrupted,'XA actual interrupted callback missing or extra response present')
    def of(code):return [r for r in requests.values() if r['code']==code]
    begins=of(1);ends=of(7)+of(9);registered=of(11)
    need(len(begins)==len(ends)==len(registered)==1 and not of(13) and ends[0]['code']==(7 if direction=='commit' else 9) and ends[0]['xid']==xid,'XA resent business Begin/Register/End or reported AT phase one')
    need(next(b for a,b in pairs if a is begins[0])['xid']==xid,'XA original Begin receipt differs')
    request=registered[0];response=next(b for a,b in pairs if a is request)
    need(response['branch_id']==branch and request['branch_type']==3 and request['xid']==xid and request['resource']==resource and request['lock_key']==request['application_data']=='','XA original branch registration differs')
    body=request['frame'][int.from_bytes(request['frame'][7:9],'big'):];at=2;at+=2+int.from_bytes(body[at:at+2],'big');at+=1;at+=2+int.from_bytes(body[at:at+2],'big');need(body[at:]==bytes(8),'XA original optional application/lock encoding changed')
    callbacks=of(3)+of(5)
    need(all(r['code']==(3 if direction=='commit' else 5) and r['xid']==xid and r['branch_id']==branch and r['branch_type']==3 and r['resource']==resource and r['application_data']=='' and r['connection'] in generations[1]|generations[2] for r in callbacks),'XA callback changed original identity or used another generation')
    successes=0
    for request,reply in pairs:
        if request['code'] in [3,5]:
            need(request['connection'] in generations[2] and reply['xid']==xid and reply['branch_id']==branch and reply['status']==(5 if direction=='commit' else 8),'XA original successful callback came from another host or direction');successes+=1
    need(successes>=1,'XA recovered original branch did not succeed')
    errors=[r for r in events if r['event']=='stream_error'];need(all(r['connection'] in generations[1] and r['error_type']=='ConnectionResetError' and r['winerror']==10054 and r['pending_bytes']==0 for r in errors),'XA stream reset was not original host death')
    proxy=load(folder/'proxy-result.json');need(len(proxy['errors'])==len(errors) and proxy['field_translation'] is proxy['fault_injection'] is False,'XA recorder rewrote or injected native traffic')
    end_replies=[r for r in frames if r['code'] in [8,10]]
    need(all(r['result'] in [0,1] and 0<=r['status']<=17 for r in end_replies),'GNU XA original End response prefix/status outside Java protocol')
    failed=[r for r in end_replies if r['result']==0]
    return dict(globals=1,branches=1,failed_end_replies=len(failed),failed_end_finished=sum(r['status']==15 for r in failed),failed_end_retrying=sum(r['status']==5 for r in failed),frames=len(frames),connections=len(connected),identifications=identified,interrupted_callbacks=len(interrupted),successful_callbacks=successes,unknown_ends=unknown_ends,maintenance_messages=maintenance,**{'end_'+kind:1})
