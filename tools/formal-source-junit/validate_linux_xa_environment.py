"""Post-run review of the actual TC/MySQL image, mounts and command closure."""
import argparse
from pathlib import Path
from validate_linux_xa_original_tc import load, need, verify

MYSQL='sha256:a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902'
JRE='sha256:541b08fc7f494edf14e436ff6bfb55767e4a115c87bfc547b8c5de957b58737f'


def normalized(value):
    return str(value).replace('\\','/').lower()


def environment(out):
    result=load(out/'result.json');owner=result['owner'];work=Path(result['work'])
    db=load(out/'mysql-started.json');tc=load(out/'tc-started.json')
    for state,image in [(db,MYSQL),(tc,JRE)]:
        need(state['Image']==image and state['State']['Running'] and state['State']['Pid']>0
             and state['Config']['Labels']['seata.xa-linux.owner']==owner,'Linux service image/process differs')
    db_mounts={m['Destination']:m for m in db['Mounts']}
    need(db_mounts['/var/lib/mysql']['RW'] and normalized(db_mounts['/var/lib/mysql']['Source'])==normalized(work/'data'), 'Owned MySQL data mount differs')
    need(tc['HostConfig']['NetworkMode']=='container:'+db['Id'],'TC/MySQL Linux network namespace differs')
    dependencies=load(out/'java-dependencies.json');mounts={m['Destination']:m for m in tc['Mounts']}
    for destination,dependency in zip(['/seata-server.jar','/mysql-driver.jar'],dependencies):
        need(not mounts[destination]['RW'] and normalized(mounts[destination]['Source'])==normalized(dependency['path']),'Original Java readonly mount differs')
    need(mounts['/runtime']['RW'] and normalized(mounts['/runtime']['Source'])==normalized(work/'runtime'),'TC owned runtime mount differs')
    command=tc['Config']['Cmd']
    need(tc['Config']['Entrypoint']==['java'] and command[-5:]==['-cp','/seata-server.jar','org.springframework.boot.loader.launch.PropertiesLauncher','-h','127.0.0.1']
         and '-Dloader.path=/mysql-driver.jar' in command and '-Dspring.config.location=file:/runtime/application.yml' in command,'Original Java entrypoint differs')
    need((work/'runtime/application.yml').read_bytes()==(out/'application.yml').read_bytes(),'Retained TC configuration differs')
    commands=load(out/'commands.json')
    need(all(row['exit_code']==0 for row in commands),'Runtime command failed')
    cleanup=load(out/'cleanup.json')
    need(len(cleanup)==2+result['globals'],'Owned runtime case coverage differs')
    for row in cleanup:
        need(any(c['argv']==['docker','rm',row['name']] and c['exit_code']==0 for c in commands),'Owned container removal missing')
    for version in ['1.99','1.85']:
        need(('rustc '+version+'.0').encode() in (out/('rustc-'+version+'.stdout')).read_bytes(),'Actual compiler version differs')
    print('Actual Linux TC/MySQL processes, original readonly JAR/driver mounts and cleanup verified')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);args=parser.parse_args()
    verify(args.packet);environment(args.packet)
