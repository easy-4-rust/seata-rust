"""Actual GNU TCC actors, signal/wait, authenticated HTTP and formal replay."""
import http.client
import io
from pathlib import Path
from verify_tc250_matrix import need,load
from tc250_gnu_service import UBUNTU
from tc250_host_recovery import TOKEN


def isolation(state,owner,network,live=True):
    need(state['Image']==UBUNTU and state['Config']['Labels']['seata.tc250.recovery.owner']==owner and state['RestartCount']==0,'GNU TCC actual actor image/owner differs')
    if live:need(state['State']['Running'] and state['State']['Pid']>0,'GNU TCC long-lived actor was not observed running')
    else:need(not state['State']['OOMKilled'] and (state['State']['Running'] or state['State']['ExitCode']==0),'GNU TCC short-lived replay failed before first inspect')
    config=state['HostConfig'];need(config['NetworkMode']==network and config['ReadonlyRootfs'] and config['CapDrop']==['ALL'] and 'no-new-privileges' in config['SecurityOpt'] and state['Config']['User']=='65532:65532','GNU TCC actual actor isolation differs')


def verify_case(packet,folder,case,artifacts,commands):
    owner=load(packet/'tc-started.json')['Config']['Labels']['seata.tc250.recovery.owner'];root=Path('D:/codex-builds')/('tc250-gnu-tcc-security-'+owner);work=root/case['folder'];db=load(packet/'mysql-started.json');tc=load(packet/'tc-started.json');version=case['version'];label=case['folder']
    recover=case['mode']=='recover';active='host-recovered' if recover else 'host';roles=['producer','host']+(['host-recovered'] if recover else []);states={role:load(folder/(role+'-started.json')) for role in roles}
    need(len({r['Id'] for r in states.values()})==len(roles) and len({r['State']['Pid'] for r in states.values()})==len(roles),'GNU TCC actor container/kernel PIDs overlap')
    for role,state in states.items():
        isolation(state,owner,'container:'+db['Id']);config=state['HostConfig'];need(config['PidsLimit']==128 and config['Memory']==536870912,'GNU TCC actor limits differ')
        mounts={r['Destination']:r for r in state['Mounts']};need(set(mounts)=={'/artifacts','/seata-owned-runtime','/seata-tls'} and mounts['/artifacts']['RW'] is False and mounts['/seata-owned-runtime']['RW'] is True and Path(mounts['/artifacts']['Source']).resolve()==(root/'artifacts').resolve() and Path(mounts['/seata-owned-runtime']['Source']).resolve()==work.resolve(),'GNU TCC actor escaped original mounts')
        need(not mounts['/seata-tls']['RW'] and Path(mounts['/seata-tls']['Source']).resolve()==(root/'tcc-client-tls').resolve() and {p.name for p in (root/'tcc-client-tls').iterdir()}=={'ca.pem','client.pem','client.key.pem'},'Secure TCC actor received wrong or server private TLS material')
        command=load(folder/(role+'-command.json'));artifact=artifacts[version+'-live_tcc_host'];test='original_tc_two_action_producer' if role=='producer' else 'serve_normal_tcc_host';expected=['/artifacts/'+Path(artifact['path']).name,test,'--ignored','--exact','--nocapture']
        need(command['argv']==state['Config']['Cmd']==expected and command['sha256']==artifact['sha256'],'GNU TCC actor executable/role differs')
        env=dict(r.split('=',1) for r in state['Config']['Env']);given=command['environment'];need(all(env.get(k)==v for k,v in given.items()) and given['SEATA_TCC_HOST_OUT']=='/seata-owned-runtime' and given['SEATA_XA_OUT']=='/seata-owned-runtime/xa' and given['SEATA_TCC_HOST_DIRECTION']==case['direction'] and given['SEATA_TCC_HOST_CONTEXT_REPORT']==case['policy'] and given['SEATA_MYSQL_PORT']=='3306','GNU TCC actor environment differs')
        if role!='producer':need(given['SEATA_TCC_HOST_ROLE']==role,'GNU TCC host role differs')
        expected='seata-mysql-fixture-only' if role=='producer' else '[tcc_rm_two-password]' if role=='host-recovered' else '[tcc_rm_one-password]'
        need(given['SEATA_MYSQL_PASSWORD']==expected,'Secure TCC actual role credential differs')
        if role=='producer':need(given['SEATA_TCC_WRITER_USER']=='tcc_tls_writer' and given['SEATA_TCC_WRITER_PASSWORD']=='[tcc_tls_writer-password]','Secure TCC producer lacks original writer credential')
        else:
            need('SEATA_TCC_WRITER_USER' not in given and 'SEATA_TCC_WRITER_PASSWORD' not in given,'Secure TCC RM received writer credentials')
            config=load(folder/(role+'-host-config.json'));need(config['database']['user']==('tcc_rm_two' if role=='host-recovered' else 'tcc_rm_one') and config['database']['tls']==dict(mode='verify_identity',ca_pem='/seata-tls/ca.pem',client_certificate_pem='/seata-tls/client.pem',client_private_key_pem='/seata-tls/client.key.pem'),'Secure TCC actual host principal/TLS configuration differs')
    if recover:
        before=load(folder/'host-before-kill.json');killed=load(folder/'host-killed.json')['state']
        need(before['Id']==killed['Id']==states['host']['Id'] and before['State']['Pid']==states['host']['State']['Pid'] and before['State']['Running'] and not killed['State']['Running'] and killed['State']['ExitCode']==137 and not killed['State']['OOMKilled'],'GNU TCC first host did not actually die by SIGKILL')
    for suffix in ['running','completed']:
        state=load(folder/(active+'-'+suffix+'.json'));original=states[active];need(state['Id']==original['Id'] and state['State']['Pid']==original['State']['Pid'] and state['State']['StartedAt']==original['State']['StartedAt'] and state['RestartCount']==0 and state['State']['Running'],'GNU TCC recovered branch used another host')
    for role in ['producer',active]:
        ended=load(folder/(role+'-ended.json'));need(ended['Id']==states[role]['Id'] and not ended['State']['Running'] and ended['State']['ExitCode']==0 and not ended['State']['OOMKilled'] and b'test result: ok. 1 passed;' in (folder/(role+'.stdout')).read_bytes(),'GNU TCC actor did not finish cleanly')
    runtime=folder/'runtime';need(load(runtime/'host-started.json')==case['host_one'] and load(runtime/(active+'-started.json'))==case['host_two'] and all(case[key]['pid']==1 for key in ['host_one','host_two']) and load(runtime/(active+'-stopped.json'))==dict(pid=1,shutdown_completed=True),'Secure TCC startup/stop events differ')
    need(not (runtime/'host-stopped.json').exists() if recover else not (runtime/'host-recovered-started.json').exists(),'Secure TCC normal/recovery lifecycle mixed')
    def observation(prefix):
        row,=[r for r in commands if r['label'].startswith(label+'-'+prefix+'-')];need(row['exit_code']==0,'GNU TCC lifecycle command failed');return row,(packet/(row['label']+'.stdout')).read_bytes()
    if recover:
        row,raw=observation('sigkill');need(row['argv']==['docker','kill','--signal','SIGKILL',states['host']['Name'].lstrip('/')],'Secure TCC signal targeted another actor')
        row,raw=observation('first-wait');need(raw.strip()==b'137' and row['argv']==['docker','wait',states['host']['Name'].lstrip('/')],'Secure TCC actual SIGKILL wait differs')
        gate=load(folder/'business-gate-command.json');ended=load(folder/'business-gate-ended.json');need(ended==dict(pid=gate['pid'],exit_code=0) and gate['argv'][:3]==['docker','exec','-i'] and db['Name'].lstrip('/') in gate['argv'],'Secure TCC original lock gate did not exit')
    for name,role in [('second-wait',active),('producer-wait','producer')]:
        row,raw=observation(name);need(raw.strip()==b'0' and row['argv']==['docker','wait',states[role]['Name'].lstrip('/')],'Secure TCC actual clean wait target differs')
    row,raw=observation('host-recovered-logs');need(row['argv']==['docker','logs',states[active]['Name'].lstrip('/')] and raw==(folder/(active+'.stdout')).read_bytes(),'Secure TCC actual clean host result differs')
    number=int(case['host_two']['probe'].rsplit(':',1)[1]);row,raw=observation('listener-closed');need(raw.strip()==b'closed' and row['argv']==['docker','exec',tc['Name'].lstrip('/'),'bash','-c',f"if (echo >/dev/tcp/127.0.0.1/{number}) 2>/dev/null; then exit 1; fi; echo closed"],'GNU TCC listener closure not actually observed')
    for name,event in ([('pending',case['host_one'])] if recover else [])+[('completed',case['host_two'])]:
        number=int(event['probe'].rsplit(':',1)[1]);row,raw=observation(name+'-metrics');script=f"exec 3<>/dev/tcp/127.0.0.1/{number}; printf 'GET /metrics HTTP/1.1\\r\\nHost: localhost\\r\\nAuthorization: Bearer {TOKEN}\\r\\nConnection: close\\r\\n\\r\\n' >&3; cat <&3"
        need(row['argv']==['docker','exec',tc['Name'].lstrip('/'),'bash','-c',script],'GNU TCC metrics targeted another endpoint')
        class BufferedSocket:
            def makefile(self,*args,**kwargs):return io.BytesIO(raw)
        response=http.client.HTTPResponse(BufferedSocket());response.begin()
        try:need(response.status==200 and response.read()==(folder/(name+'.metrics')).read_bytes(),'GNU TCC derived metric body differs from actual HTTP')
        finally:response.close()


def verify_replay(packet,folder,case,state,proof,artifacts,commands):
    owner=load(packet/'tc-started.json')['Config']['Labels']['seata.tc250.recovery.owner'];artifact=artifacts[case['version']+'-live_tcc_journal_replay'];started=proof['started'];ended=proof['ended'];isolation(started,owner,'none',live=False)
    expected=['/test','formal_store_reopens_original_tcc_identities_without_writes','--ignored','--exact','--nocapture'];need(proof['argv']==started['Config']['Cmd']==expected and proof['sha256']==artifact['sha256'] and proof['exit_code']==0 and ended['Id']==started['Id'] and not ended['State']['Running'] and ended['State']['ExitCode']==0 and not ended['State']['OOMKilled'],'GNU TCC formal replay executable/lifecycle differs')
    mounts={r['Destination']:r for r in started['Mounts']};root=Path('D:/codex-builds')/('tc250-gnu-tcc-security-'+owner)/case['folder']/('replay-'+state.lower());need(set(mounts)=={'/test','/seata-owned-runtime'} and not mounts['/test']['RW'] and mounts['/seata-owned-runtime']['RW'] and Path(mounts['/test']['Source']).resolve()==Path(artifact['path']).resolve() and Path(mounts['/seata-owned-runtime']['Source']).resolve()==root.resolve(),'GNU TCC replay used another journal/executable')
    env=dict(r.split('=',1) for r in started['Config']['Env']);need(proof['environment']==dict(SEATA_TCC_REPLAY_OUT='/seata-owned-runtime',SEATA_TCC_REPLAY_STATE=state,SEATA_TCC_REPLAY_PHASE='Commit' if case['direction']=='commit' else 'Rollback') and all(env.get(k)==v for k,v in proof['environment'].items()),'GNU TCC replay state/direction differs')
    for suffix,expected_argv in [('wait',['docker','wait',started['Name'].lstrip('/')]),('', ['docker','logs',started['Name'].lstrip('/')])]:
        prefix=case['folder']+'-formal-'+state.lower()+('-wait' if suffix else '')+'-';rows=[r for r in commands if r['label'].startswith(prefix) and r['argv']==expected_argv];need(len(rows)==1 and rows[0]['exit_code']==0,'GNU TCC formal replay command absent');raw=(packet/(rows[0]['label']+'.stdout')).read_bytes();need(raw.strip()==b'0' if suffix else b'test result: ok. 1 passed;' in raw,'GNU TCC formal replay did not execute successfully')


def verify_cleanup(packet,owner,commands):
    cleanup=load(packet/'cleanup.json');creates=[r for r in commands if r['argv'][:2]==['docker','create']];names={r['argv'][r['argv'].index('--name')+1] for r in creates}
    need(len(cleanup)==len(creates)==79 and {r['name'] for r in cleanup}==names and all(r['removed'] and r['remove_exit_code']==0 and r['probe_exit_code']!=0 for r in cleanup),'GNU TCC owned containers not all removed')
