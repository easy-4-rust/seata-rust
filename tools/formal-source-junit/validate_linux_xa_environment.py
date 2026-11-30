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
    network_owner=db
    if result.get('database_faults'):
        network_owner=load(out/'network-anchor.json')
        need(network_owner['Image']=='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
             and network_owner['State']['Running'] and network_owner['State']['Pid']>0
             and network_owner['Config']['Labels']['seata.xa-linux.owner']==owner
             and network_owner['Config']['Entrypoint']==['sleep'] and network_owner['Config']['Cmd']==['infinity'], 'Stable network anchor differs')
        need(db['HostConfig']['NetworkMode']=='container:'+network_owner['Id'],'MySQL network anchor differs')
    need(tc['HostConfig']['NetworkMode']=='container:'+network_owner['Id'],'TC/MySQL Linux network namespace differs')
    dependencies=load(out/'java-dependencies.json');mounts={m['Destination']:m for m in tc['Mounts']}
    for destination,dependency in zip(['/seata-server.jar','/mysql-driver.jar'],dependencies):
        need(not mounts[destination]['RW'] and normalized(mounts[destination]['Source'])==normalized(dependency['path']),'Original Java readonly mount differs')
    need(mounts['/runtime']['RW'] and normalized(mounts['/runtime']['Source'])==normalized(work/'runtime'),'TC owned runtime mount differs')
    command=tc['Config']['Cmd']
    loader='-Dloader.path=/mysql-driver.jar'
    if result.get('tc_retry_guard'):
        import hashlib, zipfile
        from tc_retry_guard_overlay import SOURCE, PATCH, ACTOR, patched_source, sha as guard_sha
        from java_writer_jdbc_profile_tc import reg
        import subprocess
        binding=load(out/'tc-retry-guard-binding.json');mount=mounts['/tc-retry-guard.jar']
        need(result['unmodified_TC_gate_passed'] is False and binding['test_overlay_only'] is True
             and binding['pin']==reg.PIN and binding['original_jar_sha256']==reg.JAR_SHA, 'Experimental TC overlay scope differs')
        original=subprocess.check_output(['git','-C',str(reg.ORACLE),'show',reg.PIN+':'+SOURCE]);updated,patch=patched_source(original)
        need(binding['source_sha256']==hashlib.sha256(original).hexdigest()
             and binding['patched_source_sha256']==hashlib.sha256(updated).hexdigest()
             and PATCH.read_bytes()==patch and binding['patch_sha256']==guard_sha(PATCH) and binding['actor_sha256']==guard_sha(ACTOR), 'Experimental TC source patch differs')
        need(not mount['RW'] and normalized(mount['Source'])==normalized(binding['mounted_jar'])
             and guard_sha(Path(mount['Source']))==binding['jar_sha256'], 'Experimental TC overlay mount differs')
        with zipfile.ZipFile(binding['mounted_jar']) as archive:
            need(set(archive.namelist())==set(binding['classes'])
                 and all(hashlib.sha256(archive.read(name)).hexdigest()==digest for name,digest in binding['classes'].items()), 'Experimental TC overlay classes differ')
        need(set(binding['classes'])=={'org/apache/seata/server/session/SessionHolder.class','org/apache/seata/server/session/SessionHolder$NoArgsFunc.class','org/apache/seata/server/session/SessionHolder$1.class'}, 'Experimental TC overlay replaced unrelated classes')
        logs=(out/'tc-retry-class-load.log').read_bytes()
        need(b'org.apache.seata.server.session.SessionHolder source: file:/tc-retry-guard.jar' in logs,'Retry guard class was not actually loaded')
        loader='-Dloader.path=/tc-retry-guard.jar,/mysql-driver.jar'
    else:need(not (out/'tc-retry-guard-binding.json').exists(),'Undeclared TC overlay present')
    need(tc['Config']['Entrypoint']==['java'] and command[-5:]==['-cp','/seata-server.jar','org.springframework.boot.loader.launch.PropertiesLauncher','-h','127.0.0.1']
         and loader in command and '-Dspring.config.location=file:/runtime/application.yml' in command,'Original Java entrypoint differs')
    need((work/'runtime/application.yml').read_bytes()==(out/'application.yml').read_bytes(),'Retained TC configuration differs')
    commands=load(out/'commands.json')
    need(all(row['exit_code']==0 for row in commands),'Runtime command failed')
    cleanup=load(out/'cleanup.json')
    need(len(cleanup)==2+int(bool(result.get('database_faults')))+result['globals']+result.get('normal_host_containers',0)+result.get('binding_containers',0)+result.get('tls_refusal_containers',0)+result.get('tc_mtls_containers',0)+result.get('tc_refusal_containers',0)+result.get('permission_containers',0)+result.get('access_containers',0)+result.get('credential_refusal_containers',0)+result.get('certificate_refusal_containers',0)+result.get('certificate_probe_containers',0),'Owned runtime case coverage differs')
    for row in cleanup:
        need(any(c['argv']==['docker','rm',row['name']] and c['exit_code']==0 for c in commands),'Owned container removal missing')
    for version in ['1.99','1.85']:
        need(('rustc '+version+'.0').encode() in (out/('rustc-'+version+'.stdout')).read_bytes(),'Actual compiler version differs')
    print('Actual Linux TC/MySQL processes, original readonly JAR/driver mounts and cleanup verified')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);args=parser.parse_args()
    verify(args.packet);environment(args.packet)
