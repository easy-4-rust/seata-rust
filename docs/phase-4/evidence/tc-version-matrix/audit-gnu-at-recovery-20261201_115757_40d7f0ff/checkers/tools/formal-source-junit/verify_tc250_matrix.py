"""Independently bind original 2.5 runtime, actual frames and physical normal matrix."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import zipfile
import tc250_runtime as runtime
from verify_tcc_host import wire, journal


def need(value,reason):
    if not value:raise ValueError(reason)


def load(path):return json.loads(path.read_bytes())


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def original_server_versions(decoded):
    responses=[row for row in decoded if row['code'] in [102,104]]
    need(responses and all(row['identified'] is True for row in responses),'TC250 identification missing or refused')
    need(all(row['server_version']=='2.5.0' for row in responses),'Actual original server version differs from 2.5.0')
    return len(responses)


def stream(folder,kind,direction,count):
    proxy=load(folder/'proxy-result.json');events=load(folder/'proxy-events.json')
    need(proxy['errors']==[] and proxy['field_translation'] is proxy['fault_injection'] is False,'TC250 proxy changed native behavior')
    need([row['sequence'] for row in events]==list(range(1,len(events)+1)),'TC250 native event order differs')
    decoded=[wire.decode(row)|dict(direction=row['direction']) for row in events if row['event']=='wire']
    identifications=original_server_versions(decoded)
    requests={};responses={};pairs=[]
    for row in decoded:
        if row['kind'] in [3,4]:continue
        if row['kind']==2:
            need(row['code']==111 and row['branch_type']==0 and row['direction']=='tc-to-sdk','TC250 one-way message misclassified');continue
        key=(row['direction'],row['connection'],row['id'])
        target=requests if row['kind']==0 else responses
        need(row['kind'] in [0,1] and key not in target,'TC250 duplicate or invalid synchronous frame');target[key]=row
    for key,request in requests.items():
        opposite='tc-to-sdk' if key[0]=='sdk-to-tc' else 'sdk-to-tc';reply=responses.pop((opposite,key[1],key[2]),None)
        need(reply is not None and reply['code']==request['code']+1,'TC250 request/response identity differs')
        if 'result' in reply:need(reply['result']==1 and reply.get('error',0)==0,'TC250 original request failed')
        pairs.append((request,reply))
    need(not responses,'TC250 unmatched response')
    def of(code):return [(a,b) for a,b in pairs if a['code']==code]
    begins=of(1);ends=of(7 if direction=='commit' else 9);registrations=of(11)
    need(len(begins)==len(ends)==len(registrations)==count and not of(9 if direction=='commit' else 7),'TC250 Begin/End/Register scope changed')
    xids={reply['xid'] for _,reply in begins};need(len(xids)==count and {request['xid'] for request,_ in ends}==xids,'TC250 original global identities changed')
    branch_type={'at':0,'tcc':1,'xa':3}[kind];identities={}
    for request,reply in registrations:
        need(request['branch_type']==branch_type and request['xid'] in xids,'TC250 branch type or global differs')
        if kind!='at':
            # 原 Java optional 的零长度编码在共享原语解码器中显示为空字符串；同时核对原字节。
            body=request['frame'][int.from_bytes(request['frame'][7:9],'big'):]
            at=2;at+=2+int.from_bytes(body[at:at+2],'big');at+=1
            at+=2+int.from_bytes(body[at:at+2],'big')
            need(request['lock_key']=='' and body[at:at+4]==bytes(4),'TC250 non-AT branch gained a lock key')
        key=(request['xid'],reply['branch_id']);need(key not in identities,'TC250 duplicate original branch');identities[key]=request
    callback_code=3 if direction=='commit' else 5;callbacks=of(callback_code);seen=set()
    need(not of(5 if direction=='commit' else 3),'TC250 opposite callback direction')
    for request,reply in callbacks:
        key=(request['xid'],request['branch_id']);origin=identities.get(key)
        need(origin is not None and all(request[name]==origin[name] for name in ['branch_type','resource','application_data']),'TC250 callback changed original identity')
        need(reply['xid']==key[0] and reply['branch_id']==key[1] and reply['status']==(5 if direction=='commit' else 8),'TC250 branch did not complete requested direction');seen.add(key)
    need(seen==set(identities),'TC250 original branch callback missing')
    for request,reply in ends:
        allowed=[8,9] if kind=='at' and direction=='commit' else [9 if direction=='commit' else 11]
        need(reply['status'] in allowed,'TC250 global End was not explicitly accepted in requested direction')
    need(len(of(13))==(count if kind=='at' else 0),'TC250 phase-one reports changed branch semantics')
    return dict(globals=count,branches=count,identifications=identifications,frames=len(decoded),identities=identities)


def verify(out,original_packet=None):
    out=Path(out).resolve();root=runtime.ROOT
    canonical=Path(original_packet).resolve() if original_packet is not None else out
    need(canonical.is_relative_to((root/'docs/phase-4/evidence/tc-version-matrix').resolve()),'TC250 runtime escaped evidence root')
    if original_packet is not None:
        need(out.is_relative_to(Path('D:/codex-builds').resolve()) and out.name=='scratch' and out.parent.name=='tc250-normal-controls-'+canonical.name and load(out.parent/'owner.json')['base']==str(canonical),'TC250 retained counterexample escaped owner')
    catalog=load(out/'catalog.json');paths={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'}
    need(len(catalog)==len(paths) and {r['path'] for r in catalog}==paths,'TC250 runtime catalog coverage differs')
    for row in catalog:
        path=(out/row['path']).resolve();need(path.is_relative_to(out) and sha(path)==row['sha256'],'TC250 runtime catalog digest differs')
    result=load(out/'result.json');need(result['status']=='TC250_NORMAL_MATRIX_EXECUTED' and result['cases']==12 and result['globals']==20 and result['versions']==['1.99','1.85'] and result['original_tc']=='2.5.0' and result['platform']=='Windows' and all(result[key] is False for key in ['recovery_matrix_complete','full_matrix_complete','whole_plan_complete']),'TC250 normal scope differs')
    profile,prepared=runtime.original_profile();original=load(out/'original-runtime.json')
    need(original==dict(profile=profile,preparation_verified=prepared,driver_path=str(runtime.DRIVER),driver_sha256=runtime.DRIVER_SHA,overlay=False) and sha(runtime.DRIVER)==runtime.DRIVER_SHA,'TC250 mounted original release/driver changed')
    need((out/'original-server.sql').read_bytes()==runtime.schema_bytes('script/server/db/mysql.sql') and (out/'original-undo.sql').read_bytes()==runtime.schema_bytes('script/client/at/db/mysql.sql'),'TC250 original schema changed')
    tc=load(out/'tc-started.json');database=load(out/'mysql-started.json');owner=canonical.name.removeprefix('runtime-')
    need(tc['Image']==runtime.JRE and database['Image']==runtime.MYSQL and all(state['Config']['Labels']['seata.tc250.owner']==owner for state in [tc,database]),'TC250 actual image or owner differs')
    need(tc['Args']==runtime.java_arguments() and tc['Path']=='java' and tc['HostConfig']['NetworkMode']=='container:'+database['Id'],'TC250 original launcher or namespace differs')
    mounts={row['Destination']:row for row in tc['Mounts']};need(set(mounts)=={'/runtime','/original-server','/mysql-driver.jar'} and mounts['/original-server']['RW'] is mounts['/mysql-driver.jar']['RW'] is False and Path(mounts['/original-server']['Source']).resolve()==Path(profile['path']).resolve() and Path(mounts['/mysql-driver.jar']['Source']).resolve()==runtime.DRIVER.resolve(),'TC250 actual original class path mounts differ')
    need(database['Args']==['--auto-increment-increment=7','--auto-increment-offset=3'] and set(database['HostConfig']['PortBindings'])=={'3306/tcp','8091/tcp'} and all(row['HostIp']=='127.0.0.1' for rows in database['HostConfig']['PortBindings'].values() for row in rows),'TC250 owned database profile or loopback publication differs')
    sources=load(out/'source-inputs.json');required={p.relative_to(root).as_posix() for folder in ['crates','third_party'] for p in (root/folder).rglob('*') if p.is_file()}|{'Cargo.toml','Cargo.lock'}
    need(required<={r['path'] for r in sources} and len({r['path'] for r in sources})==len(sources),'TC250 source input inventory incomplete')
    with zipfile.ZipFile(out/'source-inputs.zip') as archive:
        need(set(archive.namelist())=={r['path'] for r in sources},'TC250 source archive coverage differs')
        for row in sources:need(hashlib.sha256(archive.read(row['path'])).hexdigest()==row['sha256']==sha(root/row['path']),'TC250 executed source changed')
    commands=load(out/'commands.json')
    artifacts=load(out/'artifacts.json');need(len(artifacts)==6,'TC250 executable matrix differs')
    for key,row in artifacts.items():
        path=Path(row['path']).resolve();need(path.is_relative_to(Path('D:/codex-builds').resolve()) and sha(path)==row['sha256'] and path.read_bytes()[:2]==b'MZ' and row['compiler_artifact']['target']['name'] in key,'TC250 actual native executable differs')
        version=key.split('-')[0];package='seata-client' if 'live_client_mysql_java' in key else 'seata-db-mysql'
        build,=[command for command in commands if command['label'].startswith('build-'+version+'-'+package+'-')]
        observed=[json.loads(line) for line in (out/(build['label']+'.stdout')).read_bytes().splitlines() if line.startswith(b'{')]
        need(build['exit_code']==0 and build['argv'][:3]==['cargo','+'+version+'.0','test'] and row['compiler_artifact'] in observed,'TC250 compiler artifact was not emitted by selected actual build')
        features={'experimental_changed_commit'} if package=='seata-client' else {'tcc','xa'}
        need(features<=set(row['compiler_artifact']['features']),'TC250 executable feature profile differs')
        compiler,=[command for command in commands if command['label'].startswith('rustc-'+version+'-')]
        need(compiler['exit_code']==0 and ('rustc '+version+'.0').encode() in (out/(compiler['label']+'.stdout')).read_bytes(),'TC250 original compiler identity missing')
    def fact(prefix):
        found=[row for row in commands if row['label'].startswith(prefix+'-')];need(len(found)==1 and found[0]['exit_code']==0,'TC250 independent SQL command missing or failed')
        return (out/(found[0]['label']+'.stdout')).read_bytes().replace(b'\r\n',b'\n').strip()
    cases=load(out/'cases.json');expected={(v,t,d) for v in ['1.99','1.85'] for t in ['at','tcc','xa'] for d in ['commit','rollback']}
    need(len(cases)==12 and {(r['version'],r['branch_type'],r['direction']) for r in cases}==expected,'TC250 normal case matrix missing or duplicated')
    totals=collections.Counter()
    for case in cases:
        kind=case['branch_type'];direction=case['direction'];count=3 if kind=='at' else 1;label=case['version']+'-'+kind+'-'+direction
        need(case['folder']==label and case['globals']==count,'TC250 case scope changed');folder=out/label
        command=load(folder/'client-command.json');test={'at':'live_client_mysql_java','tcc':'live_tcc_java','xa':'live_xa_java'}[kind];artifact=artifacts[case['version']+'-'+test]
        need(command['argv'][0]==artifact['path'] and command['sha256']==artifact['sha256'] and b'test result: ok. 1 passed;' in (folder/'client.stdout').read_bytes(),'TC250 actual client evidence differs')
        positive=stream(folder,kind,direction,count);identities=positive.pop('identities');totals.update(positive)
        need(fact(label+'-tc-final')==b'0\t0\t0' and not fact(label+'-prepared-final'),'TC250 global/lock or prepared state remains')
        journal_path=folder/'observations'/('branches.log' if kind=='at' else 'java-journal/branches.log')
        states=collections.defaultdict(list)
        for record in journal(journal_path.read_bytes()):
            key=(record['xid'],record['branch_id']);origin=identities.get(key)
            need(origin is not None and record['kind']==(3 if direction=='commit' else 5) and record['branch_type']==origin['branch_type'] and record['resource']==origin['resource'] and (record['data'] or '')==origin['application_data'],'TC250 durable callback identity differs')
            states[key].append(record['state'])
        need(set(states)==set(identities) and all(value==[1,3] for value in states.values()),'TC250 journal is not original Pending to Completed')
        if kind=='at':
            matrix=load(root/'crates/seata_orm_rbatis/tests/data/entity_cases.json');physical=load(folder/'observations/physical-at-observations.json')
            need(len(physical)==3 and {r['id'] for r in physical}=={r['id'] for r in matrix['accepted']},'TC250 rbatis physical cases differ')
            for row in physical:
                phase=row['phase'];key=(phase['xid'],phase['branch_id']);need(key in identities,'TC250 rbatis witness uses another branch')
                raw=folder/'observations'/(row['id']+'.undo.json');need(sha(raw)==row['undo_sha256'] and row['recovery'][4].lower()==row['undo_sha256'],'TC250 original Undo/checksum changed')
                expected_case=next(r for r in matrix['accepted'] if r['id']==row['id']);need(phase['phase_one']==expected_case['expected'] and row['final']==(expected_case['expected'] if direction=='commit' else matrix['seed']),'TC250 rbatis business result differs')
                need(row['recovery'][:4]==(['1','0','1','1'] if direction=='commit' else ['2','1','0','1']),'TC250 AT durable terminal changed')
                prefix=label+'-'+row['id']
                need([json.loads(line) for line in fact(prefix+'-phase-business').splitlines()]==phase['phase_one'] and [json.loads(line) for line in fact(prefix+'-final-business').splitlines()]==row['final'],'TC250 independent rbatis SQL differs')
                undo=fact(prefix+'-phase-undo').decode().split('\t');need(bytes.fromhex(undo[0])==raw.read_bytes() and undo[1].lower()==row['undo_sha256'] and undo[2:]==['1','1'],'TC250 independent atomic Undo/SHA witness differs')
                need(fact(prefix+'-final-witness').decode().split('\t')==row['recovery'],'TC250 independent AT terminal witness differs')
                tc_rows=fact(prefix+'-phase-tc').decode().splitlines()
                need(tc_rows and tc_rows[0].split('\t')[:3]==[phase['xid'],str(phase['branch_id']),identities[key]['resource']] and len(tc_rows)>1,'TC250 original AT branch/global locks missing')
        else:
            proof=load(folder/'observations/proof'/('original-java-'+kind+'.json'));key=(proof['xid'],int(proof['branch_id']))
            need(key in identities and proof['resource_id']==identities[key]['resource'] and proof['branch_type']==(1 if kind=='tcc' else 3) and proof['global_status']==('Committed' if direction=='commit' else 'Rollbacked') and proof['journal']=='Completed','TC250 original terminal proof differs')
            expected_business=b'' if direction=='rollback' else (b'1\t14' if kind=='tcc' else b'1\t42')
            need(fact(label+'-business-final')==expected_business,'TC250 actual business terminal differs')
            if kind=='tcc':
                fields=fact(label+'-fence-final').decode().split('\t');need(fields[:3]==[proof['xid'].encode().hex().upper(),proof['branch_id'],str(2 if direction=='commit' else 3)] and bytes.fromhex(fields[3]).decode()==proof['resource_id'] and bytes.fromhex(fields[4]).decode()==proof['application_data'],'TC250 physical Fence identity or terminal differs')
                need(json.loads(proof['application_data'])=={'actionContext':{'useTCCFence':True,'id':1,'amount':7}},'TC250 original TCC action context changed')
                need(fact(label+'-dml').splitlines()==[b'Execute\tINSERT INTO tcc_managed(id,v) VALUES(1,7)',b'Execute\t'+(b'UPDATE tcc_managed SET v=14 WHERE id=1' if direction=='commit' else b'DELETE FROM tcc_managed WHERE id=1'),b'Query\tXA RECOVER CONVERT XID'],'TC250 TCC business DML repeated or changed')
            else:
                fields=fact(label+'-xa-final').decode().split('\t');need(fields[:4]==[proof['xid'].encode().hex().upper(),proof['branch_id'],str(1 if direction=='commit' else 2),'1'] and bytes.fromhex(fields[4]).decode()==proof['resource_id'],'TC250 physical XA terminal differs')
                native=("X'"+proof['xid'].encode().hex().upper()+"',X'"+('-'+proof['branch_id']).encode().hex().upper()+"',9752").encode()
                commands_xa=[line for line in fact(label+'-dml').splitlines() if line.startswith(b'Query\tXA ') and not line.startswith(b'Query\tXA RECOVER')]
                need(commands_xa==[b'Query\tXA '+phase+b' '+native for phase in [b'START',b'END',b'PREPARE',b'COMMIT' if direction=='commit' else b'ROLLBACK']],'TC250 original XA prepare/end identity or command count differs')
    cleanup=load(out/'cleanup.json');need(len(cleanup)==2 and {r['name'] for r in cleanup}=={state['Name'].lstrip('/') for state in [tc,database]} and all(r['removed'] for r in cleanup),'TC250 owned containers not removed')
    return dict(status='TC250_NORMAL_MATRIX_VERIFIED',**dict(totals),cases=12,platform='Windows',original_tc='2.5.0',recovery_matrix_complete=False,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(verify(args.packet),sort_keys=True))
