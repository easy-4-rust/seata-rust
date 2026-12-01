"""Independently verify original TC 2.5.0 host death, SHA refusal and same-process recovery."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import zipfile
from tc250_runtime import ROOT,DRIVER,DRIVER_SHA,MYSQL,JRE,original_profile,java_arguments,schema_bytes
from verify_tc250_matrix import need,load,sha
from tc250_recovery_wire import verify_case
from verify_tcc_host import journal


def verify(packet,original_packet=None):
    packet=Path(packet).resolve();canonical=Path(original_packet).resolve() if original_packet is not None else packet
    need(canonical.parent==(ROOT/'docs/phase-4/evidence/tc-version-matrix').resolve() and canonical.name.startswith('host-recovery-'),'TC250 recovery escaped packet scope')
    if original_packet is not None:need(packet==Path('D:/codex-builds').resolve()/('tc250-recovery-controls-'+canonical.name)/'scratch' and load(packet.parent/'owner.json')['base']==str(canonical),'TC250 recovery counterexample escaped owner')
    catalog=load(packet/'catalog.json');paths={p.relative_to(packet).as_posix() for p in packet.rglob('*') if p.is_file() and p.name!='catalog.json'}
    need(len(catalog)==len(paths) and {r['path'] for r in catalog}==paths,'TC250 recovery catalog coverage differs')
    for row in catalog:
        path=(packet/row['path']).resolve();need(path.is_relative_to(packet) and sha(path)==row['sha256'],'TC250 recovery catalog digest differs')
    result=load(packet/'result.json');need(result==dict(status='TC250_AT_HOST_RECOVERY_EXECUTED',versions=['1.99','1.85'],directions=['commit','rollback'],globals=4,branches=4,platform='Windows',original_tc='2.5.0',tcc_xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False),'TC250 recovery scope changed')
    profile,prepared=original_profile();need(load(packet/'original-runtime.json')==dict(profile=profile,preparation_verified=prepared,driver_path=str(DRIVER),driver_sha256=DRIVER_SHA,overlay=False) and sha(DRIVER)==DRIVER_SHA,'TC250 recovery original release or driver differs')
    need((packet/'original-server.sql').read_bytes()==schema_bytes('script/server/db/mysql.sql') and (packet/'original-undo.sql').read_bytes()==schema_bytes('script/client/at/db/mysql.sql'),'TC250 recovery original schema differs')
    tc=load(packet/'tc-started.json');db=load(packet/'mysql-started.json');owner=canonical.name.removeprefix('host-recovery-')
    need(tc['Image']==JRE and db['Image']==MYSQL and all(s['Config']['Labels']['seata.tc250.recovery.owner']==owner for s in [tc,db]),'TC250 recovery actual runtime ownership differs')
    need(tc['Path']=='java' and tc['Args']==java_arguments() and tc['HostConfig']['NetworkMode']=='container:'+db['Id'],'TC250 recovery substituted original launcher or network namespace')
    mounts={r['Destination']:r for r in tc['Mounts']};need(set(mounts)=={'/runtime','/original-server','/mysql-driver.jar'} and mounts['/original-server']['RW'] is mounts['/mysql-driver.jar']['RW'] is False and Path(mounts['/original-server']['Source']).resolve()==Path(profile['path']).resolve() and Path(mounts['/mysql-driver.jar']['Source']).resolve()==DRIVER.resolve(),'TC250 recovery runtime class path differs')
    need(set(db['HostConfig']['PortBindings'])=={'3306/tcp','8091/tcp'} and all(r['HostIp']=='127.0.0.1' for rows in db['HostConfig']['PortBindings'].values() for r in rows),'TC250 recovery ports escaped loopback')
    sources=load(packet/'source-inputs.json');required={p.relative_to(ROOT).as_posix() for folder in ['crates','examples/mysql_rm_host','third_party'] for p in (ROOT/folder).rglob('*') if p.is_file()}|{'Cargo.toml','Cargo.lock'}
    need(required<={r['path'] for r in sources} and len({r['path'] for r in sources})==len(sources),'TC250 recovery source inventory missing')
    with zipfile.ZipFile(packet/'source-inputs.zip') as archive:
        need(set(archive.namelist())=={r['path'] for r in sources},'TC250 recovery source archive coverage differs')
        for row in sources:need(hashlib.sha256(archive.read(row['path'])).hexdigest()==row['sha256']==sha(ROOT/row['path']),'TC250 recovery executed source changed')
    commands=load(packet/'commands.json');by_label={r['label']:r for r in commands};need(len(by_label)==len(commands),'TC250 recovery command label duplicated')
    artifacts=load(packet/'artifacts.json');need(set(artifacts)=={v+'-'+name for v in ['1.99','1.85'] for name in ['live_rm_host_recovery','seata-mysql-rm-host']},'TC250 recovery build matrix differs')
    for key,row in artifacts.items():
        path=Path(row['path']).resolve();build=by_label[row['build_label']]
        need(path.is_relative_to(Path('D:/codex-builds').resolve()) and sha(path)==row['sha256'] and path.read_bytes()[:2]==b'MZ','TC250 recovery actual executable changed')
        observed=[json.loads(line) for line in (packet/(build['label']+'.stdout')).read_bytes().splitlines() if line.startswith(b'{')]
        version=key.split('-')[0];host=key.endswith('seata-mysql-rm-host');need(build['exit_code']==0 and build['argv'][:3]==['cargo','+'+version+'.0','build' if host else 'test'] and row['compiler_artifact'] in observed,'TC250 recovery executable was not emitted by actual selected build')
        need(set(row['compiler_artifact']['features'])==(set() if host else {'experimental_changed_commit'}),'TC250 recovery normal host feature boundary changed')
        compiler,=[r for r in commands if r['label'].startswith('rustc-'+version+'-')];need(compiler['exit_code']==0 and ('rustc '+version+'.0').encode() in (packet/(compiler['label']+'.stdout')).read_bytes(),'TC250 recovery compiler identity missing')
    def fact(prefix):
        rows=[r for r in commands if r['label'].startswith(prefix+'-')];need(len(rows)==1 and rows[0]['exit_code']==0,'TC250 recovery physical SQL missing or failed');return (packet/(rows[0]['label']+'.stdout')).read_bytes().replace(b'\r\n',b'\n').strip()
    cases=load(packet/'cases.json');need(len(cases)==4 and {(r['version'],r['direction']) for r in cases}=={(v,d) for v in ['1.99','1.85'] for d in ['commit','rollback']},'TC250 recovery cases missing or duplicated')
    totals=collections.Counter()
    for case in cases:
        version,direction=case['version'],case['direction'];label=version+'-'+direction;folder=packet/label;runtime=folder/'runtime';phase=case['phase'];need(case['folder']==label and load(runtime/'phase-held.json')==phase,'TC250 recovery phase identity changed')
        need(phase['lock']=='rm_host_records:1' and phase['initial_rm_closed'] is phase['barrier_locked'] is True and phase['value']==11 and phase['affected_rows']==1,'TC250 recovery phase-one ownership/lock differs')
        totals.update(verify_case(folder,case));xid=phase['xid'];branch=phase['branch_id'];kind=3 if direction=='commit' else 5
        original=(runtime/'original.undo.json').read_bytes();tampered=(runtime/'tampered-undo.bin').read_bytes()
        need(sha(runtime/'original.undo.json')==phase['checksum'] and tampered==original+b' ' and json.loads(tampered)==json.loads(original),'TC250 recovery did not alter only valid-JSON Undo bytes')
        need(fact(label+'-original-undo').decode().lower()==original.hex() and fact(label+'-corrupt-undo').decode().lower()==tampered.hex(),'TC250 recovery actual stored Undo differs')
        held=fact(label+'-held-control').decode().split('\t');need(held[1:4]==['0','0','1'] and held[4].lower()==phase['checksum'],'TC250 recovery atomic phase-one SHA witness differs')
        tc_rows=[row.split('\t') for row in fact(label+'-held-tc').decode().splitlines()]
        need(tc_rows==[[xid,str(branch),phase['resource'],'2'],[xid,str(branch),'rm_host_records','1']],'TC250 recovery original phase-one branch/locks differ')
        changed=load(runtime/'tampered.json');restored=load(runtime/'restored.json')
        need(changed==dict(xid=xid,branch_id=branch,sha256=sha(runtime/'tampered-undo.bin'),valid_json=True) and restored==dict(xid=xid,branch_id=branch,sha256=phase['checksum']),'TC250 recovery checksum restoration proof changed')
        need(load(runtime/'pending-reopened.json')==dict(xid=xid,branch_id=branch,state='Pending',pending=1) and load(runtime/'completed-reopened.json')==dict(xid=xid,branch_id=branch,state='Completed',pending=0,completed=1),'TC250 recovery formal storage reopening differs')
        pending=(runtime/'pending-journal.bin').read_bytes();final=(runtime/'branches.log').read_bytes();need(final.startswith(pending) and len(final)>len(pending),'TC250 recovery replaced original journal')
        before=journal(pending);after=journal(final)
        need([r['state'] for r in before]==[1] and [r['state'] for r in after]==[1,3],'TC250 recovery journal did not preserve Pending then append Completed')
        for row in after:need(row['kind']==kind and row['xid']==xid and row['branch_id']==branch and row['branch_type']==0 and row['resource']==phase['resource'] and row['data'] is None,'TC250 recovery durable original identity differs')
        killed=load(folder/'host-one-killed.json');one=load(folder/'host-one-command.json');two=load(folder/'host-two-command.json');producer=load(folder/'producer-command.json')
        need(killed['was_alive'] is killed['pending_observed'] is True and killed['exit_code']!=0 and killed['pid']==one['pid'],'TC250 recovery actual first-host kill not observed')
        host_artifact=artifacts[version+'-seata-mysql-rm-host'];producer_artifact=artifacts[version+'-live_rm_host_recovery']
        need(one['argv'][0]==two['argv'][0]==host_artifact['path'] and one['sha256']==two['sha256']==host_artifact['sha256'] and producer['argv'][0]==producer_artifact['path'] and producer['sha256']==producer_artifact['sha256'],'TC250 recovery process executable changed')
        need(load(folder/'host-two-cleaned.json')==dict(pid=two['pid'],exit_code=0,listener_closed=True),'TC250 recovery second host did not cleanly stop')
        first_events=[json.loads(line) for line in (folder/'host-one.stdout').read_bytes().splitlines()];second_events=[json.loads(line) for line in (folder/'host-two.stdout').read_bytes().splitlines()]
        need(first_events==[case['host_one']] and second_events==[case['host_two'],dict(schema_version=1,event='stopped',clean=True)] and not (folder/'host-one.stderr').read_bytes() and not (folder/'host-two.stderr').read_bytes(),'TC250 recovery host was restarted or failed cleanup')
        need(b'test result: ok. 1 passed;' in (folder/'producer.stdout').read_bytes(),'TC250 recovery actual producer assertions did not execute')
        first_settings=load(runtime/'host-one-host.json');second_settings=load(runtime/'host-two-host.json');client=load(runtime/'client.json')
        need(first_settings==second_settings and first_settings['journal']==dict(path=producer['environment']['SEATA_HOST_RECOVERY_OUT']+'\\branches.log',max_branches=128,max_file_bytes=8388608,max_record_bytes=65536,max_leases=16),'TC250 recovery host changed journal or budgets')
        need(client['roles']=='rm' and client['network']['endpoint']==producer['environment']['SEATA_RM_ENDPOINT'] and first_settings['database']['jdbc_profile']==1 and first_settings['database']['tls']==dict(mode='insecure_loopback'),'TC250 recovery normal host database/transport scope differs')
        def metric(name,key):
            lines=(folder/name).read_text(encoding='utf-8').splitlines();values=[int(line.rsplit(' ',1)[1]) for line in lines if line.startswith(key+' ')];need(len(values)==1,'TC250 recovery metric missing or duplicated');return values[0]
        prefix='seata_rm_journal_branches{phase="'+direction+'",state="'
        need(metric('pending.metrics',prefix+'pending"}')==metric('rejected.metrics',prefix+'pending"}')==1 and metric('rejected.metrics',prefix+'completed"}')==0 and metric('completed.metrics',prefix+'pending"}')==0 and metric('completed.metrics',prefix+'completed"}')==1,'TC250 recovery runtime journal transitions changed')
        need(metric('rejected.metrics','seata_mysql_control_total{operation="'+direction+'",outcome="before_commit_error"}')>=1 and metric('rejected.metrics','seata_rm_resource_attempts_total{phase="'+direction+'",operation="recover"}')>=1 and metric('completed.metrics','seata_rm_resource_attempts_total{phase="'+direction+'",operation="recover"}')>=2,'TC250 recovery did not actually refuse and retry resource recovery')
        rejected=fact(label+'-rejected-control').decode().split('\t');terminal=fact(label+'-final-control').decode().split('\t');expected=['1','0','1','1'] if direction=='commit' else ['2','1','0','1']
        need(rejected==case['rejected_control'] and rejected[:4]==[expected[0],'0','0','1'] and rejected[4].lower()==phase['checksum'] and terminal==case['final_control'] and terminal[:4]==expected and terminal[4].lower()==phase['checksum'],'TC250 recovery physical rejection/terminal control differs')
        need(fact(label+'-phase-business')==fact(label+'-rejected-business')==b'11' and fact(label+'-final-business')==(b'11' if direction=='commit' else b'10') and case['final_value']==(11 if direction=='commit' else 10),'TC250 recovery business advanced during refusal or failed compensation')
        need(fact(label+'-final-counts')==b'0\t0\t0\t0','TC250 recovery original TC/Undo/locks remain active')
        need(load(runtime/'finished.json')==dict(xid=xid,branch_id=branch,value=case['final_value'],tc_status='Finished'),'TC250 recovery producer completion identity differs')
        for name in ['end-started.json','end-result.json']:
            end=load(runtime/name);need(end['xid']==xid and end['attempts']==1,'TC250 recovery business End replayed')
            if name=='end-started.json':need(end['direction']==direction,'TC250 recovery original End direction differs')
            else:need(type(end['unknown']) is bool,'TC250 recovery End uncertainty lost its type')
    cleanup=load(packet/'cleanup.json');need(len(cleanup)==2 and {r['name'] for r in cleanup}=={tc['Name'].lstrip('/'),db['Name'].lstrip('/')} and all(r['removed'] and r['remove_exit_code']==0 and r['probe_exit_code']!=0 for r in cleanup),'TC250 recovery owned resources not removed')
    return dict(status='TC250_AT_HOST_RECOVERY_VERIFIED',globals=4,branches=4,actual_host_kills=4,formal_pending_reopens=4,formal_completed_reopens=4,**dict(totals),platform='Windows',original_tc='2.5.0',tcc_xa_recovery_complete=False,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(verify(args.packet),sort_keys=True))
