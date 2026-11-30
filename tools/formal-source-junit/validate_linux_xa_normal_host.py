"""Bind normal XA host lifecycle/health and actual callbacks to the original producer."""
from pathlib import Path
import json
from java_writer_jdbc_profile_tc import ROOT, module, reg
from validate_linux_xa_original_tc import load, need, sha
import subprocess


def verify_host(out,case,mode,frames,checkpoint,commit):
    result=load(out/'result.json');version=case.name.split('-',1)[0]
    need(result['normal_host_containers']==12 and result['binding_containers']==2,'Normal XA host process coverage differs')
    artifact=load(out/'host-artifacts.json')[version]
    need(Path(artifact['path']).read_bytes()[:4]==b'\x7fELF' and sha(Path(artifact['path']))==artifact['sha256']
         and 'xa' in artifact['compiler_artifact']['features'] and 'experimental_changed_commit' not in artifact['compiler_artifact']['features'],'Normal XA host executable/features differ')
    count=2 if mode=='recover' else 1
    build=[json.loads(row) for row in (out/('host-build-'+version+'.jsonl')).read_bytes().splitlines() if row.startswith(b'{')]
    need(all('experimental_changed_commit' not in row.get('features',[]) for row in build if row.get('reason')=='compiler-artifact'),'Host enabled experimental AT COMMIT')
    starts=[load(case/f'host-{index}-started.json') for index in range(1,count+1)]
    expected_runtime=str(Path(result['work'])/case.name/'host-config').replace('\\','/').lower()
    expected_journal=str(Path(result['work'])/case.name/'host-journal').replace('\\','/').lower()
    for index,state in enumerate(starts,1):
        need(state['State']['Running'] and state['State']['Pid']>0 and state['Image']=='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
             and state['Config']['Labels']['seata.xa-linux.owner']==result['owner'],'Actual normal XA host process differs')
        need(state['Config']['User']=='65532:65532' and state['HostConfig']['ReadonlyRootfs'] and state['HostConfig']['CapDrop']==['ALL']
             and 'no-new-privileges' in state['HostConfig']['SecurityOpt'],'Normal XA host isolation differs')
        need(state['HostConfig']['NetworkMode']=='container:'+load(out/'mysql-started.json')['Id'],'Normal XA host network namespace differs')
        mounts={row['Destination']:row for row in state['Mounts']}
        need(not mounts['/runtime']['RW'] and mounts['/journal']['RW'] and not mounts['/artifacts']['RW']
             and mounts['/runtime']['Source'].replace('\\','/').lower()==expected_runtime
             and mounts['/journal']['Source'].replace('\\','/').lower()==expected_journal
             and mounts['/artifacts']['Source'].replace('\\','/').lower()==str(Path(result['work'])/'artifacts').replace('\\','/').lower(),'Normal XA host configuration/journal mounts differ')
        need(state['Config']['Cmd']==['/artifacts/host-'+version,'--client-config','/runtime/client.json','--host-config','/runtime/host.json'],'Normal XA host entrypoint differs')
        need(load(case/f'host-{index}-started-event.json')['pid']==1,'Normal XA host PID namespace differs')
    config=load(case/'observations/host-config/host.json')
    need(config['transaction_mode']=='xa' and config['database'].get('jdbc_profile') is None and config.get('at_permissions') is None
         and config['journal']['path']=='/journal/branches.log','Normal host selected AT configuration')
    runtime_source=next(m['Source'] for m in starts[0]['Mounts'] if m['Destination']=='/runtime')
    for filename in ['host.json','client.json']:
        need((Path(runtime_source)/filename).read_bytes()==(case/'observations/host-config'/filename).read_bytes(),'Normal XA host configuration bytes differ')
    for phase in ['host-damaged.json','host-restored.json']:
        state=load(case/phase)
        need(state['Id']==starts[0]['Id'] and state['State']['Pid']==starts[0]['State']['Pid']
             and state['State']['StartedAt']==starts[0]['State']['StartedAt'],'Health change restarted normal host')
    probes=load(case/'probe-requests.json')
    for prefix,status in [('initial-ready',200),('damaged-ready',503),('restored-ready',200),('final-ready',200),('final-metrics',200)]:
        selected=[row for row in probes if row['label'].startswith(prefix+'-') and row['status_line'].startswith(f'HTTP/1.1 {status} ')]
        need(selected,'Normal XA readiness/metrics transition missing: '+prefix)
        for row in selected:
            raw=(out/(case.name+'-'+row['label']+'.stdout')).read_bytes()
            need(raw.startswith((row['status_line']+'\r\n').encode()),'Actual XA HTTP probe differs')
            if prefix=='final-metrics':need(b'seata_mysql_undo_' not in raw and b'seata_mysql_phase_one_' not in raw,'XA host exposed AT execution metrics')
    registrations=[row for row in frames if row['code']==103]
    need(len(registrations)==count+1 and all(row['resource']==checkpoint['resource_id'] for row in registrations),'Original producer/host RM registration differs')
    producer_registration=next(row for row in frames if row['code']==11)
    need(producer_registration['connection']==registrations[0]['connection'],'Branch producer RM differs')
    events=load(case/'proxy-events.json')
    need(any(row.get('event')==('closed' if result.get('tc_mtls') else 'eof') and row['connection']==registrations[0]['connection'] and row['sequence']<registrations[1]['sequence'] for row in events),'Producer RM was not actually closed before host ownership')
    reader=module('normal_xa_host_wire_reader',ROOT/'tools/java-go-at-shared-lock/wire.py').Reader
    for registration in registrations[1:]:
        raw=registration['frame'];body=raw[int.from_bytes(raw[7:9],'big')+2:];value=reader(body)
        need([value.string() for _ in range(3)]==['1.1.0','phase0-auth','default_tx_group'],'Normal host registration identity differs')
        need(any(row['code']==104 and row['connection']==registration['connection'] and row['id']==registration['id'] and row['identified'] is True for row in frames),'Normal host was not identified by original TC')
    callbacks=[row for row in frames if row['code']==(3 if commit else 5)]
    replies=[row for row in frames if row['code']==(4 if commit else 6)]
    need(callbacks[0]['connection']==registrations[1]['connection'],'Original callback did not reach first normal host')
    if mode=='recover':
        before=load(case/'host-before-kill.json');killed=load(case/'host-killed.json')
        need(before['Id']==killed['Id']==starts[0]['Id'] and not killed['State']['Running'] and killed['State']['ExitCode']==137,'Original normal host was not SIGKILLed')
        need(starts[1]['Id']!=starts[0]['Id'] and starts[1]['State']['Pid']!=starts[0]['State']['Pid'],'Replacement XA host did not start')
        first=callbacks[0]
        need(not any(row['connection']==first['connection'] and row['id']==first['id'] for row in replies)
             and any(row['connection']==registrations[2]['connection'] for row in callbacks)
             and all(row['connection']==registrations[2]['connection'] for row in replies),'Old callback was answered or replacement did not complete original retry')
        pending=(case/'pending-before-kill.bin').read_bytes();final=(case/'observations/host-journal/branches.log').read_bytes()
        need(len(pending)==12+int.from_bytes(pending[8:12],'big') and len(pending)>24 and final.startswith(pending),'Replacement host replaced original Pending bytes')
        need(load(case/'blocker-ended.json')['exit_code']==0 and load(case/'blocker-ended.json')['pid']==load(case/'blocker-started.json')['pid'] and b'ORIGINAL_XA_GATE_HELD' in (case/'blocker.stdout').read_bytes()
             and b'ORIGINAL_XA_GATE_RELEASED' in (case/'blocker.stdout').read_bytes(),'Original owned row gate not confirmed/released')
    final=load(case/'host-final.json')
    need(final['Id']==starts[-1]['Id'] and not final['State']['Running'] and final['State']['ExitCode']==0,'Normal XA host did not shut down cleanly')
    logs=(out/(case.name+'-host-final-logs.stdout')).read_bytes()
    need(any(row.get('event')=='stopped' and row.get('clean') is True for row in map(json.loads,logs.splitlines())),'Normal XA stop event missing')
    need((case/'observations/producer-journal/branches.log').read_bytes()==b'SRMJNL01','Producer handled callback instead of normal host')
    need(checkpoint['producer_rm_shutdown'] is True,'Original producer did not report completed RM shutdown')
    original=subprocess.check_output(['git','-C',str(reg.ORACLE),'show',reg.PIN+':server/src/main/java/org/apache/seata/server/coordinator/DefaultCore.java'])
    need((out/'original-DefaultCore.java').read_bytes()==original,'Original TC terminal log source differs')
    tc=(case/'tc-stdout.log').read_bytes()
    need((('Commit' if commit else 'Rollback')+' branch transaction successfully, xid = '+checkpoint['xid']+' branchId = '+checkpoint['branch_id']).encode() in tc,'Normal XA original branch completion log missing')


def verify_binding_cases(out):
    artifacts=load(out/'binding-artifacts.json')
    for version in ['1.99','1.85']:
        artifact=artifacts[version]
        need(Path(artifact['path']).read_bytes()[:4]==b'\x7fELF' and sha(Path(artifact['path']))==artifact['sha256'],'Read-only XA binding executable differs')
        proof=load(out/('binding-'+version+'-observations/proof/readonly-xa-binding.json'))
        need(proof['tables_checked']==proof['extra_column_rejections']==proof['missing_table_rejections']==5 and proof['data_rows']==0 and proof['session_profile_rejections']==2,'Read-only XA binding matrix differs')
        state=load(out/('binding-'+version+'-started.json'));ended=load(out/('binding-'+version+'-ended.json'))
        need(state['State']['Running'] and state['State']['Pid']>0 and ended['Id']==state['Id'] and not ended['State']['Running'] and ended['State']['ExitCode']==0,'Actual XA binding process differs')
        rows=(out/('binding-'+version+'-commands.stdout')).read_bytes().splitlines()
        records=[row.split(b'\t',2) for row in rows]
        need(records and all(len(row)==3 for row in records),'Read-only XA binding SQL evidence missing')
        threads={row[0] for row in records if row[2]==b'SELECT @@server_uuid,DATABASE(),CAST(@@session.xa_detach_on_prepare AS SIGNED)'}
        need(len(threads)==28,'Read-only XA binding call count differs')
        need(not any(row[2].upper().startswith((b'COMMIT',b'XA ',b'INSERT ',b'UPDATE ',b'DELETE ',b'REPLACE ',b'CREATE ',b'ALTER ',b'DROP ',b'TRUNCATE ')) for row in records),'Read-only XA binding performed a write/control command')
        need(26<=sum(row[2].upper()==b'ROLLBACK' for row in records)<=28,'Read-only XA binding failed to roll back')
        cancelled=load(out/('binding-'+version+'-observations/proof/cancelled-xa-binding.json'))
        need(cancelled['metadata_wait_observed'] is True and cancelled['cancelled_calls']==2
             and len(set(cancelled['distinct_connections']))==2 and cancelled['post_cancel_binding_verified'] is True
             and cancelled['owned_sessions_after_close']==0,'Cancelled XA binding did not retire original connection')
