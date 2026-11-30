"""Independently bind an actual owned MySQL interruption to the same original branch."""
import subprocess
from java_writer_jdbc_profile_tc import reg
from validate_linux_xa_original_tc import load, need


def verify_database(out,case,mode,checkpoint,frames,commit):
    label=case.name;owner=load(out/'result.json')['owner']
    before=load(case/'database-before.json');after=load(case/'database-after.json');stopped=load(case/'database-stopped.json')
    initial=load(out/'mysql-started.json');anchor=load(out/'network-anchor.json')
    for role in ['mysql','tc','client','anchor']:
        left=before[role];right=after[role]
        need(left['Id']==right['Id'] and left['Image']==right['Image']
             and left['Config']['Labels']['seata.xa-linux.owner']==right['Config']['Labels']['seata.xa-linux.owner']==owner
             and left['State']['Running'] and right['State']['Running'],'Database fault owned identity differs')
        if role=='mysql':
            need(left['Id']==initial['Id']==stopped['Id'] and left['Image']==initial['Image']
                 and left['Mounts']==right['Mounts']==initial['Mounts'],'Database restart changed original data binding')
            need(left['State']['Pid']>0 and right['State']['Pid']>0 and left['State']['Pid']!=right['State']['Pid']
                 and left['State']['StartedAt']!=right['State']['StartedAt'],'MySQL process did not actually restart')
        else:
            need(left['State']['Pid']>0 and left['State']['Pid']==right['State']['Pid']
                 and left['State']['StartedAt']==right['State']['StartedAt'],'Non-database process restarted')
    need(before['anchor']['Id']==anchor['Id'] and before['anchor']['State']['Pid']==anchor['State']['Pid'],'Stable network anchor changed')
    need(all(before[role]['HostConfig']['NetworkMode']==after[role]['HostConfig']['NetworkMode']=='container:'+anchor['Id'] for role in ['mysql','tc','client']),'Database fault namespace differs')
    need(not stopped['State']['Running'] and stopped['State']['ExitCode']==(137 if mode=='crash' else 0),'Requested database stop mode differs')
    commands=load(out/'commands.json')
    stop=['docker','kill','--signal','KILL',initial['Id']] if mode=='crash' else ['docker','stop','--time','20',initial['Id']]
    need(len([row for row in commands if row['label']==label+'-database-stop' and row['argv']==stop and row['exit_code']==0])==1
         and len([row for row in commands if row['label']==label+'-database-start' and row['argv']==['docker','start',initial['Id']] and row['exit_code']==0])==1,'Database interruption command differs')
    def fact(name):return (out/(label+'-'+name+'.stdout')).read_bytes().strip().replace(b'\r',b'')
    need(fact('uuid-before-restart')==fact('uuid-after-restart') and fact('uuid-before-restart'),'Original database UUID changed')
    pairs=[('prepared','prepared-after-restart'),('held-business','business-after-restart'),('held-branch','branch-after-restart'),
        ('held-global','global-after-restart'),('held-locks','locks-after-restart'),('held-control','control-after-restart'),('held-auxiliary','auxiliary-after-restart')]
    for left,right in pairs:need(fact(left)==fact(right),'Prepared database state changed across restart: '+left)
    need(fact('held-global')==(checkpoint['xid']+'\t1').encode(),'Original global was not Begin at database fault')
    proof=load(case/'observations/proof/before-database-restart.json')
    need(proof['mode']==mode and proof['xid']==checkpoint['xid'] and proof['branch_id']==checkpoint['branch_id']
         and proof['resource_id']==checkpoint['resource_id'] and proof['rust_process_id']==1,'Original paused Rust branch differs')
    events=load(case/'proxy-events.json');prefixes=[]
    for name in ['pre-restart-proxy-events.json','post-restart-proxy-events.json']:
        prefix=load(case/name);prefixes.append(prefix)
        need(prefix and events[:len(prefix)]==prefix and not any(row.get('payload_type') in [7,9] for row in prefix),'Global End preceded database recovery checkpoint')
    need(len(prefixes[1])>=len(prefixes[0]),'Restart observation order differs')
    end,=[row for row in frames if row['code'] in [7,9]]
    need(end['sequence']>prefixes[1][-1]['sequence'],'Original End was sent before checkpoint release')
    proxy=load(case/'proxy-result.json')
    need(not proxy['errors'] and proxy['field_translation'] is False and proxy['fault_injection'] is False,'Database fault transparent proxy differs')
    source=subprocess.check_output(['git','-C',str(reg.ORACLE),'show',reg.PIN+':server/src/main/java/org/apache/seata/server/coordinator/DefaultCore.java'])
    need((out/'original-DefaultCore.java').read_bytes()==source,'Original terminal log source differs')
    branch=('Commit' if commit else 'Rollback')+' branch transaction successfully, xid = '+checkpoint['xid']+' branchId = '+checkpoint['branch_id']
    global_log=('Committing global transaction is successfully done, xid = ' if commit else 'Rollback global transaction successfully, xid = ')+checkpoint['xid']+'.'
    logs=(case/'tc-stdout.log').read_bytes()
    need(branch.encode() in logs and global_log.encode() in logs,'Original TC branch/global completion logs differ')
