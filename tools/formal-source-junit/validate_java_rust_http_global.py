"""Independent same-XID, real participant ownership, original Undo and reverse rollback audit."""
import argparse,hashlib,json,os,re
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,need,sha,reg,module


def verify(out,full=True,source_current=True):
    seen=set()
    for row in json.loads((out/'catalog.json').read_bytes())['members']:
        name=row['path'];need(not Path(name).is_absolute() and '..' not in Path(name).parts and name not in seen,'Invalid same-global member');seen.add(name);need(sha(out/name)==row['sha256'],'Same-global member differs')
    need(seen=={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'},'Same-global catalog incomplete')
    result=json.loads((out/'result.json').read_bytes());need(result['status']=='passed' and not result['mocks'] and result['tc_sha256']==reg.JAR_SHA,'Same-global result differs')
    need((out/'java-pin.stdout').read_text().strip()==reg.PIN,'Original Java source pin differs')
    status_path=out/'branch-status-source.stdout'
    status_source=status_path.read_text(encoding='utf-8') if status_path.exists() else (reg.ORACLE/'core/src/main/java/org/apache/seata/core/model/BranchStatus.java').read_text(encoding='utf-8')
    if source_current:
        need(status_path.exists() and any(c['label']=='branch-status-source' and c['argv'][-1]==reg.PIN+':core/src/main/java/org/apache/seata/core/model/BranchStatus.java' for c in json.loads((out/'commands.json').read_bytes())),'Pinned original status source missing')
        need(any(c['label']=='java-report-source' and c['argv'][-1]==reg.PIN+':rm-datasource/src/main/java/org/apache/seata/rm/datasource/ConnectionProxy.java' for c in json.loads((out/'commands.json').read_bytes())),'Pinned original report source missing')
    statuses={name:int(value) for name,value in re.findall(r'^\s*(\w+)\((\d+)\)[,;]',status_source,re.M)}
    need(all(name in statuses for name in ['PhaseOne_Done','PhaseTwo_Committed','PhaseTwo_Rollbacked']),'Original status names absent')
    if full:need(result['versions']==['1.99','1.85'] and result['shapes']==['shared','separate'] and result['modes']==['commit','rollback','java_failure','response_lost'] and result['globals']==16,'Full same-global matrix missing')
    for name,digest in json.loads((out/'source-inputs.json').read_bytes()).items():
        need(sha(out/'source'/name)==digest and (not source_current or sha(ROOT/name)==digest),'Actual same-global source differs')
    need(all(row['exit_code']==0 for row in json.loads((out/'commands.json').read_bytes())),'Same-global command failed')
    for row in json.loads((out/'dependencies.json').read_bytes()):need(sha(Path(row['path']))==row['sha256'],'Original same-global dependency differs')
    observations=json.loads((out/'observations.json').read_bytes());need(len(observations)==result['globals'],'Same-global observation count differs')
    need({(r['version'],r['shape'],r['mode']) for r in observations}=={(v,s,m) for v in result['versions'] for s in result['shapes'] for m in result['modes']},'Same-global coverage differs')
    binaries=json.loads((out/'binaries.json').read_bytes());oracle=json.loads((out/'java-oracle.json').read_bytes());need(oracle['jackson']=='2.18.3','Original Undo parser differs')
    decoder=module('same_global_original_wire',ROOT/'tools/java-go-at-shared-lock/wire.py');xids=set();undo_count=0
    for observation in observations:
        version,shape,mode=(observation[k] for k in ['version','shape','mode']);label=version+'-'+shape+'-'+mode;folder=out/label
        rust=json.loads((folder/'rust-phase.json').read_bytes());java=json.loads((folder/'java-phase.json').read_bytes());xid=rust['xid'];need(xid not in xids,'Same global replayed');xids.add(xid)
        rcommand=json.loads((folder/'rust-command.json').read_bytes());jcommand=json.loads((folder/'java-command.json').read_bytes());rp,jp=rcommand['pid'],jcommand['pid']
        need(rp!=jp and rust['pid']==rp and java['pid']==jp and java['xid']==xid and java['launcher'] is False and java['report_success_enabled'] is True,'Original participant roles/XID differ')
        need(rcommand['sha256']==binaries[version]['sha256']==sha(Path(rcommand['argv'][0])) and 'test result: ok. 1 passed;' in (folder/'rust-stdout.log').read_text(),'Rust executable/assertions missing')
        branches={rust['branch_id']:(rp,rust['resource'])}
        if mode=='java_failure':need(java['outcome']=='local_rollback' and java['mysql_error']==1062 and java['normal_undo']==0 and 'branch_id' not in java,'Java failed local transaction registered a branch')
        else:
            need(java['outcome']=='committed' and java['branch_id']!=rust['branch_id'],'Independent original Java branch absent');branches[java['branch_id']]=(jp,java['resource'])
        need((java['resource']==rust['resource'])==(shape=='shared'),'Physical resource topology differs')
        held=(out/(label+'-held.stdout')).read_text().splitlines();actual_branches=[r.split('\t') for r in held if len(r.split('\t'))==4];locks=[r.split('\t') for r in held if len(r.split('\t'))==5]
        need({int(r[1]):r for r in actual_branches}=={b:[xid,str(b),resource,str(statuses['PhaseOne_Done'])] for b,(_,resource) in branches.items()},'Original TC did not hold both same-XID branches')
        need(len(locks)==(2 if shape=='separate' and mode!='java_failure' else 1) and all(r[0]==xid and int(r[1]) in branches and r[2]==branches[int(r[1])][1] and r[3:]==['same_global_records','1'] for r in locks),'Original same-global lock ownership differs')
        expected_held=['31' if shape=='shared' and mode!='java_failure' else '11','120' if shape=='separate' and mode!='java_failure' else '100'];need(held[-2:]==expected_held,'Both local commits not independently visible')
        for actor,branch,before,after in [('rust',rust['branch_id'],10,11),*([('java',java['branch_id'],11 if shape=='shared' else 100,31 if shape=='shared' else 120)] if mode!='java_failure' else [])]:
            path=folder/(actor+'.undo.json');graph=json.loads(path.read_bytes());need(graph['xid']==xid and graph['branchId']==branch,'Original Undo identity differs')
            logs=graph['sqlUndoLogs'][1];need(len(logs)==1 and logs[0]['sqlType']=='UPDATE' and logs[0]['tableName']=='same_global_records','Original Undo operation differs')
            for image,value in [('beforeImage',before),('afterImage',after)]:
                rows=logs[0][image]['rows'][1];need(len(rows)==1,'Original Undo row count differs');fields={f['name']:f for f in rows[0]['fields'][1]}
                need(set(fields)=={'id','v'} and fields['id']['value']==1 and fields['v']['value']==value and all(f['type']==4 for f in fields.values()),'Original Undo before/after differs')
            need([r for r in oracle['cases'] if r['path']==label+'/'+actor+'.undo.json']==[dict(path=label+'/'+actor+'.undo.json',xid=xid,branch_id=branch,logs=1)],'Original Java parser did not read participant Undo');undo_count+=1
        raw=(out/(label+'-rust-undo.stdout')).read_text().strip().split('\t');need(bytes.fromhex(raw[0])==(folder/'rust.undo.json').read_bytes() and raw[1].lower()==rust['checksum']==sha(folder/'rust.undo.json') and raw[2:]==['1','1'],'Independent Rust atomic SHA/witness differs')
        if mode!='java_failure':need(bytes.fromhex((out/(label+'-java-undo.stdout')).read_text().strip())==(folder/'java.undo.json').read_bytes(),'Independent Java Normal Undo differs')
        terminal=(out/(label+'-rust-terminal.stdout')).read_text().strip().split('\t');need(terminal==(['1','0','1','1'] if mode=='commit' else ['2','1','0','1'])+[rust['checksum'].upper()],'Original Rust durable terminal differs')
        expected_final=expected_held if mode=='commit' else ['10','100'];need(observation['final']==expected_final==(out/(label+'-final.stdout')).read_text().splitlines(),'Same-global final values differ')
        cleanup=[c for c in json.loads((out/'commands.json').read_bytes()) if c['label'].startswith(label+'-cleanup-')]
        need(cleanup and (out/(cleanup[-1]['label']+'.stdout')).read_bytes().strip()==b'0\t0\t0\t0\t0','Original TC/Normal Undo cleanup incomplete')
        events=json.loads((folder/'proxy-events.json').read_bytes());owners={e['connection']:e for e in events if e['event']=='connected'}
        need(owners and all(e.get('client_pid') in [rp,jp] and e.get('owner_api')=='GetExtendedTcpTable/TCP_TABLE_OWNER_PID_ALL' for e in owners.values()),'Original TCP actor ownership differs')
        frames=[]
        for event in events:
            if event['event']!='wire':continue
            if event['payload_type']==111:
                frame=bytes.fromhex(event['frame_hex']);head=int.from_bytes(frame[7:9],'big');need(frame[:3]==b'\xda\xda\x01' and int.from_bytes(frame[3:7],'big')==len(frame) and hashlib.sha256(frame).hexdigest()==event['sha256'] and event['direction']=='tc-to-sdk' and event['kind']==2,'Original retention frame malformed')
                reader=decoder.Reader(frame[head+2:]);need(reader.integer(1)==0 and reader.string() in [rust['resource'],java['resource']] and reader.integer(2,True)==7,'Original retention identity differs');reader.end();continue
            value=decoder.decode(event);value['pid']=owners[value['connection']]['client_pid'];value['direction']=event['direction'];frames.append(value)
        begins=[f for f in frames if f['code']==1];ends=[f for f in frames if f['code'] in [7,9]]
        need(len(begins)==len(ends)==1 and begins[0]['pid']==ends[0]['pid']==rp and ends[0]['xid']==xid and ends[0]['code']==(7 if mode=='commit' else 9),'Another Launcher/global decision was sent')
        begin_replies=[f for f in frames if f['code']==2 and (f['connection'],f['id'])==(begins[0]['connection'],begins[0]['id'])]
        need(len(begin_replies)==1 and begin_replies[0]['result']==1 and begin_replies[0]['xid']==xid and begins[0]['direction']==ends[0]['direction']=='sdk-to-tc','Original Begin receipt/XID differs')
        need(not any(f['pid']==jp and f['code'] in [101,1,7,9] for f in frames),'Java participant acquired Launcher role')
        registrations=[f for f in frames if f['code']==11];need(len(registrations)==len(branches),'Business branch replay/missing registration')
        found=set()
        for request in registrations:
            replies=[f for f in frames if f['code']==12 and (f['connection'],f['id'])==(request['connection'],request['id'])];need(len(replies)==1 and replies[0]['result']==1,'Original branch receipt missing');branch=replies[0]['branch_id'];found.add(branch)
            need(branch in branches and (request['pid'],request['resource'])==branches[branch] and request['xid']==xid and request['lock_key']=='same_global_records:1','Original branch belongs to wrong process/global')
        need(found==set(branches),'Original branch receipt set differs')
        reports=[f for f in frames if f['code']==13]
        # 固定原 ConnectionProxy#report 不设置 resourceId；Java 的原身份由登记与 TC 行关联。
        need(len(reports)==len(branches) and {f['branch_id'] for f in reports}==set(branches) and all(f['xid']==xid and f['status']==statuses['PhaseOne_Done'] and f['pid']==branches[f['branch_id']][0] and f['resource']==('' if f['pid']==jp else rust['resource']) and f['direction']=='sdk-to-tc' for f in reports),'Original participant reports differ')
        for report in reports:
            acknowledgements=[f for f in frames if f['code']==14 and (f['connection'],f['id'])==(report['connection'],report['id'])]
            need(len(acknowledgements)==1 and acknowledgements[0]['result']==1,'Original report success acknowledgement absent')
        success={};requests=[f for f in frames if f['code'] in [3,5]]
        for request in requests:
            branch=request['branch_id'];need(branch in branches and request['xid']==xid and (request['pid'],request['resource'])==branches[branch] and request['code']==(3 if mode=='commit' else 5) and request['direction']=='tc-to-sdk','Original callback routed to wrong participant/direction')
            replies=[f for f in frames if f['code']==request['code']+1 and (f['connection'],f['id'])==(request['connection'],request['id'])];need(len(replies)==1 and replies[0]['xid']==xid and replies[0]['branch_id']==branch,'Original callback reply not paired')
            if replies[0]['result']==1 and replies[0]['status']==statuses['PhaseTwo_Committed' if mode=='commit' else 'PhaseTwo_Rollbacked']:success.setdefault(branch,replies[0]['sequence'])
        need(set(success)==set(branches),'One participant did not finish original callback')
        if mode!='commit' and mode!='java_failure' and shape=='shared':need(success[java['branch_id']]<success[rust['branch_id']],'Same-row reverse compensation order differs')
        boundary=json.loads((folder/'final-boundary.json').read_bytes());errors=[e for e in events if e['event']=='stream_error'];need(all(e['sequence']>boundary['sequence'] and e['pending_bytes']==0 and e['error_type']=='ConnectionResetError' and e['winerror']==10054 for e in errors),'Unattributed/truncated participant reset')
        proxy=json.loads((folder/'proxy-result.json').read_bytes());need(not proxy['field_translation'] and not proxy['fault_injection'] and len(proxy['errors'])==len(errors),'Same-global recorder altered wire')
        java_log=(folder/'java-class-load.log').read_text(encoding='utf-8').splitlines()
        classes=Path(jcommand['argv'][jcommand['argv'].index('-cp')+1].split(os.pathsep)[0])
        for symbol,origin in [('org.apache.seata.rm.datasource.ConnectionProxy','seata-rm-datasource-2.8.0-SNAPSHOT.jar'),('org.apache.seata.core.context.RootContext','seata-core-2.8.0-SNAPSHOT.jar'),('com.mysql.cj.jdbc.MysqlDataSource','mysql-connector-java-8.0.27.jar'),('io.seatarust.compat.mysql.JavaAtWriterAdmission',classes.as_posix()),('JavaHttpGlobalParticipant',classes.as_posix())]:
            need(any(' '+symbol+' source: ' in line and origin in line.replace('file:/D:','D:') for line in java_log),'Original Java participant class origin absent: '+symbol)
        for compiled in (out/'classes').rglob('*.class'):need(sha(compiled)==sha(classes/compiled.relative_to(out/'classes')),'Executed Java participant class changed')
    verify_http(out,observations)
    need(len(oracle['cases'])==undo_count,'Unexpected participant parser scope')
    print(('JAVA_RUST_HTTP_GLOBAL_VERIFIED' if source_current else 'JAVA_RUST_HTTP_GLOBAL_HISTORICAL_AUDIT')+' globals='+str(len(xids))+' branches='+str(undo_count)+' '+sha(out/'catalog.json'))


def verify_http(out,observations):
    for row in observations:
        label='-'.join(row[k] for k in ['version','shape','mode']);folder=out/label;mode=row['mode'];xid=row['rust']['xid'];rp=row['rust']['pid'];jp=row['java']['pid']
        config=json.loads((folder/'java-config.json').read_bytes());need('xid' not in config and 'rust_branch_id' not in config,'Java received identity outside HTTP')
        java=json.loads((folder/'java-phase.json').read_bytes());need(java['identity_source']=='original_http_interceptor' and java['context_before'] is None and java['context_after'] is None,'Original HTTP context binding/cleanup differs')
        need(not (folder/'java-handler-error.json').exists() and not (folder/'java-cleanup-error.json').exists(),'Original HTTP business/cleanup failed')
        raw=(folder/'http-original-request.http').read_bytes();need(raw==(folder/'rust-http-request.http').read_bytes(),'HTTP request translated')
        head,body=raw.split(b'\r\n\r\n',1);need(head.startswith(b'POST /participant HTTP/1.1\r\n') and body==b'','Original business HTTP request differs')
        identities=[line.split(b':',1)[1].removeprefix(b' ') for line in head.split(b'\r\n')[1:] if line.split(b':',1)[0].lower()==b'tx_xid']
        need(identities==[xid.encode()] and b'stale-must-not-be-used' not in raw,'HTTP identity differs from original Begin')
        response=(folder/'http-original-response.http').read_bytes();head,body=response.split(b'\r\n\r\n',1)
        need(head.startswith(b'HTTP/1.1 409 Conflict' if mode=='java_failure' else b'HTTP/1.1 200 OK') and body==(folder/'java-phase.json').read_bytes(),'Original completed HTTP response differs')
        result=json.loads((folder/'http-result.json').read_bytes());need(result==dict(connections=1,field_translation=False,lose_response=mode=='response_lost',errors=[]),'HTTP request retried or recorder failed')
        events=json.loads((folder/'http-events.json').read_bytes());need([e['event'] for e in events]==['connected','request_forwarded','response_received','response_released'],'HTTP original response lifecycle differs')
        need([e['sequence'] for e in events]==[1,2,3,4] and [e['monotonic_ns'] for e in events]==sorted(e['monotonic_ns'] for e in events),'HTTP event ordering differs')
        axum=json.loads((out/'result.json').read_bytes()).get('axum',False)
        server_pid=json.loads((folder/'axum-command.json').read_bytes())['pid'] if axum else jp
        need(events[0]['client_pid']==rp and events[0]['server_pid']==server_pid and events[0]['proxy_pid'] not in [rp,jp,server_pid] and events[0]['owner_api']=='GetExtendedTcpTable/TCP_TABLE_OWNER_PID_ALL','HTTP actual actor ownership differs')
        need(events[1]['bytes']==len(raw) and events[1]['sha256']==hashlib.sha256(raw).hexdigest() and events[2]['bytes']==len(response) and events[2]['sha256']==hashlib.sha256(response).hexdigest(),'HTTP original bytes/SHA differ')
        boundary=json.loads((folder/'held-boundary.json').read_bytes());need(events[2]['sequence']<=boundary['http_sequence']<events[3]['sequence'],'HTTP response escaped independent held-state observation')
        observed=json.loads((folder/'http-observation.json').read_bytes());need(observed==dict(xid=xid,pid=rp,outcome='unknown' if mode=='response_lost' else 'received',end_operation='commit' if mode=='commit' else 'rollback',requests=1),'HTTP unknown outcome/global decision differs')
        delivered=(folder/'rust-http-response.http').read_bytes()
        need(delivered==(b'' if mode=='response_lost' else response) and events[3]['delivered_bytes']==len(delivered) and events[3]['fault']==('lose_completed_response' if mode=='response_lost' else None),'Original HTTP response loss differs')
        if axum:verify_axum(out,folder,row)
        commands=json.loads((out/'commands.json').read_bytes())
        for name in ['TransactionPropagationInterceptor','HandlerInterceptorAdapter','XidResource']:
            relative='extensions/rpc/seata-http/src/main/java/org/apache/seata/integration/http/'+name+'.java'
            need(any(c['label']=='original-'+name and c['argv'][-1]==reg.PIN+':'+relative for c in commands),'Pinned original HTTP source missing')
        classes=Path(json.loads((folder/'java-command.json').read_bytes())['argv'][-3].split(os.pathsep)[0])
        load=(folder/'java-class-load.log').read_text(encoding='utf-8').splitlines()
        for symbol in ['org.apache.seata.integration.http.TransactionPropagationInterceptor','org.apache.seata.integration.http.XidResource']:
            need(any(' '+symbol+' source: ' in line and classes.as_posix() in line.replace('file:/D:','D:') for line in load),'Original HTTP interceptor class origin absent')


def verify_axum(out,folder,row):
    load=lambda p:json.loads(p.read_bytes())
    command=load(folder/'axum-command.json');pid=command['pid'];xid=row['rust']['xid']
    ready=load(folder/'axum-ready.json');java_ready=load(folder/'java-http-ready.json');request=load(folder/'axum-request.json')
    need(pid not in [row['rust']['pid'],row['java']['pid']] and ready['pid']==pid and ready['context'] is None,'Axum native owner/start context differs')
    need(command['argv'][1:]==['owned_axum_java_relay','--ignored','--exact','--nocapture'],'Axum executed test differs')
    binaries=load(out/'axum-binaries.json');binary=binaries[row['version']]
    need(command['argv'][0]==binary['path'] and command['sha256']==sha(Path(binary['path']))==binary['sha256'],'Axum native artifact differs')
    need(request['pid']==pid and request['xid']==xid and request['role']=='Participant' and not request['deadline_known'] and request['requests']==request['outbound_xid_values']==1,'Axum role/header ownership differs')
    tcp=load(folder/'axum-native-tcp.json');front=[r for r in tcp['axum'] if r['LocalPort']==ready['port'] and r['State']==5]
    back=[r for r in tcp['axum'] if r['LocalPort']==request['upstream_local_port'] and r['RemotePort']==java_ready['port'] and r['State']==5]
    java=[r for r in tcp['java'] if r['LocalPort']==java_ready['port'] and r['RemotePort']==request['upstream_local_port'] and r['State']==5]
    need(len(front)==len(back)==len(java)==1 and back[0]['OwningProcess']==front[0]['OwningProcess']==pid and java[0]['OwningProcess']==row['java']['pid'],'Original Axum/Java kernel sockets differ')
    need(all(r['LocalAddress']==r['RemoteAddress']=='127.0.0.1' for r in front+back+java),'Axum fixture socket route differs')
    forwarded=(folder/'axum-java-request.http').read_bytes();head,body=forwarded.split(b'\r\n\r\n',1)
    identities=[line.split(b':',1)[1].removeprefix(b' ') for line in head.split(b'\r\n')[1:] if line.split(b':',1)[0].lower()==b'tx_xid']
    need(head.startswith(b'POST /participant HTTP/1.1\r\n') and body==b'' and identities==[xid.encode()] and b'stale:' not in forwarded,'Typed Axum forwarding changed original identity')
    response=(folder/'axum-java-response.http').read_bytes();need(response.split(b'\r\n\r\n',1)[1]==(folder/'java-phase.json').read_bytes(),'Axum did not forward original Java business body')
    outer=load(folder/'axum-outer.json');stopped=load(folder/'axum-stopped.json')
    need(outer==dict(pid=pid,before=None,after=None) and stopped==dict(pid=pid,requests=1,context=None),'Axum request/stop context leaked')
    need(b'test result: ok. 1 passed; 0 failed;' in (folder/'axum-stdout.log').read_bytes(),'Axum original native process did not pass')
    need((folder/'axum-forward-release').read_bytes()==b'original front/back sockets observed','Axum forwarding bypassed kernel barrier')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('--partial',action='store_true');parser.add_argument('--historical',action='store_true');args=parser.parse_args();verify(args.packet.resolve(),not args.partial,not args.historical)
