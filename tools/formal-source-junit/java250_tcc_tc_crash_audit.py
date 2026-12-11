"""Independently audit pinned original Java TCC classes, GNU TC and real MySQL evidence."""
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
from java250_tcc_tc_crash_verify import verify

UBUNTU='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


def load(path):return json.loads(path.read_bytes())


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    directories=[ROOT/p for p in sys.argv[1:]];assert len(directories)==2
    preparation=verify_preparation(PREPARATION);jars,client=client_dependencies()
    assert not subprocess.check_output(['git','diff','--name-only','a24aa10d854c27cb963387501820fc2be471d532','--','crates','server','third_party','Cargo.toml','Cargo.lock'],cwd=ROOT).strip()
    gnu=ROOT/'docs/phase-5/evidence/gnu-tc-legacy-report-20261211_144700_3ce78bbc';assert source(gnu)==604
    artifacts=load(gnu/'artifacts.json');results=[];versions=set()
    manifest=load(ROOT/'tools/formal-source-junit/java250_tcc_dependencies.json')
    additions=[Path(next(r['path'] for r in a['files'] if r['name']==a['artifact']+'-'+a['version']+'.jar')) for a in manifest['artifacts']]
    expected_dependencies={str(p):sha(p) for p in [*sorted(LIB.glob('*.jar')),*jars,DRIVER,CAFFEINE,*additions]}
    assert len(expected_dependencies)==223 and sha(DRIVER)==DRIVER_SHA and sha(CAFFEINE)==CAFFEINE_SHA
    with tarfile.open(ARCHIVE,'r:gz') as archive:
        originals={m.name.removeprefix('apache-seata-2.5.0-incubating-src/'):archive.extractfile(m).read() for m in archive if m.isfile()}
    matched=0
    for a in manifest['artifacts']:
        for item in a['files']:
            raw=Path(item['path']).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==item['sha256'] and hashlib.sha1(raw).hexdigest()==item['sha1']
            assert Path(item['path']+'.sha1').read_text().strip().split()[0]==item['sha1']
            assert item['checksum_url']==item['url']+'.sha1'
        if a['module']:
            jar=Path(next(r['path'] for r in a['files'] if r['name'].endswith('-sources.jar')))
            with zipfile.ZipFile(jar) as z:
                assert {n for n in z.namelist() if n.endswith('.java')}=={r['path'] for r in a['matching_java_sources']}
                for r in a['matching_java_sources']:assert z.read(r['path'])==originals[r['original']]
            matched+=len(a['matching_java_sources'])
    assert matched==91 and b'<spring-framework.version>5.3.39</spring-framework.version>' in originals['build/pom.xml']
    assert b'<bytebuddy.version>1.14.15</bytebuddy.version>' in originals['dependencies/pom.xml']
    for out in directories:
        assert load(out/'additional-dependencies.json')==manifest
        count=source(out);profile=load(out/'profile.json');version=profile['rust_version']
        assert version in ['1.99','1.85'] and version not in versions;versions.add(version)
        assert profile['java_version']=='2.5.0' and profile['transaction_mode']=='tcc' and profile['java_tm_merge'] and profile['java_rm_merge']
        assert profile['jdk']==str(JAVA) and profile['jdk_sha256']==sha(JAVA) and '17.0.12' in (out/'java-version.stderr').read_text()
        assert profile['tc_platform']=='x86_64-unknown-linux-gnu' and profile['sdk_platform']=='windows'
        assert not profile['tc_continuously_running'] and profile['same_tc_container_restarted'] and profile['original_rm_process_preserved'] and not profile['rm_process_restarted']
        assert load(out/'result.json')['status']=='JAVA250_TCC_TC_CRASH_EXECUTED_AWAITING_AUDIT' and not (out/'failure.json').exists()
        assert load(out/'original-client-dependencies.json')==client
        dependencies=load(out/'java-dependencies.json');assert {r['path']:r['sha256'] for r in dependencies}==expected_dependencies and len(dependencies)==223
        commands={r['label']:r for r in load(out/'commands.json')};actor_args=load(out/'java-actor-command.json')['argv']
        assert actor_args[0]==str(JAVA) and commands['javac']['argv'][0]==str(JAVAC)
        classpath=actor_args[actor_args.index('-cp')+1].split(';');work=Path(classpath[0]).parent
        assert classpath==list(map(str,[work/'classes',*additions,*jars,DRIVER,CAFFEINE,LIB/'*']))
        before=load(out/'java-classes-before.json');assert before==load(out/'java-classes-after.json')
        assert {p.relative_to(work/'classes').as_posix():sha(p) for p in (work/'classes').rglob('*') if p.is_file()}=={r['path']:r['sha256'] for r in before}
        assert any(r['path']=='Java250TcTccCrashActor.class' for r in before)
        modules=load(out/'original-module-sources.json');assert len(modules)>1
        expected_names={name for name in originals if name in ['tm/src/main/java/org/apache/seata/tm/DefaultTransactionManager.java','spring/src/main/java/org/apache/seata/rm/fence/SpringFenceHandler.java'] or name.startswith(('sqlparser/seata-sqlparser-druid/src/main/java/','sqlparser/seata-sqlparser-druid/src/main/resources/'))}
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
            'org.apache.seata.integration.tx.api.util.ProxyUtil':additions[1],
            'org.apache.seata.rm.tcc.interceptor.TccActionInterceptorHandler':additions[0],
            'org.apache.seata.rm.tcc.TCCResourceManager':additions[0],
            'org.apache.seata.rm.fence.SpringFenceHandler':work/'classes',
            'org.apache.seata.integration.tx.api.fence.DefaultCommonFenceHandler':additions[1],
            'org.apache.seata.rm.tcc.api.BusinessActionContextUtil':additions[1],
            'org.apache.seata.core.rpc.netty.RmNettyRemotingClient':LIB/'seata-core-2.5.0.jar',
            'com.alibaba.druid.sql.SQLUtils':LIB/'druid-1.2.20.jar',
            'com.mysql.cj.jdbc.Driver':DRIVER}
        assert origins==source_locations
        assert 'ByteBuddy' in (out/'actor/proxy-class.txt').read_text()
        phase=load(out/'actor/commit-phase-one.json');pid=phase['pid'];assert load(out/'java-actor-exit.json')==dict(pid=pid,exit_code=0)
        assert b'JAVA250_ORIGINAL_TCC_TC_CRASH_RECOVERED' in (out/'java-actor.stdout').read_bytes() and not (out/'java-actor.stderr').read_bytes()
        tc=load(out/'tc-artifact.json');original=artifacts[version]['host']
        assert tc['sha256']==original['sha256']==sha(Path(tc['path'])) and tc['compiler_marker']==original['compiler_marker'] and tc['reused_source_count']==604
        assert 'release: '+version+'.0' in (out/'rustc.stdout').read_text()
        config=load(out/'tc-config.json');credentials=config['credentials'];assert len(credentials)==2
        assert config['budgets']['io_timeout_ms']==15000 and config['retry']==dict(base_ms=1000,maximum_ms=5000,maximum_attempts=64,concurrent=2,batch_size=8,interval_ms=20)
        for credential in credentials:
            role=credential['role'];assert role in ['tm','rm'] and credential['client_id']=='java-'+role+'-instance'
            assert credential['application_id']=='java-sdk' and credential['group']=='interop' and credential['auth_mode']=='peer_certificate'
            assert credential['peer_certificate_sha256']==sha(work/'pki/client.der')
            assert credential['resources']==([] if role=='tm' else [dict(branch_type='tcc',resource_id=phase['resource'])])
        assert {c['role'] for c in credentials}=={'tm','rm'}
        assert actor_args[-6:] == ['127.0.0.1',actor_args[-5],str(work/'pki'),str(work/'actor'),actor_args[-2],'tc-store-owned-fixture-only']
        from go_tcc_schema import schema
        assert (out/'business-schema.sql').read_bytes()==schema()
        generation=load(out/'tc-generation-0.json');state=generation['container'];cleanup=load(out/'cleanup.json')
        assert cleanup['removed'] and cleanup['tc_removed'] and cleanup['migration_removed']
        assert generation['pid_in_container']==1 and state['State']['Running'] and state['State']['Pid']>0
        assert state['Image']==UBUNTU and state['Config']['Labels']['seata.java250-tcc-tc-crash.owner']==cleanup['owner']
        assert state['Config']['Entrypoint']==['/b/seata-server'] and state['Config']['Cmd']==['run','/runtime/config.json']
        assert state['HostConfig']['ReadonlyRootfs'] and state['HostConfig']['NetworkMode'].startswith('container:')
        events=[json.loads(line) for line in (out/'tc.stdout').read_bytes().splitlines()]
        assert [e['event'] for e in events]==['ready','ready','ready','stopped'] and events[0]['pid']==1 and events[0]['address']==config['listen']
        missing={'tc-absence','mysql-absence'}
        assert all(r['exit_code']==0 for label,r in commands.items() if label not in missing) and all(commands[label]['exit_code']!=0 for label in missing)
        assert {label for label in commands if label.startswith('tc-start-')}=={'tc-start-0','tc-start-1','tc-start-2'} and sum(r['argv'][:2]==['docker','kill'] for r in commands.values())==2
        assert load(out/'tc-exit.json')['exit_code']==0
        mysql=load(out/'mysql-inspect.stdout')[0];assert mysql['Image']==MYSQL and mysql['Config']['Labels']['seata.java250-tcc-tc-crash']==cleanup['owner']
        bindings=mysql['HostConfig']['PortBindings'];assert actor_args[-5]==bindings['8091/tcp'][0]['HostPort']
        assert actor_args[-2]=='jdbc:mysql://127.0.0.1:'+bindings['3306/tcp'][0]['HostPort']+'/business'
        verified=verify(out);controls=load(out/'verifier-negative-controls.json')
        assert controls['kind']=='offline copied evidence only' and controls['all_rejected']
        assert len(controls['controls'])==34 and len(set(controls['controls']))==34
        assert {'default_at_report_rewritten_to_tcc','swapped_tm_decisions_between_xids','fence_and_business_separate_transactions','persisted_receipt_lost','dropped_response_was_actually_delivered','missing_duplicate_fence_read','pending_retry_attempt_erased','graceful_signal_claimed_sigkill','restart_keeps_old_kernel_pid','unknown_tm_outcome_claimed_acknowledged','offline_persisted_context_rewritten'} <= set(controls['controls'])
        assert controls['tool_sha256']==sha(ROOT/'tools/formal-source-junit/java250_tcc_tc_crash_controls.py')
        results.append(dict(path=out.relative_to(ROOT).as_posix(),rust_version=version,source_inputs=count,java_dependencies=223,original_module_files=len(modules),pid=pid,branches=verified['branches'],states=verified['states'],sql=verified['sql'],merged_frames=verified['merged_frames'],unknown_tm_outcomes=verified['unknown_tm_outcomes'],task_attempts=verified['task_attempts'],crashes=verified['crashes'],duplicate_fence_transactions=verified['duplicate_fence_transactions'],negative_controls=34))
    failures=[]
    for name in ['java250-tcc-tc-crash-20261211_151706_76b348f1','java250-tcc-tc-crash-20261211_151749_17d7cd9d']:
        failed=ROOT/'docs/phase-5/evidence'/name;records=load(failed/'source-inputs.json');changed=set()
        with zipfile.ZipFile(failed/'source-inputs.zip') as z:
            assert set(z.namelist())=={r['path'] for r in records}
            for r in records:
                raw=z.read(r['path']);assert hashlib.sha256(raw).hexdigest()==r['sha256']
                if raw!=(ROOT/r['path']).read_bytes():changed.add(r['path'])
        assert changed=={'tools/formal-source-junit/Java250TcTccCrashActor.java','tools/formal-source-junit/java250_tcc_tc_crash.py','docs/phase-5/java250-tcc-tc-crash-contract.md'}
        assert load(failed/'failure.json')['message']=='TC original callback retry not observed' and load(failed/'java-actor-exit.json')['exit_code']!=0
        assert load(failed/'cleanup.json')['removed'] and load(failed/'cleanup.json')['tc_removed']
        assert load(failed/'actor/commit-decision-returned.json')['unknown_outcome'] is True
        failures.append(dict(path=name,kind='owned observation fixture queried before original 60-second first reconnect; not a recovery pass'))
    source_rows=[];source_names=['core/src/main/java/org/apache/seata/core/rpc/netty/AbstractNettyRemotingClient.java','core/src/main/java/org/apache/seata/core/rpc/netty/NettyClientChannelManager.java']
    with zipfile.ZipFile(directories[0]/'original-reconnect-sources.zip','w',zipfile.ZIP_DEFLATED) as z:
        for name in source_names:
            raw=originals[name];z.writestr(name,raw);source_rows.append(dict(path=name,sha256=hashlib.sha256(raw).hexdigest()))
    original=originals[source_names[0]]
    assert b'SCHEDULE_DELAY_MILLS = 60 * 1000L' in original and b'SCHEDULE_INTERVAL_MILLS = 10 * 1000L' in original
    report=dict(original_reconnect_source_files=source_rows,first_reconnect_delay_ms=60000,reconnect_period_ms=10000,failed_probes=failures,status='JAVA250_TCC_TC_CRASH_INTEROP_AUDITED',results=results,original_client_sources=client['matching_java_sources']+matched,original_runtime_verification=preparation,containers_removed=6,rust_production_modified=False,java_sdk_sources_modified=False,whole_plan_complete=False,auditor_sha256=sha(Path(__file__)),wire_verifier_sha256=sha(ROOT/'tools/formal-source-junit/java250_tcc_tc_crash_verify.py'))
    (directories[0]/'audit.json').write_bytes((json.dumps(report,indent=2)+'\n').encode());print(json.dumps(report))


if __name__=='__main__':main()
