"""Independent identity, original wire, storage and lifetime audit for TCC load."""
import argparse
import collections
import hashlib
import json
import re
from pathlib import Path
import struct
import zipfile
from datetime import datetime
from verify_tcc_host import need, sha, journal, wire
from tcc_binding_runtime import ROOT, IMAGE
from linux_tcc_host import UBUNTU, JRE
from native_rm_host_recovery import reg
from verify_linux_tcc_security import USERS, COMMON, NAMES


def load(path):
    return json.loads(path.read_bytes())


def lines(path):
    with path.open('rb') as stream:
        for raw in stream:
            need(raw.endswith(b'\n'), 'Load JSONL truncated')
            yield json.loads(raw)


def text_rows(path):
    return [row.split('\t') for row in path.read_text(encoding='utf-8').splitlines()]


def permissions(out,version,commands):
    permitted_failures=set()
    for user in USERS:
        probes=load(out/'privileges'/(version+'-'+user+'-probes.json'))
        need(len(probes)==27 and {r['name'] for r in probes}==NAMES,'Load role permission matrix differs')
        allowed=COMMON|({'context_insert'} if user==USERS[0] else {'fence_status'})
        for row in probes:
            label='privilege-'+version+'-'+user+'-'+row['name'];actual=commands[label];permit=row['name'] in allowed
            need(row['allowed'] is permit and (row['exit_code']==0) is permit and actual['exit_code']==row['exit_code'] and actual['argv'][-1]==row['statement'] and '-u'+user in actual['argv'] and '--ssl-mode=VERIFY_IDENTITY' in actual['argv'] and 'MYSQL_PWD=['+user+'-password]' in actual['argv'],'Load actual role permission differs')
            need((out/(label+'.stdout')).read_text()==row['stdout'] and (out/(label+'.stderr')).read_text()==row['stderr'],'Load permission output differs')
            if not permit:
                need(re.search(r'ERROR (1044|1142|1143|1227|1370)\b',row['stderr']),'Load refusal not authoritative');permitted_failures.add(label)
    cross=load(out/'privileges'/(version+'-credential-isolation.json'))
    need(len(cross)==2 and {r['source'] for r in cross}=={'tcc_rm_one','tcc_rm_two'},'Load credential isolation missing')
    for row in cross:
        label='credential-cross-'+version+'-'+row['source'];actual=commands[label]
        need(row['target']=='tcc_tls_writer' and row['exit_code']!=0 and actual['exit_code']==row['exit_code'] and 'ERROR 1045' in row['stderr'] and 'MYSQL_PWD=['+row['source']+'-password]' in actual['argv'] and '-utcc_tls_writer' in actual['argv'],'Load cross-role authentication not refused');permitted_failures.add(label)
    sessions=text_rows(out/'load-role-tls-sessions.stdout')
    need({r[1] for r in sessions}=={'tcc_tls_writer','tcc_rm_one'} and all(r[2]=='TLSv1.3' and r[3] not in ['','NULL'] for r in sessions),'Load actual database TLS principals differ')
    need((out/'load-role-sessions-closed.stdout').read_bytes()==b'','Load database sessions not closed')
    tc=text_rows(out/'load-tc-tls-sessions.stdout');need(tc and all(r[1]=='tcc_tc' and r[2]=='TLSv1.3' and r[3] not in ['','NULL'] for r in tc),'Load original JDBC TLS sessions missing')
    return permitted_failures


def physical(out, ledger):
    case=out/'case'
    identity=(out/'final-database-identity.stdout').read_text().strip().split('\t')
    need(len(identity)==4 and identity[1:]==['admission','REPEATABLE-READ','1'], 'Load database identity/isolation differs')
    uuid=identity[0].encode()
    branches={}
    expected_business={}
    for record in ledger:
        for index,b in enumerate(record['branches']):
            key=(record['xid'],int(b['branch_id']))
            need(key not in branches, 'Load branch identity duplicated')
            need(b['id']==record['sequence']*2+index+1 and b['resource']=='tcc-load-'+('immediate' if record['immediate'] else 'delayed')+'-'+('static' if index==0 else 'reporting'), 'Load action/primary key differs')
            need(json.loads(b['registration_data'])==dict(actionContext=dict(useTCCFence=True,id=b['id'],amount=7)), 'Load original parameters differ')
            branches[key]=(record,b,index)
            if not record['rollback']:expected_business[b['id']]=14 if index==0 else 18
    need(dict((int(k),int(v)) for k,v in text_rows(out/'final-business.stdout'))==expected_business, 'Load final business differs')
    seen=set()
    for xid,branch,resource,status,app in text_rows(out/'final-fence.stdout'):
        key=(bytes.fromhex(xid).decode(),int(branch));need(key in branches and key not in seen,'Load Fence identity differs');seen.add(key)
        record,b,index=branches[key]
        need(bytes.fromhex(resource).decode()==b['resource'] and bytes.fromhex(app).decode()==b['registration_data'] and int(status)==(3 if record['rollback'] else 2), 'Load Fence terminal/original parameters differ')
    need(seen==set(branches), 'Load Fence missing')
    contexts=collections.defaultdict(list)
    for xid,branch,revision,resource,registration,application,checksum in text_rows(out/'final-context.stdout'):
        key=(bytes.fromhex(xid).decode(),int(branch));need(key in branches,'Load context has no branch')
        record,b,index=branches[key];revision=int(revision)
        original=bytes.fromhex(registration);app=bytes.fromhex(application);resource=bytes.fromhex(resource)
        need(index==1 and resource.decode()==b['resource'] and original.decode()==b['registration_data'], 'Load context original identity differs')
        digest=hashlib.sha256(b'seata-rs-tcc-context-v1')
        for item in [key[0].encode(),resource,original,app,uuid]:digest.update(struct.pack('>Q',len(item)));digest.update(item)
        digest.update(struct.pack('>qH',key[1],revision))
        need(digest.hexdigest()==checksum.lower(), 'Load context checksum differs')
        need(revision==len(contexts[key]), 'Load context revisions differ')
        value=json.loads(app,parse_float=str)['actionContext']
        if revision==0:need(app==original,'Load base context differs')
        else:
            expected=dict(useTCCFence=True,id=b['id'],amount=9,precise='1.23000000000000000000000000001',array='[1,2]',object='{"a":1,"precise":1.23000000000000000000000000001}')
            if revision==2:expected['final']=9
            need(value==expected,'Load reported precise context differs')
        contexts[key].append(app.decode())
    expected_contexts={key for key,(_,_,index) in branches.items() if index==1}
    need(set(contexts)==expected_contexts and all(len(contexts[key])==(3 if branches[key][0]['immediate'] else 2) for key in contexts), 'Load report policy history differs')
    need((out/'final-tc.stdout').read_text().strip()=='0\t0\t0','Load original TC still pending')
    records=journal((case/'host/host.log').read_bytes());states=collections.defaultdict(list)
    for row in records:
        key=(row['xid'],row['branch_id']);need(key in branches,'Load journal branch differs')
        record,b,_=branches[key]
        need(row['branch_type']==1 and row['resource']==b['resource'] and row['data']==b['registration_data'] and row['kind']==(5 if record['rollback'] else 3), 'Load journal original callback differs')
        states[key].append(row['state'])
    need(set(states)==set(branches) and all(value==[1,3] for value in states.values()),'Load durable Pending/Completed differs')
    need((case/'producer/producer.log').read_bytes()==b'SRMJNL01','Load producer processed callbacks')
    stopped=load(case/'host/host-stopped.json')
    need(stopped==dict(pid=1,shutdown_completed=True,replayed_completed_branches=len(branches),replay_bytes_unchanged=True),'Load actual journal replay missing')
    need((case/'host/replay-ledger.jsonl').read_bytes()==(case/'producer/transactions.jsonl').read_bytes(),'Load replay ledger differs')
    return branches,contexts


def native(out,ledger,branches,contexts):
    public=out/'tc-certificates';peer=sha(public/'client.der');ready=load(out/'case/tc-tls-ready.json')
    need(ready['tls']=='TLS1.3' and ready['client_auth_required'] is True and ready['backend']=='127.0.0.1:8091' and ready['root_sha256']==sha(public/'root.der') and ready['server_sha256']==sha(public/'server.der') and set(ready['client_pins'])=={peer,sha(public/'renewed-client.der')},'Load TC listener identity differs')
    connected={};closed={};totals=collections.Counter();frames=[];previous=0;last=None
    for event in lines(out/'case/native-events.jsonl'):
        need(event['sequence']==previous+1,'Load TLS event sequence differs');previous=event['sequence'];last=event
        number=event.get('connection')
        if event['event']=='connected':
            need(number not in connected and event['peer_sha256']==peer and event['tls']=='TLS1.3' and event['cipher'].startswith('TLS13_'),'Load accepted peer differs');connected[number]=event
        elif event['event']=='wire':
            need(number in connected and number not in closed,'Load frame outside accepted lifetime')
            decoded=wire.decode(event);raw=decoded.pop('frame')
            if decoded['code'] in [101,103]:
                reader=wire.Reader(raw[int.from_bytes(raw[7:9],'big')+2:]);decoded['registration_identity']=[reader.string() for _ in range(4)]
            decoded['direction']=event['direction'];frames.append(decoded)
            totals[number,event['direction']]+=len(bytes.fromhex(event['frame_hex']))
        elif event['event']=='closed':
            need(number in connected and number not in closed and event['upstream_bytes']==totals[number,'sdk-to-tc'] and event['downstream_bytes']==totals[number,'tc-to-sdk'],'Load TLS byte accounting differs');closed[number]=event
        elif event['event']=='stopped':pass
        else:raise ValueError('Unexpected load TLS rejection/event')
    need(last and last['event']=='stopped' and last['active_handlers']==0 and set(connected)==set(closed),'Load TLS handlers did not drain')
    requests={};responses={};maintenance=[]
    for row in frames:
        if row['code'] is None:continue
        if row['code']==111:
            need(row['kind']==2 and row['direction']=='tc-to-sdk' and row['branch_type']==0 and row['save_days']==7,'Load one-way maintenance envelope differs')
            maintenance.append(row);continue
        need(row['kind'] in [0,1],'Load synchronous message kind differs')
        key=(row['connection'],row['id'],row['direction'])
        target=requests if row['kind']==0 else responses
        need(key not in target,'Load native request/response identity duplicated');target[key]=row
    def response(row):
        key=(row['connection'],row['id'],'tc-to-sdk' if row['direction']=='sdk-to-tc' else 'sdk-to-tc')
        need(key in responses,'Load original response missing');reply=responses[key]
        need(reply['code']==row['code']+1 and reply['sequence']>row['sequence'] and reply.get('result',1)==1 and reply.get('error',0)==0 and reply.get('identified',True),'Load original response failed');return reply
    for row in requests.values():response(row)
    need(len(requests)==len(responses),'Load unmatched native response')
    outgoing=[r for r in requests.values() if r['direction']=='sdk-to-tc']
    rm=collections.defaultdict(set)
    for r in outgoing:
        if r['code']==103:rm[r['connection']].add(r['resource'])
    hosts=[number for number,names in rm.items() if len(names)==4]
    need(len(hosts)==1 and len(rm)==len(ledger)+1,'Load sustained callback owner/producer registrations differ');host=hosts[0]
    names={'tcc-load-'+policy+'-'+kind for policy in ['delayed','immediate'] for kind in ['static','reporting']}
    need(rm[host]==names and all(len(value)==2 for number,value in rm.items() if number!=host),'Load action advertisements differ')
    need(all(r['connection'] in rm and r['resource'] in names for r in maintenance),'Load maintenance did not target an authenticated RM resource')
    if load(out/'result.json')['requested_seconds']>=3600:
        need(len(maintenance)==4 and {r['resource'] for r in maintenance}==names,'Load original TC maintenance coverage missing')
    identity=load(out/'case/client.json')['identity']
    for r in outgoing:
        if r['code'] in [101,103]:need(r['registration_identity']==[identity['version'],identity['application_id'],identity['transaction_service_group'],'' if r['connection']==host else 'rm-public-fixture'],'Load original RM/TM registration identity differs')
    tm={r['connection'] for r in outgoing if r['code']==101}
    need(tm and not tm.intersection(rm) and set(connected)==tm|set(rm),'Load TM/RM TLS channels differ')
    begins={response(r)['xid']:r for r in outgoing if r['code']==1}
    need(set(begins)=={r['xid'] for r in ledger} and len([r for r in outgoing if r['code']==1])==len(ledger),'Load Begin replay/missing')
    registers={response(r)['branch_id']:r for r in outgoing if r['code']==11}
    need(len(registers)==len(branches) and len([r for r in outgoing if r['code']==11])==len(branches),'Load branch registration replay/missing')
    ends=collections.defaultdict(list);reports=collections.defaultdict(list);callbacks=collections.defaultdict(list)
    for r in outgoing:
        if r['code'] in [7,9]:ends[r['xid']].append(r)
        if r['code']==13:reports[r['xid'],r['branch_id']].append(r)
    for r in requests.values():
        if r['direction']=='tc-to-sdk':
            need(r['code'] in [3,5] and r['connection']==host,'Load callback escaped sustained host');callbacks[r['xid'],r['branch_id']].append(r)
    need(set(ends)==set(begins) and set(callbacks)==set(branches) and set(reports)==set(contexts),'Load End/report/callback coverage differs')
    for record in ledger:
        xid=record['xid'];begin=begins[xid]
        need(begin['name']=='tcc-load-'+str(record['sequence']) and begin['timeout']==120000 and begin['connection'] in tm,'Load original Begin parameters differ')
        need(len(ends[xid])==1 and ends[xid][0]['code']==(9 if record['rollback'] else 7),'Load End replay/direction differs');end=ends[xid][0]
        for b in record['branches']:
            key=(xid,int(b['branch_id']));r=registers[key[1]]
            need(r['xid']==xid and r['branch_type']==1 and r['resource']==b['resource'] and r['application_data']==b['registration_data'] and r['lock_key']=='' and r['connection']!=host and begin['sequence']<r['sequence']<end['sequence'],'Load original branch receipt differs')
            need(closed[r['connection']]['sequence']<end['sequence'],'Load producer native channel remained open at global End')
            history=contexts.get(key,[b['registration_data']])
            for revision,report in enumerate(reports[key],1):
                need(report['application_data']==history[revision] and report['branch_type']==1 and report['status']==1 and r['sequence']<report['sequence']<end['sequence'],'Load report bytes/order differ')
            need(len(reports[key])==len(history)-1,'Load report count differs')
            for callback in callbacks[key]:
                reply=response(callback)
                need(callback['resource']==b['resource'] and callback['application_data']==history[-1] and callback['branch_type']==1 and callback['code']==(5 if record['rollback'] else 3) and callback['sequence']>end['sequence'] and reply['xid']==xid and reply['branch_id']==key[1] and reply['status']==(8 if record['rollback'] else 5),'Load callback latest parameters/terminal differs')
    summary=dict(native_frames=len(frames),tc_tls_connections=len(connected),context_reports=sum(map(len,reports.values())))
    if maintenance:summary['maintenance_messages']=len(maintenance)
    return summary


def verify(out,smoke=False):
    out=Path(out).resolve();catalog=load(out/'catalog.json');paths={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'}
    need(len(catalog)==len(paths) and {r['path'] for r in catalog}==paths,'Load catalog coverage differs')
    for row in catalog:
        path=(out/row['path']).resolve();need(path.is_relative_to(out) and sha(path)==row['sha256'],'Load evidence digest differs')
    sources=load(out/'source-inputs.json')
    required={p.relative_to(ROOT).as_posix() for folder in ['crates','examples/mysql_rm_host','third_party'] for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix in ['.rs','.toml','.sql']}|{'Cargo.toml','Cargo.lock','tools/formal-source-junit/linux_tcc_load.py','docs/phase-4/mysql-rm-host-tcc-sustained-load-contract.md'}
    need(required<={r['path'] for r in sources} and all((ROOT/r['path']).resolve().is_relative_to(ROOT.resolve()) for r in sources),'Load source coverage incomplete')
    with zipfile.ZipFile(out/'source-inputs.zip') as archive:
        need(len(sources)==len({r['path'] for r in sources}) and set(archive.namelist())=={r['path'] for r in sources},'Load source inventory differs')
        for row in sources:need(hashlib.sha256(archive.read(row['path'])).hexdigest()==row['sha256']==sha(ROOT/row['path']),'Load runtime source differs')
    result=load(out/'result.json');need(result['status']=='TCC_SUSTAINED_RUNTIME_COMPLETE' and result['version'] in ['199','185'] and all(result[key] is False for key in ['whole_plan_complete','full_host_gate','full_security_gate']),'Load scope differs')
    completed=result['completed'];seconds=result['requested_seconds'];need(type(seconds) is int and 1<=seconds<=7200,'Load requested duration invalid')
    need(completed['requested_seconds']==seconds and completed['duration_ms']>=seconds*1000 and result['wall_seconds']>=completed['duration_ms']/1000 and completed['producer_journal_bytes']==8,'Load actual duration differs')
    if not smoke:need(seconds>=3600 and completed['globals']>=500,'Short smoke cannot qualify as sustained load')
    ledger=list(lines(out/'case/producer/transactions.jsonl'));count=len(ledger)
    need(0<count==completed['globals']==completed['rounds']*4<=completed['maximum_globals']<=20000 and sorted(r['sequence'] for r in ledger)==list(range(count)) and len({r['xid'] for r in ledger})==count,'Load transaction ledger differs')
    for r in ledger:
        need(r['round']==r['sequence']//4 and r['worker']==r['sequence']%4 and r['immediate']==(r['worker']%2==1) and r['rollback']==(r['worker']>=2) and r['producer_rm_closed'] is True and len(r['branches'])==2 and 0<r['elapsed_ms']<=completed['duration_ms'],'Load four-worker policies/lifetimes differ')
    branches,contexts=physical(out,ledger);wire_totals=native(out,ledger,branches,contexts)
    rounds=list(lines(out/'case/rounds.jsonl'));need(len(rounds)==completed['rounds'],'Load independent rounds missing')
    by_sequence={r['sequence']:r for r in ledger}
    commands=list(lines(out/'commands.jsonl'));need(len(commands)==len({r['label'] for r in commands}),'Load command label duplicated');commands={r['label']:r for r in commands}
    refusals=permissions(out,result['version'],commands)
    need(all(r['exit_code']==0 for label,r in commands.items() if label not in refusals and not label.startswith('cleanup-missing-')),'Load unexpected command failure')
    for index,round_ in enumerate(rounds):
        request=round_['request'];prepared=request['globals'];need(request['round']==index and {r['sequence'] for r in prepared}==set(range(index*4,index*4+4)),'Load four concurrent originals missing')
        for r in prepared:
            need(all(r[key]==by_sequence[r['sequence']][key] for key in r),'Load phase-one receipt differs')
        rows=[r.split('\t') for r in round_['stdout'].splitlines()]
        need(round_['stdout']==(out/('round-'+str(index)+'.stdout')).read_text() and round_['sql']==commands['round-'+str(index)]['argv'][-1] and len(rows)==28,'Load independent SQL witness differs')
        xids={r['xid'] for r in prepared};need({bytes.fromhex(xid).decode() for xid,status in rows[:4]}==xids and all(status=='1' for xid,status in rows[:4]),'Load four globals were not active together')
        seen=set()
        for xid,branch,kind,resource,app in rows[4:12]:
            key=(bytes.fromhex(xid).decode(),int(branch));need(key in branches and key[0] in xids and key not in seen,'Load concurrent branch differs');seen.add(key);_,b,_=branches[key]
            need(kind=='TCC' and bytes.fromhex(resource).decode()==b['resource'] and bytes.fromhex(app).decode()==contexts.get(key,[b['registration_data']])[-1],'Load concurrent TC parameters differ')
        need({(bytes.fromhex(xid).decode(),int(branch)) for xid,branch,status in rows[12:20]}==seen and all(status=='1' for xid,branch,status in rows[12:20]),'Load all eight Try Fences not committed together')
        need({int(k):int(v) for k,v in rows[20:]}=={b['id']:7 for r in prepared for b in r['branches']},'Load concurrent business witness differs')
    samples=list(lines(out/'case/samples.jsonl'));need(samples and (smoke or len(samples)>=350),'Load periodic samples missing')
    previous=-1;previous_bytes=0
    for sample in samples:
        need(sample['elapsed_seconds']>previous and sample['elapsed_seconds']-previous<30 and sample['host_journal_bytes']>=previous_bytes,'Load sample continuity/growth differs');previous=sample['elapsed_seconds'];previous_bytes=sample['host_journal_bytes']
        need(set(sample['probes'])=={'metrics','readyz'},'Load readiness/metrics probe missing')
        for endpoint,proof in sample['probes'].items():
            raw=out/(proof['label']+'.stdout');need(proof['status']==200 and sha(raw)==proof['sha256'] and raw.read_bytes().startswith(b'HTTP/1.1 200 ') and 'GET /'+endpoint+' ' in commands[proof['label']]['argv'][-1],'Load actual readiness/metrics response differs')
        growth=sample['database_growth'];need(sha(out/(growth['label']+'.stdout'))==growth['sha256'] and len(text_rows(out/(growth['label']+'.stdout')))==4,'Load table growth sample differs')
        if 'stats' in sample:
            label=sample['probes']['metrics']['label'].removesuffix('-metrics').replace('sample-','stats-')
            actual=list(lines(out/(label+'.stdout')))
            need(sample['stats']==actual and len(actual)==5 and len({r['Name'] for r in actual})==5 and all(r['CPUPerc'].endswith('%') and r['MemUsage'] for r in actual),'Load real CPU/memory observations differ')
    need(smoke or previous>=seconds-30,'Load samples stop early')
    original=load(out/'original-java.json');need(original['pin']==reg.PIN and original['jar_sha256']==reg.JAR_SHA and original['test_overlay'] is False,'Load original Java differs')
    db=load(out/'mysql-started.json');need(db['Image']==IMAGE and not db['HostConfig']['PortBindings'],'Load database image/port differs')
    token=db['Config']['Labels'].get('seata.tcc.load.owner');need(bool(re.fullmatch(r'\d{8}_\d{6}_[a-f0-9]{8}',token or '')),'Load owner missing')
    tc=load(out/'tc-started.json');need(tc['Image']==JRE and tc['Config']['Labels'].get('seata.tcc.load.owner')==token,'Load TC image/owner differs')
    jar=next(m for m in tc['Mounts'] if m['Destination']=='/seata-server.jar');driver=next(m for m in tc['Mounts'] if m['Destination']=='/mysql-driver.jar')
    need(not jar['RW'] and not driver['RW'] and sha(Path(jar['Source']))==reg.JAR_SHA and sha(Path(driver['Source']))==original['driver_sha256'],'Load actually mounted original Java artifacts differ')
    version=result['version']
    for role in ['producer','host','tc-tls']:
        state=load(out/'case'/({'producer':'producer-started.json','host':'host-started.json','tc-tls':'tc-tls-running.json'}[role]))
        ended=load(out/'case'/(role+'-ended.json' if role=='tc-tls' else role+'-stopped.json'))
        need(state['Image']==UBUNTU and state['State']['Running'] and state['State']['Pid']>0 and state['Config']['User']=='65532:65532' and state['HostConfig']['ReadonlyRootfs'] and state['HostConfig']['CapDrop']==['ALL'] and 'no-new-privileges' in state['HostConfig']['SecurityOpt'] and state['HostConfig']['NetworkMode']=='container:'+db['Id'],'Load actor sandbox differs')
        need(state['Config']['Labels'].get('seata.tcc.load.owner')==token,'Load actor owner differs')
        need(not ended['State']['Running'] and ended['State']['ExitCode']==0 and ended['Id']==state['Id'],'Load actor lifetime differs')
        lifetime=(datetime.fromisoformat(ended['State']['FinishedAt'].replace('Z','+00:00'))-datetime.fromisoformat(state['State']['StartedAt'].replace('Z','+00:00'))).total_seconds()
        need(lifetime>=seconds,'Load real container lifetime shorter than requested duration')
        artifact=load(out/'artifacts.json')[('sidecar-' if role=='tc-tls' else 'actor-')+version];binary=Path(artifact['path']).read_bytes()
        need(hashlib.sha256(binary).hexdigest()==artifact['sha256'] and binary[:6]==b'\x7fELF\x02\x01' and (b'rustc version '+(b'1.99.0' if version=='199' else b'1.85.0')) in binary,'Load executed GNU artifact/toolchain differs')
        mount=next(m for m in state['Mounts'] if m['Destination']=='/seata-tc-tls');folder=Path(mount['Source'])
        if role!='tc-tls':
            need(not mount['RW'] and {p.name for p in folder.iterdir()}=={'root.der','client.der','client.key.der'} and sha(folder/'client.der')==sha(out/'tc-certificates/client.der'),'Load actor TC credentials differ')
            database_mount=next(m for m in state['Mounts'] if m['Destination']=='/seata-tls');folder=Path(database_mount['Source'])
            need(not database_mount['RW'] and {p.name for p in folder.iterdir()}=={'ca.pem','client.pem','client.key.pem'},'Load actor received extra database key material')
        if role=='host':
            environment=state['Config']['Env'];need('SEATA_MYSQL_PASSWORD=[tcc_rm_one-password]' in environment and not any(r.startswith('SEATA_TCC_WRITER_PASSWORD=') for r in environment),'Load host received writer credential')
    need(bytes(load(out/'case/producer/producer-started.json')['peer_trust_binding'])==(out/'tc-certificates/peer-trust-binding.bin').read_bytes(),'Load producer trust binding differs')
    host=load(out/'case/host.json');need(host['database']['user']=='tcc_rm_one' and host['database']['tls']['mode']=='verify_identity' and host['database']['maximum_connections']==16 and host['journal']==dict(path='/seata-owned-runtime/host.log',max_branches=40000,max_file_bytes=134217728,max_record_bytes=65536,max_leases=64),'Load host TLS/budgets differ')
    units=load(out/'case/gnu-parameter-tests.json');need(len(units)==3 and len({r['test'] for r in units})==3 and all(not r['stopped']['State']['Running'] and r['stopped']['State']['ExitCode']==0 and b'test result: ok. 1 passed;' in (out/('logs-'+r['name']+'.stdout')).read_bytes() for r in units),'Load GNU parameter tests did not execute')
    cleanup=load(out/'cleanup.json');need(len(cleanup)==8 and len({r['name'] for r in cleanup})==8 and all(r['removed'] for r in cleanup),'Load containers not removed')
    for row in cleanup:
        label='cleanup-missing-'+row['name'];need(commands[label]['exit_code']!=0 and b'no such object' in (out/(label+'.stderr')).read_bytes().lower(),'Load container removal not observed')
    observation_log=out/'case/producer/observer-read-retries.jsonl';observation_retries=0
    if observation_log.exists():
        need('tools/formal-source-junit/linux_tcc_load_observer.py' in {r['path'] for r in sources},'Load observation retry source missing')
        attempts=collections.Counter();last_observation=0
        for event in lines(observation_log):
            name=event['snapshot'];attempts[name]+=1;observation_retries+=1
            need(re.fullmatch(r'probe-request-\d+\.json',name) and (out/'case/producer'/name).is_file() and event['attempt']==attempts[name]<=201 and event['error'] in ['PermissionError','FileNotFoundError','JSONDecodeError'] and event['observed_monotonic_ns']>last_observation,'Load bounded snapshot observation differs');last_observation=event['observed_monotonic_ns']
    credentials=load(out/'credential-bindings.json');hashes=credentials['identities']
    need(set(hashes)=={'tcc_tls_writer','tcc_rm_one','tcc_rm_two','tcc_tc'} and len(set(hashes.values()))==4 and credentials['evidence_redacted'] is True,'Load separate database credential bindings differ')
    secret_hashes=set(hashes.values())
    for path in out.rglob('*'):
        if not path.is_file():continue
        need('.key.' not in path.name and path.suffix!='.p12','Load public evidence contains private material')
        for candidate in re.findall(rb'(?<![a-fA-F0-9])[a-f0-9]{48}(?![a-fA-F0-9])',path.read_bytes()):need(hashlib.sha256(candidate).hexdigest() not in secret_hashes,'Load private role credential leaked')
    return dict(status='smoke_verified' if smoke else 'sustained_verified',version=version,globals=count,branches=len(branches),rounds=len(rounds),samples=len(samples),duration_ms=completed['duration_ms'],**wire_totals,observation_retries=observation_retries,whole_plan_complete=False,full_host_gate=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('evidence',type=Path);parser.add_argument('--smoke',action='store_true');args=parser.parse_args();print(json.dumps(verify(args.evidence,args.smoke),sort_keys=True))
