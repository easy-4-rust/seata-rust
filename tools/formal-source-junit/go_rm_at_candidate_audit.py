"""Audit the unpatched original Go AT cohort, physical transactions and retained regression baseline."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from tc_certificate_auth_audit import source
from tc250_runtime import MYSQL, schema_bytes
from go_rm_at_wire_verify import verify
from go_heartbeat_future_audit import verify as heartbeat_tdd_verify

ROOT=Path(__file__).resolve().parents[2]
BASE='ce1c1b0494d8ba999619c1ca702f7fb5cefe2290'
ARCHIVE_SHA='a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'
def load(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,value):p.write_bytes((json.dumps(value,indent=2)+'\n').encode())


def main():
    proof=(ROOT/sys.argv[1]).resolve();tdd=heartbeat_tdd_verify(proof)
    manifest=load(proof/'patch-manifest.json');patched_file=manifest['files'][0]
    directories=[ROOT/p for p in sys.argv[2:]];assert len(directories)==2
    assert not subprocess.check_output(['git','diff','--name-only',BASE,'--','crates','server','third_party','Cargo.toml','Cargo.lock'],cwd=ROOT).strip()
    regression=ROOT/'docs/phase-5/evidence/gnu-tc-shared-identity-20261211_104305_775ec636'
    prior=load(regression/'audit.json');assert prior['status']=='TC_EXPLICIT_SHARED_IDENTITY_AND_SDK_REGRESSION_AUDITED'
    assert prior['baseline']=='79670430dba9f5a0c529543370e2eb8313a28542' and len(prior['sdk'])==10
    # 复用的是执行源码仍逐字节相同的运行记录；本增量没有重跑这些运行时用例。
    reused=[regression,ROOT/'docs/phase-5/evidence/mysql-tc-shared-identity-20261211_104128_394f5db9']+[ROOT/row['path'] for row in prior['sdk']]
    regression_inputs=[dict(path=p.relative_to(ROOT).as_posix(),sources=source(p)) for p in reused]
    ddl=b'CREATE DATABASE business; USE business; CREATE TABLE orders(id BIGINT PRIMARY KEY,amount INT NOT NULL) ENGINE=InnoDB; INSERT INTO orders VALUES(1,100),(2,200);\n'+schema_bytes('script/client/at/db/mysql.sql')
    versions=set();results=[]
    for directory in directories:
        count=source(directory);profile=load(directory/'profile.json');version=profile['rust_version']
        assert version in ['1.99','1.85'] and version not in versions;versions.add(version)
        assert profile['go_pin']=='82570d905919c1c66bb025a3a5979f25390de498' and profile['original_go_unmodified'] is False and profile['compatibility_patches']==[manifest['patch']]
        assert profile['heartbeat_candidate'] and ROOT/profile['tdd_evidence']==proof
        assert profile['original_rm_actual_mysql'] and profile['rm_report_success_config'] is False and profile['undo_serializer']=='json'
        assert profile['at_pool_max_open']==profile['tm_end_retry_count']==1
        assert (directory/'business-schema.sql').read_bytes()==ddl
        sdk_profile=load(directory/'actor/sdk-profile.json')
        assert sdk_profile==dict(rm_report_success_config=False,undo_serializer='json',at_pool_max_open=1,tm_commit_retry_count=1,tm_rollback_retry_count=1,getty_reconnect_interval=1000000000,getty_cron_period_ns=250000000,getty_wait_timeout_ns=100000000,getty_max_msg_len=65536)
        assert sha(directory/'original-go.tar.gz')==ARCHIVE_SHA
        before=load(directory/'go-source-before.json');assert before==load(directory/'go-source-after.json') and len(before)==845
        artifact=load(directory/'go-artifact.json');executable=Path(artifact['path']);assert sha(executable)==artifact['sha256']
        assert artifact['compiler_sha256']==sha(Path('C:/Program Files/Go/bin/go.exe'))
        cohort=executable.parent/'source';expected={};sums=set()
        with tarfile.open(directory/'original-go.tar.gz','r:gz') as archive:
            for member in archive:
                if not member.isfile():continue
                name='/'.join(member.name.split('/')[1:]);raw=archive.extractfile(member).read()
                digest=hashlib.sha256(raw).hexdigest()
                if name==patched_file['path']:
                    assert digest==patched_file['parent_sha256'] and sha(cohort/name)==patched_file['patched_sha256']
                    expected[name]=patched_file['patched_sha256']
                else:
                    assert raw==(cohort/name).read_bytes();expected[name]=digest
                if name=='go.sum':sums=set(raw.decode().splitlines())
        assert expected=={row['path']:row['sha256'] for row in before}
        assert sum(n.endswith('.go') or n in ['go.mod','go.sum'] for n in expected)==714
        owned='tools/rust-tc-rm-at-actor/main.go'
        assert {p.relative_to(cohort).as_posix() for p in cohort.rglob('*') if p.is_file()}==set(expected)|{owned}
        assert (cohort/owned).read_bytes()==(ROOT/'tools/formal-source-junit/GoTcRmAtActor.go').read_bytes()
        info=(directory/'go-build-info.stdout').read_text()
        for line in info.splitlines():
            fields=line.split()
            if len(fields)==4 and fields[0] in ['dep','=>']:assert ' '.join(fields[1:]) in sums
        assert 'CGO_ENABLED=0' in info and 'GOOS=windows' in info and 'go1.25.3' in (directory/'go-version.stdout').read_text()
        assert 'release: '+version+'.0' in (directory/'rustc.stdout').read_text()
        tc=load(directory/'tc-artifact.json');assert tc['source_commit']==BASE and sha(Path(tc['path']))==tc['sha256']
        config=load(directory/'tc-config.json');credentials=config['credentials'];assert len(credentials)==1
        credential=credentials[0];assert credential['role']=='rm' and credential['allow_tm'] is True and credential['client_id']=='go-shared-instance'
        assert credential['peer_certificate_sha256']==sha(executable.parent/'pki/client.der')
        phase=load(directory/'actor/commit-phase-one.json');assert credential['resources']==[dict(branch_type='at',resource_id=phase['resource'])]
        for name in ['go-actor','bridge','tc']:assert load(directory/(name+'-exit.json'))['exit_code']==0
        assert 'ORIGINAL_GO_RM_MYSQL_AT_COMMIT_ROLLBACK_VERIFIED' in (directory/'go-actor.stdout').read_text() and not (directory/'go-actor.stderr').read_bytes()
        assert [json.loads(line)['event'] for line in (directory/'tc.stdout').read_bytes().splitlines()]==['ready','stopped']
        inspection=load(directory/'mysql-inspect.stdout')[0];cleanup=load(directory/'cleanup.json')
        assert inspection['Image']==MYSQL and inspection['Config']['Labels']['seata.go-rust-rm-at-candidate']==cleanup['owner'] and cleanup['removed'] is True
        commands={row['label']:row for row in load(directory/'commands.json')};assert commands['mysql-absence']['exit_code']!=0
        assert all(row['exit_code']==0 for label,row in commands.items() if label!='mysql-absence')
        verified=verify(directory);controls=load(directory/'verifier-negative-controls.json')
        assert controls['all_rejected'] and set(controls['controls'])=={'wrong_callback_branch','physical_checksum','coherent_undo_before_image','duplicate_undo_context_key','undo_on_different_mysql_thread','missing_reverse_update'}
        assert controls['tool_sha256']==sha(ROOT/'tools/formal-source-junit/go_rm_at_verifier_controls.py')
        results.append(dict(path=directory.relative_to(ROOT).as_posix(),rust_version=version,sources=count,original_files=845,patched_original_files=1,go_and_module_files=714,
            original_tm_rm_calls=10,actual_callbacks=2,observed_success_reports=2,rm_report_success_config=False,states=verified['states'],local_sql_transactions=verified['local_sql_transactions']))
    assert versions=={'1.99','1.85'}
    failed=ROOT/'docs/phase-5/evidence/go-rust-rm-at-20261211_105302_f3caf728'
    assert "Unknown database 'go_business'" in (failed/'go-actor.stderr').read_text() and load(failed/'cleanup.json')['removed']
    report=dict(status='GO_GETTY_HEARTBEAT_CANDIDATE_MYSQL_AT_AUDITED',baseline=BASE,results=results,rust_production_modified=False,go_candidate_only=True,original_go_unmodified=False,compatibility_patches=[manifest['patch']],tdd=tdd,
        regression_reexecuted=False,reused_regression_sources=regression_inputs,containers_removed=2,
        go_full_sdk_complete=False,whole_plan_complete=False,auditor_sha256=sha(Path(__file__)),verifier_sha256=sha(ROOT/'tools/formal-source-junit/go_rm_at_wire_verify.py'))
    save(directories[0]/'audit.json',report)
    for directory in [proof,*directories]:save(directory/'catalog.json',[dict(path=p.relative_to(directory).as_posix(),sha256=sha(p)) for p in sorted(directory.rglob('*')) if p.is_file() and p.name!='catalog.json'])
    print(json.dumps(report))


if __name__=='__main__':main()
