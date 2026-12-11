"""Independently audit pinned original Java XA classes, GNU TC and real MySQL evidence."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from urllib.parse import unquote, urlparse
import zipfile
from java250_rust_tc_tm import ROOT, JAVA, JAVAC, LIB, ARCHIVE
from java250_rust_tc_rm import CAFFEINE, CAFFEINE_SHA
from tc250_runtime import MYSQL, DRIVER, DRIVER_SHA, PREPARATION, schema_bytes
from tc250_client_oracle import verify as client_dependencies
from verify_tc_250_preparation import verify as verify_preparation
from tc_certificate_auth_audit import source
from java250_xa_verify import verify

UBUNTU='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


def load(path):return json.loads(path.read_bytes())


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    directories=[ROOT/p for p in sys.argv[1:]];assert len(directories)==2
    preparation=verify_preparation(PREPARATION);jars,client=client_dependencies()
    assert not subprocess.check_output(['git','diff','--name-only','f87d2681a3fff4b8631381096157269e735f2add','--','crates','server','third_party','Cargo.toml','Cargo.lock'],cwd=ROOT).strip()
    gnu=ROOT/'docs/phase-5/evidence/gnu-tc-shared-identity-20261211_104305_775ec636';assert source(gnu)==602
    artifacts=load(gnu/'artifacts.json');results=[];versions=set()
    expected_dependencies={str(p):sha(p) for p in [*sorted(LIB.glob('*.jar')),*jars,DRIVER,CAFFEINE]}
    assert len(expected_dependencies)==217 and sha(DRIVER)==DRIVER_SHA and sha(CAFFEINE)==CAFFEINE_SHA
    with tarfile.open(ARCHIVE,'r:gz') as archive:
        originals={m.name.removeprefix('apache-seata-2.5.0-incubating-src/'):archive.extractfile(m).read() for m in archive if m.isfile()}
    for out in directories:
        count=source(out);profile=load(out/'profile.json');version=profile['rust_version']
        assert version in ['1.99','1.85'] and version not in versions;versions.add(version)
        assert profile['java_version']=='2.5.0' and profile['transaction_mode']=='xa' and profile['java_tm_merge'] and profile['java_rm_merge']
        assert profile['jdk']==str(JAVA) and profile['jdk_sha256']==sha(JAVA) and '17.0.12' in (out/'java-version.stderr').read_text()
        assert profile['tc_platform']=='x86_64-unknown-linux-gnu' and profile['sdk_platform']=='windows'
        assert profile['tc_continuously_running'] and not profile['same_tc_container_restarted'] and profile['original_rm_process_preserved'] and not profile['rm_process_restarted']
        assert load(out/'result.json')['status']=='JAVA250_XA_INTEROP_EXECUTED_AWAITING_AUDIT' and not (out/'failure.json').exists()
        assert load(out/'original-client-dependencies.json')==client
        dependencies=load(out/'java-dependencies.json');assert {r['path']:r['sha256'] for r in dependencies}==expected_dependencies and len(dependencies)==217
        commands={r['label']:r for r in load(out/'commands.json')};actor_args=load(out/'java-actor-command.json')['argv']
        assert actor_args[0]==str(JAVA) and commands['javac']['argv'][0]==str(JAVAC)
        classpath=actor_args[actor_args.index('-cp')+1].split(';');work=Path(classpath[0]).parent
        assert classpath==list(map(str,[work/'classes',*jars,DRIVER,CAFFEINE,LIB/'*']))
        before=load(out/'java-classes-before.json');assert before==load(out/'java-classes-after.json')
        assert {p.relative_to(work/'classes').as_posix():sha(p) for p in (work/'classes').rglob('*') if p.is_file()}=={r['path']:r['sha256'] for r in before}
        assert any(r['path']=='Java250TcXaActor.class' for r in before)
        modules=load(out/'original-module-sources.json');assert len(modules)>1
        expected_names={name for name in originals if name=='tm/src/main/java/org/apache/seata/tm/DefaultTransactionManager.java' or name.startswith(('sqlparser/seata-sqlparser-druid/src/main/java/','sqlparser/seata-sqlparser-druid/src/main/resources/'))}
        assert {r['original'] for r in modules}==expected_names
        with zipfile.ZipFile(out/'original-module-sources.zip') as snapshot:
            assert set(snapshot.namelist())==expected_names
            for row in modules:
                assert snapshot.read(row['original'])==originals[row['original']]==Path(row['path']).read_bytes()
                assert sha(Path(row['path']))==row['sha256']
        origins={}
        for line in (out/'actor/origins.txt').read_text().splitlines():
            name,url=line.split('|');assert name not in origins
            path=unquote(urlparse(url).path).lstrip('/');origins[name]=Path(path)
        source_locations={
            'org.apache.seata.tm.DefaultTransactionManager':work/'classes',
            'org.apache.seata.rm.RMClient':jars[1],
            'org.apache.seata.rm.DefaultResourceManager':jars[1],
            'org.apache.seata.rm.DefaultRMHandler':jars[1],
            'org.apache.seata.rm.datasource.xa.DataSourceProxyXA':jars[0],
            'org.apache.seata.rm.datasource.xa.ConnectionProxyXA':jars[0],
            'org.apache.seata.rm.datasource.DataSourceManager':jars[0],
            'org.apache.seata.rm.datasource.xa.ResourceManagerXA':jars[0],
            'org.apache.seata.core.rpc.netty.RmNettyRemotingClient':LIB/'seata-core-2.5.0.jar',
            'org.apache.seata.sqlparser.druid.DruidDelegatingSQLRecognizerFactory':work/'classes',
            'com.alibaba.druid.sql.SQLUtils':LIB/'druid-1.2.20.jar',
            'com.mysql.cj.jdbc.Driver':DRIVER}
        assert origins==source_locations
        phase=load(out/'actor/commit-phase-one.json');pid=phase['pid'];assert load(out/'java-actor-exit.json')==dict(pid=pid,exit_code=0)
        assert 'JAVA250_ORIGINAL_XA_MYSQL_COMMIT_ROLLBACK_VERIFIED' in (out/'java-actor.stdout').read_text() and not (out/'java-actor.stderr').read_bytes()
        tc=load(out/'tc-artifact.json');original=artifacts[version]['host']
        assert tc['sha256']==original['sha256']==sha(Path(tc['path'])) and tc['compiler_marker']==original['compiler_marker'] and tc['reused_source_count']==602
        assert 'release: '+version+'.0' in (out/'rustc.stdout').read_text()
        config=load(out/'tc-config.json');credentials=config['credentials'];assert len(credentials)==2
        for credential in credentials:
            role=credential['role'];assert role in ['tm','rm'] and credential['client_id']=='java-'+role+'-instance'
            assert credential['application_id']=='java-sdk' and credential['group']=='interop' and credential['auth_mode']=='peer_certificate'
            assert credential['peer_certificate_sha256']==sha(work/'pki/client.der')
            assert credential['resources']==([] if role=='tm' else [dict(branch_type='xa',resource_id=phase['resource'])])
        assert {c['role'] for c in credentials}=={'tm','rm'}
        assert actor_args[-6:] == ['127.0.0.1',actor_args[-5],str(work/'pki'),str(work/'actor'),phase['resource'],'tc-store-owned-fixture-only']
        assert (out/'business-schema.sql').read_bytes()==(b'CREATE DATABASE business; USE business; CREATE TABLE orders(id BIGINT PRIMARY KEY,amount INT NOT NULL) ENGINE=InnoDB; INSERT INTO orders VALUES(1,100),(2,200);\n'+schema_bytes('script/client/at/db/mysql.sql'))
        generation=load(out/'tc-generation-0.json');state=generation['container'];cleanup=load(out/'cleanup.json')
        assert cleanup['removed'] and cleanup['tc_removed'] and cleanup['migration_removed']
        assert generation['pid_in_container']==1 and state['State']['Running'] and state['State']['Pid']>0
        assert state['Image']==UBUNTU and state['Config']['Labels']['seata.java250-xa-interop.owner']==cleanup['owner']
        assert state['Config']['Entrypoint']==['/b/seata-server'] and state['Config']['Cmd']==['run','/runtime/config.json']
        assert state['HostConfig']['ReadonlyRootfs'] and state['HostConfig']['NetworkMode'].startswith('container:')
        events=[json.loads(line) for line in (out/'tc.stdout').read_bytes().splitlines()]
        assert [e['event'] for e in events]==['ready','stopped'] and events[0]['pid']==1 and events[0]['address']==config['listen']
        missing={'tc-absence','mysql-absence'}
        assert all(r['exit_code']==0 for label,r in commands.items() if label not in missing) and all(commands[label]['exit_code']!=0 for label in missing)
        assert {label for label in commands if label.startswith('tc-start-')}=={'tc-start-0'} and not any(r['argv'][:2]==['docker','kill'] for r in commands.values())
        assert load(out/'tc-exit.json')['exit_code']==0
        mysql=load(out/'mysql-inspect.stdout')[0];assert mysql['Image']==MYSQL and mysql['Config']['Labels']['seata.java250-xa-interop']==cleanup['owner']
        bindings=mysql['HostConfig']['PortBindings'];assert actor_args[-5]==bindings['8091/tcp'][0]['HostPort']
        assert phase['resource']=='jdbc:mysql://127.0.0.1:'+bindings['3306/tcp'][0]['HostPort']+'/business'
        verified=verify(out);controls=load(out/'verifier-negative-controls.json')
        assert controls['kind']=='offline copied evidence only' and controls['all_rejected']
        assert len(controls['controls'])==19 and set(controls['controls'])=={'xa_branch_changed_to_at','wrong_branch_owner','invented_application_data','wrong_prepared_xa_id','extra_prepared_xa','business_visible_before_xa_commit','rollback_business_left_changed','derived_snapshot_mismatch','missing_xa_prepare','ordinary_commit_instead_of_xa','wrong_xa_terminal_decision','split_xa_prepare_connection','business_update_replayed','callback_changed_to_at','wrong_callback_branch','wrong_terminal_status','wrong_java_xa_format','go_combined_encoding_instead_of_java','swapped_tm_decisions_between_xids'}
        assert controls['tool_sha256']==sha(ROOT/'tools/formal-source-junit/java250_xa_controls.py')
        results.append(dict(path=out.relative_to(ROOT).as_posix(),rust_version=version,source_inputs=count,java_dependencies=217,original_module_files=len(modules),pid=pid,branches=verified['branches'],states=verified['states'],sql=verified['sql'],merged_frames=verified['merged_frames'],negative_controls=19))
    report=dict(status='JAVA250_XA_NATIVE_INTEROP_AUDITED',results=results,original_client_sources=client['matching_java_sources'],original_runtime_verification=preparation,containers_removed=6,rust_production_modified=False,java_sdk_sources_modified=False,whole_plan_complete=False,auditor_sha256=sha(Path(__file__)),wire_verifier_sha256=sha(ROOT/'tools/formal-source-junit/java250_xa_verify.py'))
    (directories[0]/'audit.json').write_bytes((json.dumps(report,indent=2)+'\n').encode());print(json.dumps(report))


if __name__=='__main__':main()
