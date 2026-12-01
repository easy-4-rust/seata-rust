"""Original XA Prepared identity, normal host lifecycle and durable replay audit."""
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
from tc250_xa_wire import verify_case as wire_case
from tc250_xa_identity import verify_prepared


def verify(packet,original_packet=None):
    packet=Path(packet).resolve();canonical=Path(original_packet).resolve() if original_packet is not None else packet
    need(canonical.parent==(ROOT/'docs/phase-4/evidence/tc-version-matrix').resolve() and canonical.name.startswith('xa-recovery-'),'TC250 XA packet escaped scope')
    if original_packet is not None:need(packet==Path('D:/codex-builds').resolve()/('tc250-xa-controls-'+canonical.name)/'scratch' and load(packet.parent/'owner.json')['base']==str(canonical),'TC250 XA counterexample escaped owner')
    catalog=load(packet/'catalog.json');paths={p.relative_to(packet).as_posix() for p in packet.rglob('*') if p.is_file() and p.name!='catalog.json'}
    need(len(catalog)==len(paths) and {r['path'] for r in catalog}==paths,'TC250 XA catalog coverage differs')
    for row in catalog:
        path=(packet/row['path']).resolve();need(path.is_relative_to(packet) and sha(path)==row['sha256'],'TC250 XA catalog digest differs')
    result=load(packet/'result.json');need(result==dict(status='TC250_XA_HOST_RECOVERY_EXECUTED',versions=['1.99','1.85'],directions=['commit','rollback'],globals=4,branches=4,platform='Windows',original_tc='2.5.0',full_matrix_complete=False,whole_plan_complete=False),'TC250 XA runtime scope differs')
    profile,prepared=original_profile();need(load(packet/'original-runtime.json')==dict(profile=profile,preparation_verified=prepared,driver_path=str(DRIVER),driver_sha256=DRIVER_SHA,overlay=False) and sha(DRIVER)==DRIVER_SHA,'TC250 XA original distribution/driver changed')
    need((packet/'original-server.sql').read_bytes()==schema_bytes('script/server/db/mysql.sql') and (packet/'original-undo.sql').read_bytes()==schema_bytes('script/client/at/db/mysql.sql'),'TC250 XA original schemas changed')
    tc=load(packet/'tc-started.json');db=load(packet/'mysql-started.json');owner=canonical.name.removeprefix('xa-recovery-')
    need(tc['Image']==JRE and db['Image']==MYSQL and all(r['Config']['Labels']['seata.tc250.recovery.owner']==owner for r in [tc,db]),'TC250 XA actual runtime owner/image differs')
    need(tc['Path']=='java' and tc['Args']==java_arguments() and tc['HostConfig']['NetworkMode']=='container:'+db['Id'],'TC250 XA actual original launcher/namespace differs')
    mounts={r['Destination']:r for r in tc['Mounts']};need(set(mounts)=={'/runtime','/original-server','/mysql-driver.jar'} and mounts['/original-server']['RW'] is mounts['/mysql-driver.jar']['RW'] is False and Path(mounts['/original-server']['Source']).resolve()==Path(profile['path']).resolve() and Path(mounts['/mysql-driver.jar']['Source']).resolve()==DRIVER.resolve(),'TC250 XA original class path changed')
    need(set(db['HostConfig']['PortBindings'])=={'3306/tcp','8091/tcp'} and all(r['HostIp']=='127.0.0.1' for rows in db['HostConfig']['PortBindings'].values() for r in rows),'TC250 XA fixture escaped loopback')
    data=next(m for m in db['Mounts'] if m['Destination']=='/var/lib/mysql');data_path=Path(data['Source']).resolve()
    need(data_path==Path('D:/codex-builds').resolve()/('tc250-xa-recovery-'+owner)/'data','TC250 XA original data directory differs')
    engine=(data_path/'auto.cnf').read_text(encoding='utf-8');uuids=re.findall(r'(?m)^server-uuid=([a-f0-9-]{36})$',engine);need(len(uuids)==1,'TC250 XA original engine UUID unavailable');server_uuid=uuids[0]
    sources=load(packet/'source-inputs.json');required={p.relative_to(ROOT).as_posix() for base in ['crates','examples/mysql_rm_host','third_party'] for p in (ROOT/base).rglob('*') if p.is_file()}|{'Cargo.toml','Cargo.lock'}
    need(required<={r['path'] for r in sources} and len(sources)==len({r['path'] for r in sources}),'TC250 XA source inventory incomplete')
    with zipfile.ZipFile(packet/'source-inputs.zip') as archive:
        need(set(archive.namelist())=={r['path'] for r in sources},'TC250 XA source archive coverage differs')
        for row in sources:need(hashlib.sha256(archive.read(row['path'])).hexdigest()==row['sha256']==sha(ROOT/row['path']),'TC250 XA executed source changed')
    commands=load(packet/'commands.json');by_label={r['label']:r for r in commands};need(len(by_label)==len(commands),'TC250 XA command labels duplicated')
    artifacts=load(packet/'artifacts.json');need(set(artifacts)=={v+'-'+name for v in ['1.99','1.85'] for name in ['seata-mysql-rm-host','live_xa_host_producer']},'TC250 XA actual build matrix differs')
    for key,row in artifacts.items():
        path=Path(row['path']).resolve();build=by_label[row['build_label']];version=key.split('-')[0]
        need(path.is_relative_to(Path('D:/codex-builds').resolve()) and sha(path)==row['sha256'] and path.read_bytes()[:2]==b'MZ','TC250 XA actual executable changed')
        emitted=[json.loads(line) for line in (packet/(build['label']+'.stdout')).read_bytes().splitlines() if line.startswith(b'{')]
        need(build['exit_code']==0 and build['argv'][:3]==['cargo','+'+version+'.0','build' if key.endswith('seata-mysql-rm-host') else 'test'] and row['compiler_artifact'] in emitted and row['compiler_artifact']['features']==['xa'],'TC250 XA executable feature/build provenance differs')
        compiler,=[r for r in commands if r['label'].startswith('rustc-'+version+'-')];need(compiler['exit_code']==0 and ('rustc '+version+'.0').encode() in (packet/(compiler['label']+'.stdout')).read_bytes(),'TC250 XA compiler identity missing')
    def observations(prefix):
        found=[r for r in commands if r['label'].startswith(prefix+'-')];need(found and all(r['exit_code']==0 for r in found),'TC250 XA SQL observation absent or failed')
        return [(r,(packet/(r['label']+'.stdout')).read_bytes().replace(b'\r\n',b'\n').strip()) for r in found]
    def fact(prefix):
        found=observations(prefix);need(len(found)==1,'TC250 XA single observation duplicated');return found[0][1]
    cases=load(packet/'cases.json');need(len(cases)==4 and {(r['version'],r['direction']) for r in cases}=={(v,d) for v in ['1.99','1.85'] for d in ['commit','rollback']},'TC250 XA recovery matrix differs')
    totals=collections.Counter()
    for case in cases:
        label=case['folder'];folder=packet/label;runtime=folder/'runtime';version=case['version'];direction=case['direction'];point=case['checkpoint'];xid=point['xid'];branch=int(point['branch_id']);resource=point['resource_id'];commit=direction=='commit'
        need(label==version+'-'+direction and point==load(runtime/'proof/platform-prepared.json') and point['producer_rm_shutdown'] is True and point['branch_type']==3 and point['phase']==('Commit' if commit else 'Rollback'),'TC250 XA original Prepared checkpoint differs')
        proof=load(runtime/'proof/original-java-xa-fault.json');need(proof['xid']==xid and int(proof['branch_id'])==branch and proof['resource_id']==resource and proof['branch_type']==3 and proof['phase']==point['phase'] and proof['mode']=='recover' and proof['journal']=='ExternalHost' and proof['lock_key'] is proof['application_data'] is None and proof['producer_rm_shutdown'] is True and proof['client_end_requests']==1 and proof['phase_one_reports']==proof['prepared_remaining']==0 and proof['finished_inferred_as_success'] is False and proof['business']==([[1,42]] if commit else []) and proof['expected_tc_terminal']==('Committed' if commit else 'Rollbacked'),'TC250 XA producer substituted direction/identity/completion')
        need((runtime/'producer-journal/branches.log').read_bytes()==b'SRMJNL01' and (runtime/'proof/platform-prepared.ready').read_bytes()==b'prepared-original-branch\n' and (runtime/'proof/platform-prepared.resume').read_bytes()==b'resume-original-branch\n','TC250 XA producer retained callback journal or lost original handoff')
        totals.update(wire_case(folder,case));producer=load(folder/'producer-command.json');host_artifact=artifacts[version+'-seata-mysql-rm-host'];producer_artifact=artifacts[version+'-live_xa_host_producer']
        test='original_java_tc_'+('commits' if commit else 'rolls_back')+'_managed_xa_original_branch'
        need(producer['argv']==[producer_artifact['path'],test,'--ignored','--exact','--nocapture'] and producer['sha256']==producer_artifact['sha256'] and b'test result: ok. 1 passed;' in (folder/'producer.stdout').read_bytes(),'TC250 XA original producer did not actually complete')
        env=producer['environment'];need(env['SEATA_XA_OUT']==str(Path('D:/codex-builds')/('tc250-xa-recovery-'+owner)/label) and env['SEATA_XA_HOST_CASE']=='recover' and env['SEATA_XA_NATIVE_IDLE']=='1' and env['SEATA_RM_ENDPOINT']==env['SEATA_TM_ENDPOINT'],'TC250 XA producer runtime changed')
        settings=load(runtime/'host.json');client=load(runtime/'client.json')
        need(settings['transaction_mode']=='xa' and 'jdbc_profile' not in settings['database'] and settings['database']['tls']==dict(mode='insecure_loopback') and settings['journal']==dict(path=env['SEATA_XA_OUT']+'\\branches.log',max_branches=32,max_file_bytes=1048576,max_record_bytes=65536,max_leases=32),'TC250 XA normal host mode/journal differs')
        need(client['roles']=='rm' and client['identity']['application_id']=='phase0-auth' and client['identity']['transaction_service_group']=='default_tx_group' and client['network']['endpoint']==env['SEATA_RM_ENDPOINT'],'TC250 XA original host identity differs')
        for index,name in enumerate(['host-one','host-two','host-three'],1):
            execution=load(folder/(name+'-command.json'));lines=(folder/(name+'.stdout')).read_bytes().splitlines();event=json.loads(lines[0])
            need(execution['argv']==[host_artifact['path'],'--client-config',str(Path(env['SEATA_XA_OUT'])/'client.json'),'--host-config',str(Path(env['SEATA_XA_OUT'])/'host.json'),'--stdin-shutdown'] and execution['sha256']==host_artifact['sha256'] and event==case[['host_one','host_two','host_three'][index-1]] and event['pid']==execution['pid'] and event['event']=='started','TC250 XA normal host executable/configuration/lifecycle changed')
            if index==1:need(len(lines)==1,'TC250 XA killed host reported clean stop')
            else:need(json.loads(lines[-1])==dict(schema_version=1,event='stopped',clean=True),'TC250 XA recovered/reopened host did not cleanly stop')
        killed=load(folder/'host-killed.json');need(killed['was_alive'] is killed['pending_observed'] is True and killed['exit_code']!=0,'TC250 XA original host was not actually killed')
        gate=load(folder/'control-gate-command.json');need(gate['argv'][:3]==['docker','exec','-i'] and db['Name'].lstrip('/') in gate['argv'] and b'ORIGINAL_XA_GATE_HELD' in (folder/'control-gate.stdout').read_bytes() and not (folder/'control-gate.stderr').read_bytes(),'TC250 XA actual original control gate missing')
        abandoned=load(folder/'abandoned-sessions.json');ids=abandoned['connection_ids'];need(abandoned['control_wait_observed'] is True and len(ids)==1 and type(ids[0]) is int and ids[0]>0,'TC250 XA killed waiting SQL session absent')
        waits=observations(label+'-control-wait');need([int(line) for line in waits[-1][1].splitlines()]==ids and 'performance_schema.data_lock_waits' in waits[-1][0]['argv'][-1] and "l.OBJECT_NAME='seata_rs_xa_branch_v1'" in waits[-1][0]['argv'][-1],'TC250 XA original control-row wait differs')
        retired=observations(label+'-abandoned-session-count');need(retired[-1][1]==b'0' and retired[-1][0]['argv'][-1]=='SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID IN ('+','.join(map(str,ids))+')','TC250 XA abandoned SQL session was not retired')
        for suffix in ['prepared','killed-prepared']:verify_prepared(fact(label+'-'+suffix),xid,branch)
        identity=(xid.encode().hex().upper()+'\t'+str(branch)).encode()
        need(fact(label+'-held-control')==fact(label+'-killed-control')==identity+b'\t0\t0' and not fact(label+'-held-business') and not fact(label+'-killed-business') and fact(label+'-held-locks')==b'0','TC250 XA killed original Prepared became visible or terminal')
        need(fact(label+'-held-branch')==f'{xid}\t{branch}\tXA\t1\t{resource}'.encode(),'TC250 XA original TC branch identity differs')
        need(not fact(label+'-final-prepared') and fact(label+'-final-tc')==b'0\t0\t0' and fact(label+'-final-business')==(b'1\t42' if commit else b''),'TC250 XA final Prepared/TC/business differs')
        need(fact(label+'-final-control')==identity+(b'\t1\t1' if commit else b'\t2\t1') and fact(label+'-final-witness')==(identity+b'\t1\t1' if commit else b'') and fact(label+'-final-evidence')==identity+(b'\t0\t0' if commit else b'\t2\t0') and fact(label+'-final-enrollment')==identity+b'\t0\t0' and fact(label+'-final-guard')==(identity+b'\t0\t0' if commit else b''),'TC250 XA original physical protocol terminal differs')
        def auxiliary_row(tag,phase,completed):return f'{tag}\t{xid.encode().hex().upper()}\t{branch}\t{phase}\t{completed}\t{resource.encode().hex().upper()}\t{server_uuid.encode().hex().upper()}\t1\t1'.encode()
        expected=[auxiliary_row('014',1 if commit else 2,1)]
        if commit:expected.append(auxiliary_row('015',1,1))
        expected += [auxiliary_row('016',0 if commit else 2,0),auxiliary_row('017',0,0)]
        if commit:expected.append(auxiliary_row('018',0,0))
        need(fact(label+'-held-auxiliary')==b'\n'.join(auxiliary_row(tag,0,0) for tag in ['014','016','017']) and fact(label+'-final-auxiliary')==b'\n'.join(expected),'TC250 XA original resource/engine/schema binding differs')
        pending=(folder/'pending-journal.bin').read_bytes();final=(runtime/'branches.log').read_bytes();need(final.startswith(pending) and len(final)>len(pending),'TC250 XA original Pending journal replaced')
        initial=journal(pending);records=journal(final)
        need([r['state'] for r in initial]==[1] and [r['state'] for r in records]==[1,3] and all(r['kind']==(3 if commit else 5) and r['xid']==xid and r['branch_id']==branch and r['branch_type']==3 and r['resource']==resource and r['data'] is None for r in records),'TC250 XA durable original branch identity/state differs')
        for name,state in [('pending.metrics','pending'),('reopened-pending.metrics','pending'),('completed.metrics','completed'),('reopened-completed.metrics','completed')]:
            metrics=(folder/name).read_bytes();other='pending' if state=='completed' else 'completed'
            need(('seata_rm_journal_branches{phase="'+direction+'",state="'+state+'"} 1\n').encode() in metrics and ('seata_rm_journal_branches{phase="'+direction+'",state="'+other+'"} 0\n').encode() in metrics and b'seata_mysql_undo_' not in metrics and b'seata_mysql_phase_one_' not in metrics,'TC250 XA actual durable reopen metrics differ')
        queries=[]
        for line in fact(label+'-actual-queries').decode().splitlines():
            tid,kind,data=line.split('\t');queries.append((int(tid),kind,bytes.fromhex(data)))
        dml=[sql for _,kind,sql in queries if kind=='Execute' and sql.startswith((b'INSERT INTO xa_managed',b'UPDATE xa_managed',b'DELETE FROM xa_managed'))]
        need(dml==[b'INSERT INTO xa_managed(id,v) VALUES(1,42)'],'TC250 XA original business DML replayed or substituted')
        native=("X'"+xid.encode().hex().upper()+"',X'"+('-'+str(branch)).encode().hex().upper()+"',9752").encode()
        commands_native=[sql for _,kind,sql in queries if kind=='Query' and sql.startswith((b'XA START ',b'XA END ',b'XA PREPARE ',b'XA COMMIT ',b'XA ROLLBACK '))]
        need(commands_native==[b'XA START '+native,b'XA END '+native,b'XA PREPARE '+native,(b'XA COMMIT ' if commit else b'XA ROLLBACK ')+native],'TC250 XA original native command identity/order/count differs')
        need(any(tid==ids[0] and b'seata_rs_xa_branch_v1' in sql and b'FOR UPDATE' in sql for tid,kind,sql in queries),'TC250 XA abandoned SQL wait has no original locked read')
        totals['native_end_commands']+=1;totals['formal_pending_reopens']+=1;totals['formal_completed_reopens']+=1
    cleanup=load(packet/'cleanup.json');need(len(cleanup)==2 and {r['name'] for r in cleanup}=={tc['Name'].lstrip('/'),db['Name'].lstrip('/')} and all(r['removed'] and r['remove_exit_code']==0 and r['probe_exit_code']!=0 for r in cleanup),'TC250 XA original owned containers not removed')
    return dict(status='TC250_XA_HOST_RECOVERY_VERIFIED',**dict(totals),actual_host_kills=4,original_tc='2.5.0',platform='Windows',mysql_server_uuid=server_uuid,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(verify(args.packet),sort_keys=True))
