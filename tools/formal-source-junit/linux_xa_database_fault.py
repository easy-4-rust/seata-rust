"""Only stop the verified owned MySQL after original Prepare and before original End."""
import json


def restart_database(out,case,label,mode,db,tc,client,anchor,owner,image,command,inspect,sql,ready,wait,relay,auxiliary,save):
    assert mode in ['restart','crash']
    before={role:inspect(name) for role,name in [('mysql',db),('tc',tc),('client',client),('anchor',anchor)]}
    state=before['mysql']
    assert state['Image']==image and state['Config']['Labels']['seata.xa-linux.owner']==owner
    assert state['Id']==json.loads((out.parent/'mysql-started.json').read_bytes())['Id']
    mounts={value['Destination']:value for value in state['Mounts']}
    assert mounts['/var/lib/mysql']['RW'] and mounts['/var/lib/mysql']['Source'].replace('\\','/').lower()==str(case.parent/'data').replace('\\','/').lower()
    assert all(before[role]['HostConfig']['NetworkMode']=='container:'+before['anchor']['Id'] for role in ['mysql','tc','client'])
    assert state['State']['Running'] and state['State']['Pid']>0
    for value in before.values():assert value['Config']['Labels']['seata.xa-linux.owner']==owner and value['State']['Running']
    save(out/'database-before.json',before)
    with relay.lock:save(out/'pre-restart-proxy-events.json',list(relay.events))
    assert not any(row.get('payload_type') in [7,9] for row in relay.events)
    assert not (case/'proof/original-java-xa-end-result.json').exists()
    sql(label+'-uuid-before-restart','SELECT @@server_uuid')
    sql(label+'-native-before-restart',"SELECT command_type,argument FROM mysql.general_log WHERE command_type='Query' AND argument LIKE 'XA %' ORDER BY event_time,thread_id")
    stop=['docker','kill','--signal','KILL',state['Id']] if mode=='crash' else ['docker','stop','--time','20',state['Id']]
    command(label+'-database-stop',stop)
    stopped=inspect(db);save(out/'database-stopped.json',stopped)
    assert not stopped['State']['Running'] and stopped['State']['ExitCode']==(137 if mode=='crash' else 0)
    command(label+'-database-start',['docker','start',state['Id']])
    wait(ready,db,120)
    after={role:inspect(name) for role,name in [('mysql',db),('tc',tc),('client',client),('anchor',anchor)]}
    save(out/'database-after.json',after)
    assert after['mysql']['Id']==state['Id'] and after['mysql']['Mounts']==state['Mounts']
    assert after['mysql']['State']['Pid']!=state['State']['Pid']
    for role in ['tc','client','anchor']:
        assert after[role]['Id']==before[role]['Id'] and after[role]['State']['Running']
        assert after[role]['State']['Pid']==before[role]['State']['Pid']
        assert after[role]['State']['StartedAt']==before[role]['State']['StartedAt']
    statements={'uuid-after-restart':'SELECT @@server_uuid','prepared-after-restart':'XA RECOVER CONVERT XID',
        'business-after-restart':'SELECT id,v FROM xa_managed ORDER BY id',
        'branch-after-restart':'SELECT xid,branch_id,branch_type,status,resource_id FROM branch_table',
        'global-after-restart':'SELECT xid,status FROM global_table ORDER BY xid',
        'locks-after-restart':'SELECT COUNT(*) FROM lock_table',
        'control-after-restart':'SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_branch_v1',
        'auxiliary-after-restart':auxiliary}
    for name,statement in statements.items():sql(label+'-'+name,statement)
    with relay.lock:save(out/'post-restart-proxy-events.json',list(relay.events))
    assert not any(row.get('payload_type') in [7,9] for row in relay.events)
    assert not (case/'proof/original-java-xa-end-result.json').exists()
    sql(label+'-post-restart-log',"SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE TABLE mysql.general_log; SET GLOBAL general_log=ON")
    (case/'proof/database-resumed').write_bytes(b'resume-original-branch\n')
