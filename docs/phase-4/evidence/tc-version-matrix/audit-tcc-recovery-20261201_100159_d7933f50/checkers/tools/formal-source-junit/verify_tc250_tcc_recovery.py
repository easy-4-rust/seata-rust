"""Original TCC identity/context, actual business wait and formal durable replay audit."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import re
import zipfile
from tc250_runtime import ROOT,DRIVER,DRIVER_SHA,MYSQL,JRE,original_profile,java_arguments,schema_bytes
from verify_tc250_matrix import need,load,sha
from verify_tcc_host import journal
from tc250_tcc_wire import verify_case as wire_case


def verify(packet,original_packet=None):
    packet=Path(packet).resolve();canonical=Path(original_packet).resolve() if original_packet is not None else packet
    need(canonical.parent==(ROOT/'docs/phase-4/evidence/tc-version-matrix').resolve() and canonical.name.startswith('tcc-recovery-'),'TC250 TCC packet escaped scope')
    if original_packet is not None:need(packet==Path('D:/codex-builds').resolve()/('tc250-tcc-controls-'+canonical.name)/'scratch' and load(packet.parent/'owner.json')['base']==str(canonical),'TC250 TCC counterexample escaped owner')
    catalog=load(packet/'catalog.json');paths={p.relative_to(packet).as_posix() for p in packet.rglob('*') if p.is_file() and p.name!='catalog.json'}
    need(len(catalog)==len(paths) and {r['path'] for r in catalog}==paths,'TC250 TCC catalog coverage differs')
    for row in catalog:
        path=(packet/row['path']).resolve();need(path.is_relative_to(packet) and sha(path)==row['sha256'],'TC250 TCC catalog digest differs')
    result=load(packet/'result.json');need(result==dict(status='TC250_TCC_HOST_RECOVERY_EXECUTED',versions=['1.99','1.85'],policies=['delayed','immediate'],directions=['commit','rollback'],globals=8,branches=16,platform='Windows',original_tc='2.5.0',xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False),'TC250 TCC runtime scope differs')
    profile,prepared=original_profile();need(load(packet/'original-runtime.json')==dict(profile=profile,preparation_verified=prepared,driver_path=str(DRIVER),driver_sha256=DRIVER_SHA,overlay=False) and sha(DRIVER)==DRIVER_SHA,'TC250 TCC original distribution/driver changed')
    need((packet/'original-server.sql').read_bytes()==schema_bytes('script/server/db/mysql.sql') and (packet/'original-undo.sql').read_bytes()==schema_bytes('script/client/at/db/mysql.sql'),'TC250 TCC original schemas changed')
    tc=load(packet/'tc-started.json');db=load(packet/'mysql-started.json');owner=canonical.name.removeprefix('tcc-recovery-')
    need(tc['Image']==JRE and db['Image']==MYSQL and all(r['Config']['Labels']['seata.tc250.recovery.owner']==owner for r in [tc,db]),'TC250 TCC actual runtime owner/image differs')
    need(tc['Path']=='java' and tc['Args']==java_arguments() and tc['HostConfig']['NetworkMode']=='container:'+db['Id'],'TC250 TCC actual original launcher/namespace differs')
    mounts={r['Destination']:r for r in tc['Mounts']};need(set(mounts)=={'/runtime','/original-server','/mysql-driver.jar'} and mounts['/original-server']['RW'] is mounts['/mysql-driver.jar']['RW'] is False and Path(mounts['/original-server']['Source']).resolve()==Path(profile['path']).resolve() and Path(mounts['/mysql-driver.jar']['Source']).resolve()==DRIVER.resolve(),'TC250 TCC original class path changed')
    need(set(db['HostConfig']['PortBindings'])=={'3306/tcp','8091/tcp'} and all(r['HostIp']=='127.0.0.1' for rows in db['HostConfig']['PortBindings'].values() for r in rows),'TC250 TCC fixture escaped loopback')
    data=next(m for m in db['Mounts'] if m['Destination']=='/var/lib/mysql');data_path=Path(data['Source']).resolve()
    need(data_path==Path('D:/codex-builds').resolve()/('tc250-tcc-recovery-'+owner)/'data','TC250 TCC original data directory differs')
    engine=(data_path/'auto.cnf').read_text(encoding='utf-8');uuids=re.findall(r'(?m)^server-uuid=([a-f0-9-]{36})$',engine);need(len(uuids)==1,'TC250 TCC original engine UUID unavailable');server_uuid=uuids[0]
    sources=load(packet/'source-inputs.json');required={p.relative_to(ROOT).as_posix() for base in ['crates','examples/mysql_rm_host','third_party'] for p in (ROOT/base).rglob('*') if p.is_file()}|{'Cargo.toml','Cargo.lock'}
    need(required<={r['path'] for r in sources} and len(sources)==len({r['path'] for r in sources}),'TC250 TCC source inventory incomplete')
    with zipfile.ZipFile(packet/'source-inputs.zip') as archive:
        need(set(archive.namelist())=={r['path'] for r in sources},'TC250 TCC source archive coverage differs')
        for row in sources:need(hashlib.sha256(archive.read(row['path'])).hexdigest()==row['sha256']==sha(ROOT/row['path']),'TC250 TCC executed source changed')
    commands=load(packet/'commands.json');by_label={r['label']:r for r in commands};need(len(by_label)==len(commands),'TC250 TCC command labels duplicated')
    artifacts=load(packet/'artifacts.json');need(set(artifacts)=={v+'-'+name for v in ['1.99','1.85'] for name in ['live_tcc_host','live_tcc_journal_replay']},'TC250 TCC actual build matrix differs')
    for key,row in artifacts.items():
        path=Path(row['path']).resolve();build=by_label[row['build_label']];version=key.split('-')[0]
        need(path.is_relative_to(Path('D:/codex-builds').resolve()) and sha(path)==row['sha256'] and path.read_bytes()[:2]==b'MZ','TC250 TCC actual executable changed')
        emitted=[json.loads(line) for line in (packet/(build['label']+'.stdout')).read_bytes().splitlines() if line.startswith(b'{')]
        need(build['exit_code']==0 and build['argv'][:3]==['cargo','+'+version+'.0','test'] and row['compiler_artifact'] in emitted and row['compiler_artifact']['features']==['tcc'],'TC250 TCC executable feature/build provenance differs')
        compiler,=[r for r in commands if r['label'].startswith('rustc-'+version+'-')];need(compiler['exit_code']==0 and ('rustc '+version+'.0').encode() in (packet/(compiler['label']+'.stdout')).read_bytes(),'TC250 TCC compiler identity missing')
    for version in ['1.99','1.85']:
        unit,=[r for r in commands if r['label'].startswith('replay-units-'+version+'-')];need(unit['exit_code']==0 and b'test result: ok. 2 passed; 0 failed; 1 ignored;' in (packet/(unit['label']+'.stdout')).read_bytes(),'TC250 TCC replay unit cases did not execute')
    def observations(prefix):
        found=[r for r in commands if r['label'].startswith(prefix+'-')];need(found and all(r['exit_code']==0 for r in found),'TC250 TCC SQL observation missing or failed')
        return [(r,(packet/(r['label']+'.stdout')).read_bytes().replace(b'\r\n',b'\n').strip()) for r in found]
    def fact(prefix):
        found=observations(prefix);need(len(found)==1,'TC250 TCC single observation duplicated');return found[0][1]
    cases=load(packet/'cases.json');need(len(cases)==8 and {(r['version'],r['policy'],r['direction']) for r in cases}=={(v,p,d) for v in ['1.99','1.85'] for p in ['delayed','immediate'] for d in ['commit','rollback']},'TC250 TCC original matrix cells missing')
    totals=collections.Counter();app_ids=set()
    for case in cases:
        label=case['version']+'-'+case['policy']+'-'+case['direction'];folder=packet/label;runtime=folder/'runtime';tried=case['tried'];completed=case['completed'];direction=case['direction'];policy=case['policy'];version=case['version']
        need(case['folder']==label and load(runtime/'tried.json')==tried and load(runtime/'completed.json')==completed and tried['branches']==completed['branches'],'TC250 TCC original producer/branch identity changed')
        need(tried['try_committed'] is tried['producer_rm_closed'] is tried['original_receipt_retained'] is True and all(tried[k] is False for k in ['report_error_unknown','report_definitely_rejected','try_future_cancelled']) and (runtime/'producer.log').read_bytes()==b'SRMJNL01','TC250 TCC producer retained callback ownership or reported failed Try')
        totals.update(wire_case(folder,case));branches={int(r['branch_id']):r for r in tried['branches']};reporting=next(r for r in branches.values() if r['resource_id']=='tcc-host-reporting')
        producer=load(folder/'producer-command.json');first=load(folder/'host-command.json');second=load(folder/'host-recovered-command.json');artifact=artifacts[version+'-live_tcc_host']
        for command in [producer,first,second]:need(command['argv'][0]==artifact['path'] and command['sha256']==artifact['sha256'],'TC250 TCC actor executable differs')
        need(producer['argv'][1]=='original_tc_two_action_producer' and first['argv'][1]==second['argv'][1]=='serve_normal_tcc_host','TC250 TCC actor role substituted')
        need(all(b'test result: ok. 1 passed;' in (folder/name).read_bytes() for name in ['producer.stdout','host-recovered.stdout']),'TC250 TCC actual actors did not finish assertions')
        killed=load(folder/'host-killed.json');need(killed['was_alive'] is killed['pending_observed'] is True and killed['exit_code']!=0,'TC250 TCC actual host kill missing')
        need(load(runtime/'host-started.json')==case['host_one'] and load(runtime/'host-recovered-started.json')==case['host_two'] and load(runtime/'host-recovered-stopped.json')==dict(pid=second['pid'],shutdown_completed=True) and not (runtime/'host-stopped.json').exists(),'TC250 TCC first death/second clean lifecycle differs')
        need(first['environment']['SEATA_TCC_HOST_ROLE']=='host' and second['environment']['SEATA_TCC_HOST_ROLE']=='host-recovered' and first['environment']['SEATA_TCC_HOST_OUT']==second['environment']['SEATA_TCC_HOST_OUT']==producer['environment']['SEATA_TCC_HOST_OUT'],'TC250 TCC takeover changed original runtime directory')
        client=load(runtime/'client.json');settings=load(runtime/'host.json');app=producer['environment']['SEATA_TCC_HOST_APPLICATION_ID'];app_ids.add(app)
        need(0<len(app)<=32 and client['roles']=='rm' and client['identity']['application_id']==app and client['network']['endpoint']==producer['environment']['SEATA_RM_ENDPOINT']==producer['environment']['SEATA_TM_ENDPOINT'] and settings['transaction_mode']=='tcc','TC250 TCC original identity/host mode changed')
        need(settings['journal']==dict(path=producer['environment']['SEATA_TCC_HOST_OUT']+'\\host.log',max_branches=16,max_file_bytes=1048576,max_record_bytes=65536,max_leases=16) and settings['database']['tls']==dict(mode='insecure_loopback'),'TC250 TCC journal budgets or fixture database mode differs')
        need(b'BUSINESS_GATE_READY' in (folder/'business-gate.stdout').read_bytes() and not (folder/'business-gate.stderr').read_bytes(),'TC250 TCC actual business lock gate missing')
        abandoned=load(folder/'abandoned-sessions.json');ids=abandoned['connection_ids'];need(abandoned['business_wait_observed'] is True and 1<=len(ids)<=2 and len(set(ids))==len(ids) and all(type(i) is int and i>0 for i in ids),'TC250 TCC actual waiting sessions invalid')
        waits=observations(label+'-business-wait');need([int(line) for line in waits[-1][1].splitlines()]==ids,'TC250 TCC recorded actual SQL wait differs')
        need('performance_schema.data_lock_waits' in waits[-1][0]['argv'][-1] and "l.OBJECT_NAME='tcc_managed'" in waits[-1][0]['argv'][-1],'TC250 TCC did not observe original business row-lock waits')
        need(fact(label+'-killed-business')==b'1\t7\n2\t7' and fact(label+'-killed-fence')==b'1\n1','TC250 TCC abandoned uncommitted business/Fence did not remain Tried')
        retired,retired_raw=observations(label+'-abandoned-session-count')[0];need(retired_raw==b'0' and retired['argv'][-1]=='SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID IN ('+','.join(map(str,ids))+')','TC250 TCC killed original SQL sessions remain')
        totals['abandoned_sessions']+=len(ids)
        pending=(folder/'pending-journal.bin').read_bytes();final=(runtime/'host.log').read_bytes();need(final.startswith(pending) and len(final)>len(pending),'TC250 TCC replaced original Pending journal')
        records=journal(final);pending_records=journal(pending);need(pending_records and all(r['state']==1 for r in pending_records),'TC250 TCC missing durable original Pending')
        for branch,b in branches.items():
            # 动态回调先校验最新上下文，再恢复原注册身份；日志按原身份去重。
            history=[r for r in records if r['branch_id']==branch];need([r['state'] for r in history]==[1,3] and all(r['kind']==(3 if direction=='commit' else 5) and r['branch_type']==1 and r['xid']==tried['xid'] and r['resource']==b['resource_id'] and r['data']==b['application_data'] for r in history),'TC250 TCC original durable callback identity/history differs')
        need(len(records)==4,'TC250 TCC durable branch population differs')
        for state,raw,state_code in [('Pending',pending,1),('Completed',final,3)]:
            proof=load(folder/('formal-'+state.lower()+'.json'));replay=runtime/('replay-'+state.lower());ledger=load(replay/'identities.json');snapshot=journal(raw);latest={r['branch_id']:r for r in snapshot}
            expected_ledger=[dict(xid=r['xid'],branch_id=r['branch_id'],resource=r['resource'],application_data=r['data']) for r in latest.values()]
            need(all(r['state']==state_code for r in latest.values()) and ledger==proof['identities']==expected_ledger and (replay/'journal.bin').read_bytes()==raw and proof['journal_sha256']==sha(replay/'journal.bin'),'TC250 TCC formal replay original bytes/identity changed')
            replay_artifact=artifacts[version+'-live_tcc_journal_replay'];need(proof['argv']==[replay_artifact['path'],'formal_store_reopens_original_tcc_identities_without_writes','--ignored','--exact','--nocapture'] and proof['sha256']==replay_artifact['sha256'] and proof['exit_code']==0,'TC250 TCC formal replay used another executable')
            execution,stdout=observations(label+'-formal-'+state.lower())[0];need(execution['argv']==proof['argv'] and b'test result: ok. 1 passed;' in stdout,'TC250 TCC formal store reopening did not actually execute')
            output=load(replay/'reopened.json');count=len(ledger);need(output==proof['result'] and output['pid']>0 and output['state']==state and output['phase']==('Commit' if direction=='commit' else 'Rollback') and output['branches']==count and output['bytes_unchanged'] is True and (output['journal_pending'],output['journal_completed'])==((count,0) if state=='Pending' else (0,count)),'TC250 TCC formal storage state differs')
            totals['formal_'+state.lower()+'_reopens']+=1;totals['formal_'+state.lower()+'_identities']+=count
        fence=[r.split('\t') for r in fact(label+'-final-fence').decode().splitlines()];need(len(fence)==2,'TC250 TCC physical Fence missing')
        for xid,branch,resource,status,original_data,schema in fence:
            b=branches.get(int(branch));need(b is not None and bytes.fromhex(xid).decode()==tried['xid'] and bytes.fromhex(resource).decode()==b['resource_id'] and status==('2' if direction=='commit' else '3') and bytes.fromhex(original_data).decode()==b['application_data'] and schema==('2' if b is reporting else '1'),'TC250 TCC physical Fence original identity or terminal changed')
        need(fact(label+'-final-business')==(b'1\t14\n2\t18' if direction=='commit' else b'') and completed['business']==([[1,14],[2,18]] if direction=='commit' else []),'TC250 TCC actual terminal business values differ')
        need(fact(label+'-final-tc')==b'0\t0\t0','TC250 TCC original global/branch/locks remain active')
        context=[r.split('\t') for r in fact(label+'-final-context').decode().splitlines()];versions=reporting['reported_versions'];need(len(context)==len(versions),'TC250 TCC context revisions missing')
        for expected_revision,row in enumerate(context):
            xid,branch,revision,resource,original_data,current_data,uuid,schema,checksum=row
            need(int(branch)==int(reporting['branch_id']) and bytes.fromhex(xid).decode()==tried['xid'] and bytes.fromhex(resource).decode()==reporting['resource_id'] and int(revision)==expected_revision and bytes.fromhex(original_data).decode()==reporting['application_data'] and bytes.fromhex(current_data).decode()==versions[expected_revision] and bytes.fromhex(uuid).decode()==server_uuid and schema=='1','TC250 TCC persisted original/latest context identity differs')
            digest=hashlib.sha256(b'seata-rs-tcc-context-v1')
            for value in [xid,resource,original_data,current_data,uuid]:
                data_bytes=bytes.fromhex(value);digest.update(len(data_bytes).to_bytes(8,'big'));digest.update(data_bytes)
            digest.update(int(branch).to_bytes(8,'big',signed=True));digest.update(int(revision).to_bytes(2,'big'));need(digest.hexdigest().upper()==checksum,'TC250 TCC persisted context checksum differs')
        totals['context_revisions']+=len(context)
        queries=[]
        for line in fact(label+'-actual-queries').decode().splitlines():
            thread,kind,hex_data=line.split('\t');queries.append((int(thread),kind,bytes.fromhex(hex_data)))
        dml=[(thread,sql) for thread,kind,sql in queries if kind=='Execute' and sql.startswith((b'INSERT INTO tcc_managed',b'UPDATE tcc_managed',b'DELETE FROM tcc_managed'))]
        need([sql for _,sql in dml if sql.startswith(b'INSERT')]==[b'INSERT INTO tcc_managed(id,v) VALUES(1,7)',b'INSERT INTO tcc_managed(id,v) VALUES(2,7)'],'TC250 TCC replayed/changed original Try writes')
        expected_end=[b'UPDATE tcc_managed SET v=14 WHERE id=1',b'UPDATE tcc_managed SET v=18 WHERE id=2'] if direction=='commit' else [b'DELETE FROM tcc_managed WHERE id=1',b'DELETE FROM tcc_managed WHERE id=2']
        need(collections.Counter(sql for thread,sql in dml if thread not in ids and not sql.startswith(b'INSERT'))==collections.Counter(expected_end),'TC250 TCC recovered terminal DML count differs')
        for thread in ids:
            attempted=[(index,sql) for index,(tid,kind,sql) in enumerate(queries) if tid==thread and kind=='Execute' and sql in expected_end]
            need(len(attempted)==1 and not any(tid==thread and kind=='Query' and sql.upper()==b'COMMIT' for tid,kind,sql in queries[attempted[0][0]+1:]),'TC250 TCC abandoned transaction committed or lacked real business DML')
    need(len(app_ids)==8,'TC250 TCC compact identities collided')
    cleanup=load(packet/'cleanup.json');need(len(cleanup)==2 and {r['name'] for r in cleanup}=={tc['Name'].lstrip('/'),db['Name'].lstrip('/')} and all(r['removed'] and r['remove_exit_code']==0 and r['probe_exit_code']!=0 for r in cleanup),'TC250 TCC owned containers were not removed')
    return dict(status='TC250_TCC_HOST_RECOVERY_VERIFIED',**dict(totals),actual_host_kills=8,platform='Windows',original_tc='2.5.0',mysql_server_uuid=server_uuid,xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(verify(args.packet),sort_keys=True))
