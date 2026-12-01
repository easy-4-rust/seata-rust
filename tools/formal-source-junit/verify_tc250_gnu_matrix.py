"""Independently bind original 2.5 GNU runtime, ELF clients and physical normal matrix."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import zipfile
import tc250_runtime as runtime
from tc250_gnu_service import UBUNTU,TARGET
from tc250_gnu_artifact import verify_artifact
from tc250_gnu_remainder import BASE_PACKET,BASE_CATALOG_SHA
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


def verify_client(out,folder,case,artifact,database,owner,commands,work_prefix):
    command=load(folder/'client-command.json');started=load(folder/'client-started.json');ended=load(folder/'client-ended.json');version=case['version'];kind=case['branch_type'];direction=case['direction']
    selected='native::original_java_tc_executes_unified_client' if kind=='at' else 'original_java_tc_'+('commits' if direction=='commit' else 'rolls_back')+('_original_tcc_branch' if kind=='tcc' else '_managed_xa_original_branch')
    argv=['/artifacts/'+Path(artifact['path']).name,selected,'--ignored','--exact','--nocapture']
    need(command['argv']==started['Config']['Cmd']==argv and command['sha256']==artifact['sha256'] and command['container_id']==started['Id']==ended['Id'] and started['Image']==ended['Image']==UBUNTU,'TC250 GNU actual executable/container identity differs')
    need(started['Config']['Labels']['seata.tc250.recovery.owner']==owner and started['Config']['User']=='65532:65532' and started['HostConfig']['ReadonlyRootfs'] and started['HostConfig']['CapDrop']==['ALL'] and 'no-new-privileges' in started['HostConfig']['SecurityOpt'] and started['HostConfig']['PidsLimit']==128 and started['HostConfig']['Memory']==536870912,'TC250 GNU actual client isolation differs')
    need(started['HostConfig']['NetworkMode']=='container:'+database['Id'] and not ended['State']['Running'] and ended['State']['ExitCode']==0 and ended['State']['OOMKilled'] is False and started['State']['StartedAt'] not in ['', '0001-01-01T00:00:00Z'],'TC250 GNU actual client lifecycle differs')
    mounts={r['Destination']:r for r in started['Mounts']};work=Path('D:/codex-builds')/(work_prefix+owner)
    need(set(mounts)=={'/artifacts','/seata-owned-runtime/xa'} and mounts['/artifacts']['RW'] is False and mounts['/seata-owned-runtime/xa']['RW'] is True and Path(mounts['/artifacts']['Source']).resolve()==(work/'artifacts').resolve() and Path(mounts['/seata-owned-runtime/xa']['Source']).resolve()==(work/case['folder']).resolve(),'TC250 GNU actual artifact/runtime mounts differ')
    env=dict(r.split('=',1) for r in started['Config']['Env']);need(all(env.get(key)==value for key,value in command['environment'].items()) and env['SEATA_XA_OUT']==env['SEATA_SQL_MATRIX_OUT']=='/seata-owned-runtime/xa' and env['SEATA_MYSQL_PORT']=='3306' and env['SEATA_SQL_MATRIX_DIRECTION']==direction and env['SEATA_RM_ENDPOINT']==env['SEATA_TM_ENDPOINT'],'TC250 GNU original client environment differs')
    address,=[r for r in commands if r['label'].startswith('gnu-host-address-')];host_ip=(out/(address['label']+'.stdout')).read_text(encoding='utf-8').split()[0]
    need(env['SEATA_RM_ENDPOINT'].rsplit(':',1)[0]==host_ip,'TC250 GNU endpoint belongs to another resolved host')
    upstream=int(database['HostConfig']['PortBindings']['8091/tcp'][0]['HostPort']);events=load(folder/'proxy-events.json');connections=[r for r in events if r['event']=='connected']
    need(connections and all(r['backend_port']==upstream for r in connections),'TC250 GNU recorder did not connect to the owned original TC port')
    need((folder/'wait.stdout').read_bytes().strip()==b'0' and b'test result: ok. 1 passed;' in (folder/'client.stdout').read_bytes(),'TC250 GNU test did not actually finish assertions')
    observed,=[r for r in commands if r['label'].startswith(case['folder']+'-client-logs-')];need(observed['exit_code']==0 and observed['argv']==['docker','logs',started['Name'].lstrip('/')] and (out/(observed['label']+'.stdout')).read_bytes()==(folder/'client.stdout').read_bytes() and (out/(observed['label']+'.stderr')).read_bytes()==(folder/'client.stderr').read_bytes(),'TC250 GNU actual client log observation differs')


def verify_run(out,canonical,role):
    out=Path(out).resolve();canonical=Path(canonical).resolve();root=runtime.ROOT
    need(role in ['primary','remainder'] and canonical.parent==(root/'docs/phase-4/evidence/tc-version-matrix').resolve(),'TC250 GNU run origin escaped scope')
    need(canonical.name.startswith('gnu-normal-' if role=='primary' else 'gnu-remainder-'),'TC250 GNU run role differs')
    all_keys={(v,k,d) for v in ['1.99','1.85'] for k in ['at','tcc','xa'] for d in ['commit','rollback']}
    primary_keys={('1.99',k,d) for k in ['at','tcc','xa'] for d in ['commit','rollback']}|{('1.85','at','commit')}
    expected=primary_keys if role=='primary' else all_keys-primary_keys
    versions=['1.99','1.85'] if role=='primary' else ['1.85']
    work_prefix='tc250-gnu-normal-' if role=='primary' else 'tc250-gnu-remainder-'
    catalog=load(out/'catalog.json');paths={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'}
    need(len(catalog)==len(paths) and {r['path'] for r in catalog}==paths,'TC250 runtime catalog coverage differs')
    for row in catalog:
        path=(out/row['path']).resolve();need(path.is_relative_to(out) and sha(path)==row['sha256'],'TC250 runtime catalog digest differs')
    if role=='primary':
        failure=load(out/'failure.json');need(failure['type']=='JSONDecodeError' and failure['whole_plan_complete'] is False and failure['completed_cases']==load(out/'cases.json') and not (out/'result.json').exists(),'TC250 GNU partial success/failure provenance differs')
    else:
        result=load(out/'result.json');need(result==dict(status='TC250_GNU_REMAINDER_EXECUTED',cases=5,globals=7,versions=['1.85'],platform=TARGET,original_tc='2.5.0',recovery_matrix_complete=False,full_matrix_complete=False,whole_plan_complete=False),'TC250 GNU remainder scope differs')
    profile,prepared=runtime.original_profile();original=load(out/'original-runtime.json')
    need(original==dict(profile=profile,preparation_verified=prepared,driver_path=str(runtime.DRIVER),driver_sha256=runtime.DRIVER_SHA,overlay=False) and sha(runtime.DRIVER)==runtime.DRIVER_SHA,'TC250 mounted original release/driver changed')
    need((out/'original-server.sql').read_bytes()==runtime.schema_bytes('script/server/db/mysql.sql') and (out/'original-undo.sql').read_bytes()==runtime.schema_bytes('script/client/at/db/mysql.sql'),'TC250 original schema changed')
    tc=load(out/'tc-started.json');database=load(out/'mysql-started.json');owner=canonical.name.removeprefix('gnu-normal-' if role=='primary' else 'gnu-remainder-')
    need(tc['Image']==runtime.JRE and database['Image']==runtime.MYSQL and all(state['Config']['Labels']['seata.tc250.recovery.owner']==owner for state in [tc,database]),'TC250 actual image or owner differs')
    need(tc['Args']==runtime.java_arguments() and tc['Path']=='java' and tc['HostConfig']['NetworkMode']=='container:'+database['Id'],'TC250 original launcher or namespace differs')
    mounts={row['Destination']:row for row in tc['Mounts']};need(set(mounts)=={'/runtime','/original-server','/mysql-driver.jar'} and mounts['/original-server']['RW'] is mounts['/mysql-driver.jar']['RW'] is False and Path(mounts['/original-server']['Source']).resolve()==Path(profile['path']).resolve() and Path(mounts['/mysql-driver.jar']['Source']).resolve()==runtime.DRIVER.resolve(),'TC250 actual original class path mounts differ')
    need(database['Args']==['--auto-increment-increment=7','--auto-increment-offset=3'] and set(database['HostConfig']['PortBindings'])=={'3306/tcp','8091/tcp'} and all(row['HostIp']=='127.0.0.1' for rows in database['HostConfig']['PortBindings'].values() for row in rows),'TC250 owned database profile or loopback publication differs')
    sources=load(out/'source-inputs.json');required={p.relative_to(root).as_posix() for folder in ['crates','third_party'] for p in (root/folder).rglob('*') if p.is_file()}|{'Cargo.toml','Cargo.lock'}
    need(required<={r['path'] for r in sources} and len({r['path'] for r in sources})==len(sources),'TC250 source input inventory incomplete')
    with zipfile.ZipFile(out/'source-inputs.zip') as archive:
        need(set(archive.namelist())=={r['path'] for r in sources},'TC250 source archive coverage differs')
        for row in sources:need(hashlib.sha256(archive.read(row['path'])).hexdigest()==row['sha256']==sha(root/row['path']),'TC250 executed source changed')
    commands=load(out/'commands.json')
    artifacts=load(out/'artifacts.json');need(set(artifacts)=={version+'-'+test for version in versions for test in ['live_tcc_java','live_xa_java','live_client_mysql_java']},'TC250 GNU executable matrix differs')
    for key,row in artifacts.items():
        path=Path(row['path']).resolve();need(path.is_relative_to(Path('D:/codex-builds').resolve()) and sha(path)==row['sha256'] and row['target']==TARGET and row['compiler_artifact']['target']['name'] in key,'TC250 actual native executable differs')
        version=key.split('-')[0];verify_artifact(path.read_bytes(),version);package='seata-client' if 'live_client_mysql_java' in key else 'seata-db-mysql'
        build,=[command for command in commands if command['label'].startswith('build-'+version+'-'+package+'-')]
        observed=[json.loads(line) for line in (out/(build['label']+'.stdout')).read_bytes().splitlines() if line.startswith(b'{')]
        need(build['exit_code']==0 and build['argv'][:3]==['cargo','+stable' if version=='1.99' else '+1.85.0','test'] and '--target' in build['argv'] and build['argv'][build['argv'].index('--target')+1]==TARGET and row['compiler_artifact'] in observed,'TC250 compiler artifact was not emitted by selected actual build')
        features={'experimental_changed_commit'} if package=='seata-client' else {'tcc','xa'}
        need(features<=set(row['compiler_artifact']['features']),'TC250 executable feature profile differs')
        compiler,=[command for command in commands if command['label'].startswith('rustc-'+version+'-')]
        need(compiler['exit_code']==0 and ('rustc '+version+'.0').encode() in (out/(compiler['label']+'.stdout')).read_bytes(),'TC250 original compiler identity missing')
    def fact(prefix):
        found=[row for row in commands if row['label'].startswith(prefix+'-')];need(len(found)==1 and found[0]['exit_code']==0,'TC250 independent SQL command missing or failed')
        return (out/(found[0]['label']+'.stdout')).read_bytes().replace(b'\r\n',b'\n').strip()
    cases=load(out/'cases.json');need(len(cases)==len(expected) and {(r['version'],r['branch_type'],r['direction']) for r in cases}==expected,'TC250 GNU selected case population missing or duplicated')
    totals=collections.Counter()
    for case in cases:
        kind=case['branch_type'];direction=case['direction'];count=3 if kind=='at' else 1;label=case['version']+'-'+kind+'-'+direction
        need(case['folder']==label and case['globals']==count,'TC250 case scope changed');folder=out/label
        command=load(folder/'client-command.json');test={'at':'live_client_mysql_java','tcc':'live_tcc_java','xa':'live_xa_java'}[kind];artifact=artifacts[case['version']+'-'+test]
        verify_client(out,folder,case,artifact,database,owner,commands,work_prefix)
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
    units=[]
    for version in versions:
        unit=load(out/('gnu-path-units-'+version+'.json'));started=unit['started'];ended=unit['ended'];artifact=artifacts[version+'-live_tcc_java']
        need(started['Id']==ended['Id'] and started['Image']==UBUNTU and ended['State']['ExitCode']==0 and not ended['State']['Running'] and unit['sha256']==artifact['sha256'] and unit['argv']==started['Config']['Cmd']==['/test','fixture::tests::owned_output_directory_','--nocapture'],'TC250 GNU actual path unit executable/result differs')
        need(started['Config']['Labels']['seata.tc250.recovery.owner']==owner and started['HostConfig']['NetworkMode']=='none' and started['HostConfig']['ReadonlyRootfs'] and started['HostConfig']['CapDrop']==['ALL'] and started['Config']['User']=='65532:65532','TC250 GNU path unit isolation differs')
        mount,=started['Mounts'];need(mount['Destination']=='/test' and mount['RW'] is False and Path(mount['Source']).resolve()==Path(artifact['path']).resolve(),'TC250 GNU path unit mounted another artifact')
        observation,=[r for r in commands if r['label'].startswith('gnu-path-units-logs-'+version+'-')];need(observation['exit_code']==0 and b'test result: ok. 2 passed;' in (out/(observation['label']+'.stdout')).read_bytes(),'TC250 GNU actual path policy tests did not execute');units.append(started)
    client_states=[load(path) for path in out.glob('*/client-started.json')];need(len(client_states)==(8 if role=='primary' else 5),'TC250 GNU full attempted container inventory differs')
    states=client_states+[tc,database,load(out/'resolver-ended.json'),*units]
    cleanup=load(out/'cleanup.json');need(len(cleanup)==(13 if role=='primary' else 9) and {r['name'] for r in cleanup}=={r['Name'].lstrip('/') for r in states} and all(r['removed'] and r['remove_exit_code']==0 and r['probe_exit_code']!=0 for r in cleanup),'TC250 GNU owned resources not removed')
    return dict(status='TC250_GNU_NORMAL_MATRIX_VERIFIED',**dict(totals),cases=len(cases),platform=TARGET,original_tc='2.5.0',recovery_matrix_complete=False,full_matrix_complete=False,whole_plan_complete=False)


def verify(bundle,original_bundle=None):
    bundle=Path(bundle).resolve();canonical=Path(original_bundle).resolve() if original_bundle is not None else bundle;root=runtime.ROOT
    need(canonical.parent==(root/'docs/phase-4/evidence/tc-version-matrix').resolve() and canonical.name.startswith('gnu-bundle-'),'TC250 GNU bundle escaped scope')
    if original_bundle is not None:need(bundle==Path('D:/codex-builds').resolve()/('tc250-gnu-controls-'+canonical.name)/'scratch' and load(bundle.parent/'owner.json')['base']==str(canonical),'TC250 GNU counterexample escaped owner')
    catalog=load(bundle/'catalog.json');files={p.relative_to(bundle).as_posix() for p in bundle.rglob('*') if p.is_file() and p!=bundle/'catalog.json'}
    need(len(catalog)==len(files) and {r['path'] for r in catalog}==files,'TC250 GNU bundle catalog coverage differs')
    for row in catalog:
        path=(bundle/row['path']).resolve();need(path.is_relative_to(bundle) and sha(path)==row['sha256'],'TC250 GNU bundle catalog bytes differ')
    assembly=load(bundle/'assembly.json');need(assembly['status']=='TC250_GNU_EXISTING_RESULTS_ASSEMBLED' and assembly['runtime_transactions_repeated'] is False and [r['role'] for r in assembly['members']]==['primary','remainder'],'TC250 GNU actual evidence composition differs')
    totals=collections.Counter();selected=[];members={}
    for row in assembly['members']:
        role=row['role'];origin=(root/row['packet']).resolve();part=bundle/'runs'/role
        need(origin.parent==canonical.parent and sha(origin/'catalog.json')==row['catalog_sha256'],'TC250 GNU immutable original run changed')
        if role=='primary':need(origin==BASE_PACKET and row['catalog_sha256']==BASE_CATALOG_SHA,'TC250 GNU primary origin differs')
        proof=verify_run(part,origin,role);members[role]=proof
        totals.update({key:proof[key] for key in ['globals','branches','frames','identifications','cases']})
        cases=load(part/'cases.json');need(row['selected_folders']==[r['folder'] for r in cases],'TC250 GNU selected origin folders differ')
        for case in cases:
            selected.append(case);source=part/case['folder'];copy=bundle/case['folder'];left={p.relative_to(source).as_posix() for p in source.rglob('*') if p.is_file()};right={p.relative_to(copy).as_posix() for p in copy.rglob('*') if p.is_file()}
            need(left==right and all((source/p).read_bytes()==(copy/p).read_bytes() for p in left),'TC250 GNU selected evidence copy differs')
    base=load(bundle/'runs/remainder/base-input.json');need(base==dict(packet=BASE_PACKET.relative_to(root).as_posix(),catalog_sha256=BASE_CATALOG_SHA,completed_cases=load(bundle/'runs/primary/cases.json')),'TC250 GNU remainder lost original verified handoff')
    need(load(bundle/'cases.json')==selected and len(selected)==12 and totals['globals']==totals['branches']==20,'TC250 GNU combined population incomplete or duplicated')
    need(load(bundle/'result.json')==dict(status='TC250_GNU_MATRIX_ASSEMBLED',cases=12,globals=20,branches=20,versions=['1.99','1.85'],platform=TARGET,original_tc='2.5.0',runtime_transactions_repeated=False,recovery_matrix_complete=False,full_matrix_complete=False,whole_plan_complete=False),'TC250 GNU combined scope overstated')
    owned=sum(len(load(bundle/'runs'/role/'cleanup.json')) for role in ['primary','remainder'])
    return dict(status='TC250_GNU_COMBINED_MATRIX_VERIFIED',**dict(totals),members=members,selected_owned_containers=owned,platform=TARGET,original_tc='2.5.0',runtime_transactions_repeated=False,recovery_matrix_complete=False,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(verify(args.packet),sort_keys=True))
