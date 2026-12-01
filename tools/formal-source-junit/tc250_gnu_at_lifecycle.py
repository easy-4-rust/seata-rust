"""Actual GNU actor ownership, isolation, SIGKILL and unchanged second process."""
import http.client
import io
import json
from pathlib import Path
from verify_tc250_matrix import need,load
from tc250_gnu_service import UBUNTU
from tc250_host_recovery import TEST,TOKEN


def verify_lifecycle(packet,folder,case,artifacts,db,tc,owner,commands):
    label=case['folder'];version=case['version'];root=Path('D:/codex-builds')/('tc250-gnu-at-recovery-'+owner);work=root/label
    states={role:load(folder/(role+'-started.json')) for role in ['producer','host-one','host-two']}
    need(len({r['Id'] for r in states.values()})==3 and len({r['State']['Pid'] for r in states.values()})==3,'GNU AT independent actor container/kernel PIDs overlap')
    for role,state in states.items():
        need(state['Image']==UBUNTU and state['Config']['Labels']['seata.tc250.recovery.owner']==owner and state['State']['Running'] and state['State']['Pid']>0 and state['RestartCount']==0,'GNU AT actual actor image/owner/liveness differs')
        config=state['HostConfig'];need(config['NetworkMode']=='container:'+db['Id'] and config['ReadonlyRootfs'] and config['CapDrop']==['ALL'] and 'no-new-privileges' in config['SecurityOpt'] and state['Config']['User']=='65532:65532' and config['PidsLimit']==128 and config['Memory']==536870912,'GNU AT actual actor isolation differs')
        mounts={r['Destination']:r for r in state['Mounts']};extra='/runtime' if role=='producer' else '/config'
        need(set(mounts)=={'/artifacts','/journal',extra} and mounts['/artifacts']['RW'] is False and mounts['/journal']['RW'] is True and mounts[extra]['RW'] is (role=='producer'),'GNU AT actor writable mounts differ')
        need(Path(mounts['/artifacts']['Source']).resolve()==(root/'artifacts').resolve() and Path(mounts['/journal']['Source']).resolve()==(work/'journal').resolve() and Path(mounts[extra]['Source']).resolve()==(work/('observations' if role=='producer' else 'config')).resolve(),'GNU AT actor escaped original D/E mounts')
        command=load(folder/(role+'-command.json'));target='live_rm_host_recovery' if role=='producer' else 'seata-mysql-rm-host';artifact=artifacts[version+'-'+target]
        expected=['/artifacts/'+Path(artifact['path']).name]+([TEST,'--ignored','--exact','--nocapture'] if role=='producer' else ['--client-config','/config/client.json','--host-config','/config/host.json'])
        need(command['argv']==state['Config']['Cmd']==expected and command['sha256']==artifact['sha256'],'GNU AT original actor command/executable differs')
    producer=load(folder/'producer-command.json');env=dict(r.split('=',1) for r in states['producer']['Config']['Env'])
    need(all(env.get(k)==v for k,v in producer['environment'].items()) and env['SEATA_HOST_RECOVERY_OUT']=='/runtime' and env['SEATA_HOST_RECOVERY_JOURNAL']=='/journal/branches.log' and env['SEATA_MYSQL_PORT']=='3306' and env['SEATA_HOST_RECOVERY_DIRECTION']==case['direction'],'GNU AT producer handoff environment changed')
    killed=load(folder/'host-one-killed.json')['state'];before=load(folder/'host-one-before-kill.json')
    need(before['Id']==killed['Id']==states['host-one']['Id'] and before['State']['Pid']==states['host-one']['State']['Pid'] and before['State']['Running'] and not killed['State']['Running'] and killed['State']['ExitCode']==137 and not killed['State']['OOMKilled'],'GNU AT first host was not actually SIGKILLed')
    running=load(folder/'host-two-running.json');completed=load(folder/'host-two-completed.json');stopped=load(folder/'host-two-stopped.json')
    for state in [running,completed]:need(state['Id']==states['host-two']['Id'] and state['State']['Pid']==states['host-two']['State']['Pid'] and state['State']['StartedAt']==states['host-two']['State']['StartedAt'] and state['State']['Running'] and state['RestartCount']==0,'GNU AT restored branch used another second process')
    need(stopped['Id']==running['Id'] and not stopped['State']['Running'] and stopped['State']['ExitCode']==0 and not stopped['State']['OOMKilled'],'GNU AT second process did not cleanly exit')
    producer_end=load(folder/'producer-ended.json');need(producer_end['Id']==states['producer']['Id'] and not producer_end['State']['Running'] and producer_end['State']['ExitCode']==0 and not producer_end['State']['OOMKilled'],'GNU AT original producer did not exit successfully')
    for role,key in [('host-one','host_one'),('host-two','host_two')]:need(load(folder/(role+'-event.json'))==case[key] and case[key]['pid']==1 and case[key]['event']=='started','GNU AT original startup event differs')
    def observation(prefix):
        row,=[r for r in commands if r['label'].startswith(label+'-'+prefix+'-')];need(row['exit_code']==0,'GNU AT actual lifecycle command failed');return row,(packet/(row['label']+'.stdout')).read_bytes()
    for name,signal,role in [('sigkill','SIGKILL','host-one'),('sigterm','SIGTERM','host-two')]:
        row,raw=observation(name);need(row['argv']==['docker','kill','--signal',signal,states[role]['Name'].lstrip('/')],'GNU AT actual signal targeted another actor')
    for name,code,role in [('first-wait',b'137','host-one'),('second-wait',b'0','host-two'),('producer-wait',b'0','producer')]:
        row,raw=observation(name);need(raw.strip()==code and row['argv']==['docker','wait',states[role]['Name'].lstrip('/')],'GNU AT actual Docker wait target/exit differs')
    number=int(case['host_two']['address'].rsplit(':',1)[1]);row,raw=observation('listener-closed')
    need(raw.strip()==b'closed' and row['argv']==['docker','exec',tc['Name'].lstrip('/'),'bash','-c',f"if (echo >/dev/tcp/127.0.0.1/{number}) 2>/dev/null; then exit 1; fi; echo closed"],'GNU AT listener was not actually probed closed')
    logs=observation('host-two-logs')[1].splitlines();need(json.loads(logs[0])==case['host_two'] and json.loads(logs[-1])==dict(schema_version=1,event='stopped',clean=True),'GNU AT original host did not report clean shutdown')
    abandoned=load(folder/'abandoned-sessions.json');ids=abandoned['connection_ids'];need(abandoned['control_wait_observed'] is True and len(ids)==1 and type(ids[0]) is int and ids[0]>0,'GNU AT original SQL wait absent')
    waits=[r for r in commands if r['label'].startswith(label+'-control-wait-')];need(waits and all(r['exit_code']==0 for r in waits) and [int(x) for x in (packet/(waits[-1]['label']+'.stdout')).read_bytes().splitlines()]==ids and 'performance_schema.data_lock_waits' in waits[-1]['argv'][-1] and "l.OBJECT_NAME='seata_rs_at_branch_v1'" in waits[-1]['argv'][-1],'GNU AT actual control-row waiting session differs')
    retired=[r for r in commands if r['label'].startswith(label+'-abandoned-session-count-')];need(retired and retired[-1]['exit_code']==0 and (packet/(retired[-1]['label']+'.stdout')).read_bytes().strip()==b'0' and retired[-1]['argv'][-1]=='SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID IN ('+','.join(map(str,ids))+')','GNU AT old SQL session was not retired')
    row,raw=observation('actual-queries');queries=[]
    for line in raw.decode().splitlines():
        tid,kind,data=line.split('\t');queries.append((int(tid),kind,bytes.fromhex(data)))
    dml=[sql for _,kind,sql in queries if kind=='Execute' and sql.startswith((b'UPDATE rm_host_records',b'UPDATE `rm_host_records`',b'DELETE FROM rm_host_records',b'INSERT INTO rm_host_records'))]
    expected=[b'UPDATE rm_host_records SET v = 11 WHERE id = 1']
    if case['direction']=='rollback':expected.append(b'UPDATE `rm_host_records` SET `v` = 10 WHERE `id` = 1')
    need(dml==expected,'GNU AT business DML was replayed or compensated differently')
    for name,event in [('pending',case['host_one']),('rejected',case['host_two']),('completed',case['host_two'])]:
        number=int(event['address'].rsplit(':',1)[1]);row,raw=observation(name+'-metrics')
        script=f"exec 3<>/dev/tcp/127.0.0.1/{number}; printf 'GET /metrics HTTP/1.1\\r\\nHost: localhost\\r\\nAuthorization: Bearer {TOKEN}\\r\\nConnection: close\\r\\n\\r\\n' >&3; cat <&3"
        need(row['argv']==['docker','exec',tc['Name'].lstrip('/'),'bash','-c',script],'GNU AT metrics query targeted another endpoint')
        class BufferedSocket:
            def makefile(self,*args,**kwargs):return io.BytesIO(raw)
        response=http.client.HTTPResponse(BufferedSocket());response.begin()
        try:need(response.status==200 and response.read()==(folder/(name+'.metrics')).read_bytes(),'GNU AT derived metric body differs from actual authenticated HTTP response')
        finally:response.close()
