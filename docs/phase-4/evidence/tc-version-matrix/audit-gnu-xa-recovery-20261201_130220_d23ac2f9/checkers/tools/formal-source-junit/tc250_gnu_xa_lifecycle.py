"""Actual GNU XA ownership, kernel process continuity, signals and HTTP."""
import http.client
import io
import json
from pathlib import Path
from verify_tc250_matrix import need,load
from tc250_gnu_service import UBUNTU
from tc250_host_recovery import TOKEN


def verify_case(packet,folder,case,artifacts,commands):
    db=load(packet/'mysql-started.json');tc=load(packet/'tc-started.json');owner=tc['Config']['Labels']['seata.tc250.recovery.owner'];root=Path('D:/codex-builds')/('tc250-gnu-xa-recovery-'+owner);work=root/case['folder'];label=case['folder'];version=case['version']
    roles=['producer','host-one','host-two','host-three'];states={role:load(folder/(role+'-started.json')) for role in roles}
    need(len({r['Id'] for r in states.values()})==4 and len({r['State']['Pid'] for r in states.values()})==4,'GNU XA independent actor IDs/kernel PIDs overlap')
    for role,state in states.items():
        config=state['HostConfig'];need(state['Image']==UBUNTU and state['Config']['Labels']['seata.tc250.recovery.owner']==owner and state['State']['Running'] and state['State']['Pid']>0 and state['RestartCount']==0 and config['NetworkMode']=='container:'+db['Id'] and config['ReadonlyRootfs'] and config['CapDrop']==['ALL'] and 'no-new-privileges' in config['SecurityOpt'] and state['Config']['User']=='65532:65532' and config['PidsLimit']==128 and config['Memory']==536870912,'GNU XA actual actor owner/isolation differs')
        mounts={r['Destination']:r for r in state['Mounts']};need(not mounts['/artifacts']['RW'] and Path(mounts['/artifacts']['Source']).resolve()==(root/'artifacts').resolve(),'GNU XA actor executable mount differs')
        if role=='producer':need(set(mounts)=={'/artifacts','/seata-owned-runtime/xa'} and mounts['/seata-owned-runtime/xa']['RW'] and Path(mounts['/seata-owned-runtime/xa']['Source']).resolve()==(work/'xa').resolve(),'GNU XA producer output mount differs')
        else:need(set(mounts)=={'/artifacts','/journal','/config'} and not mounts['/config']['RW'] and mounts['/journal']['RW'] and Path(mounts['/config']['Source']).resolve()==(work/'config').resolve() and Path(mounts['/journal']['Source']).resolve()==(work/'journal').resolve(),'GNU XA host config/journal mounts differ')
        execution=load(folder/(role+'-command.json'));target='live_xa_host_producer' if role=='producer' else 'seata-mysql-rm-host';artifact=artifacts[version+'-'+target];test='original_java_tc_'+('commits' if case['direction']=='commit' else 'rolls_back')+'_managed_xa_original_branch';expected=['/artifacts/'+Path(artifact['path']).name]+([test,'--ignored','--exact','--nocapture'] if role=='producer' else ['--client-config','/config/client.json','--host-config','/config/host.json'])
        need(execution['argv']==state['Config']['Cmd']==expected and execution['sha256']==artifact['sha256'],'GNU XA actor executable or role differs')
        if role=='producer':
            env=dict(r.split('=',1) for r in state['Config']['Env']);need(all(env.get(k)==v for k,v in execution['environment'].items()) and env['SEATA_MYSQL_PORT']=='3306' and env['SEATA_XA_OUT']=='/seata-owned-runtime/xa','GNU XA producer environment differs')
        else:need(load(folder/(role+'-event.json'))==case[role.replace('-','_')] and case[role.replace('-','_')]['pid']==1 and case[role.replace('-','_')]['event']=='started','GNU XA actual startup event differs')
    before=load(folder/'host-one-before-kill.json');killed=load(folder/'host-killed.json')['state'];need(before['Id']==killed['Id']==states['host-one']['Id'] and before['State']['Pid']==states['host-one']['State']['Pid'] and before['State']['Running'] and not killed['State']['Running'] and killed['State']['ExitCode']==137 and not killed['State']['OOMKilled'],'GNU XA first host was not actually SIGKILLed')
    for suffix in ['running','completed']:
        row=load(folder/('host-two-'+suffix+'.json'));original=states['host-two'];need(row['Id']==original['Id'] and row['State']['Pid']==original['State']['Pid'] and row['State']['StartedAt']==original['State']['StartedAt'] and row['State']['Running'] and row['RestartCount']==0,'GNU XA original branch finished in another second host')
    for role in ['producer','host-two','host-three']:
        ended=load(folder/(role+'-ended.json'));need(ended['Id']==states[role]['Id'] and not ended['State']['Running'] and ended['State']['ExitCode']==0 and not ended['State']['OOMKilled'],'GNU XA actor did not exit successfully')
    need(b'test result: ok. 1 passed;' in (folder/'producer.stdout').read_bytes(),'GNU XA original producer did not complete assertions')
    def observation(prefix):
        row,=[r for r in commands if r['label'].startswith(label+'-'+prefix+'-')];need(row['exit_code']==0,'GNU XA lifecycle command failed');return row,(packet/(row['label']+'.stdout')).read_bytes()
    row,raw=observation('sigkill');need(row['argv']==['docker','kill','--signal','SIGKILL',states['host-one']['Name'].lstrip('/')],'GNU XA signal targeted another host')
    row,raw=observation('first-wait');need(raw.strip()==b'137' and row['argv']==['docker','wait',states['host-one']['Name'].lstrip('/')],'GNU XA actual killed host wait differs')
    row,raw=observation('producer-wait');need(raw.strip()==b'0' and row['argv']==['docker','wait',states['producer']['Name'].lstrip('/')],'GNU XA actual producer wait differs')
    for role in ['host-two','host-three']:
        name=states[role]['Name'].lstrip('/');row,raw=observation(role+'-sigterm');need(row['argv']==['docker','kill','--signal','SIGTERM',name],'GNU XA graceful signal target differs');row,raw=observation(role+'-wait');need(raw.strip()==b'0' and row['argv']==['docker','wait',name],'GNU XA actual clean wait differs')
        row,raw=observation(role+'-logs');lines=raw.splitlines();need(row['argv']==['docker','logs',name] and raw==(folder/(role+'.stdout')).read_bytes() and json.loads(lines[0])==case[role.replace('-','_')] and json.loads(lines[-1])==dict(schema_version=1,event='stopped',clean=True),'GNU XA clean stop log differs')
    gate=load(folder/'control-gate-command.json');need(load(folder/'control-gate-ended.json')==dict(pid=gate['pid'],exit_code=0),'GNU XA original gate did not cleanly exit')
    for filename,phase,role in [('pending','pending','host_one'),('reopened-pending','pending','host_two'),('completed','completed','host_two'),('reopened-completed','completed','host_three')]:
        number=int(case[role]['address'].rsplit(':',1)[1]);row,raw=observation(filename+'-metrics');script=f"exec 3<>/dev/tcp/127.0.0.1/{number}; printf 'GET /metrics HTTP/1.1\\r\\nHost: localhost\\r\\nAuthorization: Bearer {TOKEN}\\r\\nConnection: close\\r\\n\\r\\n' >&3; cat <&3";need(row['argv']==['docker','exec',tc['Name'].lstrip('/'),'bash','-c',script],'GNU XA metrics targeted another host')
        class BufferedSocket:
            def makefile(self,*args,**kwargs):return io.BytesIO(raw)
        response=http.client.HTTPResponse(BufferedSocket());response.begin()
        try:need(response.status==200 and response.read()==(folder/(filename+'.metrics')).read_bytes(),'GNU XA derived metrics differ from actual HTTP')
        finally:response.close()


def verify_cleanup(packet,commands):
    cleanup=load(packet/'cleanup.json');creates=[r for r in commands if r['argv'][:2]==['docker','create']];names={r['argv'][r['argv'].index('--name')+1] for r in creates};need(len(cleanup)==len(creates)==19 and {r['name'] for r in cleanup}==names and all(r['removed'] and r['remove_exit_code']==0 and r['probe_exit_code']!=0 for r in cleanup),'GNU XA owned resources not all removed')
