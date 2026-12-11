"""Audit exact Go TCC sources, original native frames, GNU artifacts and owned cleanup."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from tc_certificate_auth_audit import source
from tc250_runtime import MYSQL
from go_tcc_schema import schema
from go_eof_reconnect_audit import verify as verify_eof
from go_tcc_wire_verify import verify

ROOT=Path(__file__).resolve().parents[2]
UBUNTU='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


def load(path):return json.loads(path.read_bytes())


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    proof=ROOT/sys.argv[1];tdd=verify_eof(proof)
    manifests=[load(proof/(name+'-manifest.json')) for name in ['parent','candidate']]
    compat=ROOT/'compatibility/seata-go/82570d905919c1c66bb025a3a5979f25390de498'
    for m in manifests:assert sha(compat/m['patch'])==m['patch_sha256']
    assert manifests[1]['requires']=={manifests[0]['patch']:manifests[0]['patch_sha256']}
    changes={item['path']:item for m in manifests for item in m['files']};assert len(changes)==2
    assert not subprocess.check_output(['git','diff','--name-only','0756173a623d9145c4318a9b869d93cbd7169d04','--','crates','server','third_party','Cargo.toml','Cargo.lock'],cwd=ROOT).strip()
    gnu=ROOT/'docs/phase-5/evidence/gnu-tc-shared-identity-20261211_104305_775ec636';assert source(gnu)==602
    artifacts=load(gnu/'artifacts.json');directories=[ROOT/p for p in sys.argv[2:]];assert len(directories)==2
    results=[];versions=set()
    for out in directories:
        count=source(out);profile=load(out/'profile.json');version=profile['rust_version']
        assert version in ['1.99','1.85'] and version not in versions;versions.add(version)
        assert profile['transaction_mode']=='tcc' and not profile['original_go_unmodified']
        assert profile['compatibility_patches']==[m['patch'] for m in manifests]
        assert profile['eof_reconnect_candidate'] and ROOT/profile['eof_tdd_evidence']==proof
        assert profile['tc_platform']=='x86_64-unknown-linux-gnu' and profile['sdk_platform']=='windows'
        assert profile['original_rm_process_preserved'] and not profile['rm_process_restarted']
        assert profile['tc_continuously_running'] and not profile['same_tc_container_restarted']
        assert profile['fault']=='none; original Go TCC Try Confirm Cancel with Fence'
        assert load(out/'result.json')['status']=='GO_TCC_INTEROP_EXECUTED_AWAITING_AUDIT' and not (out/'failure.json').exists()
        assert sha(out/'original-go.tar.gz')=='a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'
        before=load(out/'go-source-before.json');assert before==load(out/'go-source-after.json')
        artifact=load(out/'go-artifact.json');executable=Path(artifact['path']);cohort=executable.parent/'source'
        assert sha(executable)==artifact['sha256'] and artifact['compiler_sha256']==sha(Path('C:/Program Files/Go/bin/go.exe'))
        expected={};sums=set()
        with tarfile.open(out/'original-go.tar.gz','r:gz') as archive:
            for member in archive:
                if not member.isfile():continue
                name='/'.join(member.name.split('/')[1:]);raw=archive.extractfile(member).read();digest=hashlib.sha256(raw).hexdigest()
                if name in changes:assert digest==changes[name]['parent_sha256'];digest=changes[name]['patched_sha256']
                assert sha(cohort/name)==digest;expected[name]=digest
                if name=='go.sum':sums=set(raw.decode().splitlines())
        assert len(expected)==845 and expected=={r['path']:r['sha256'] for r in before}
        owned='tools/rust-tc-tcc-actor/main.go'
        assert {p.relative_to(cohort).as_posix() for p in cohort.rglob('*') if p.is_file()}==set(expected)|{owned}
        assert (cohort/owned).read_bytes()==(ROOT/'tools/formal-source-junit/GoTcTccActor.go').read_bytes()
        for line in (out/'go-build-info.stdout').read_text().splitlines():
            fields=line.split()
            if len(fields)==4 and fields[0] in ['dep','=>']:assert ' '.join(fields[1:]) in sums
        tc=load(out/'tc-artifact.json');original=artifacts[version]['host']
        assert tc['sha256']==original['sha256']==sha(Path(tc['path'])) and tc['compiler_marker']==original['compiler_marker'] and tc['reused_source_count']==602
        assert 'release: '+version+'.0' in (out/'rustc.stdout').read_text()
        config=load(out/'tc-config.json');credential,=config['credentials']
        assert credential['role']=='rm' and credential['allow_tm'] and credential['client_id']=='go-shared-instance'
        assert credential['peer_certificate_sha256']==sha(executable.parent/'pki/client.der')
        phase=load(out/'actor/commit-prepared.json');assert credential['resources']==[dict(branch_type='tcc',resource_id=phase['resource'])]
        assert (out/'business-schema.sql').read_bytes()==schema()
        sdk=load(out/'actor/sdk-profile.json');assert sdk['business_pool_max_open']==1 and sdk['fence_enabled'] is True
        assert sdk['getty_reconnect_interval']==1000000000 and sdk['getty_cron_period_ns']==250000000
        assert sdk['tm_commit_retry_count']==sdk['tm_rollback_retry_count']==1 and sdk['rm_report_success_config'] is False
        pid=load(out/'actor/process.json')['pid'];assert pid==phase['pid']==load(out/'go-actor-exit.json')['pid']
        assert load(out/'go-actor-command.json')['argv'][0]==str(executable)
        for name in ['go-actor','bridge','tc']:assert load(out/(name+'-exit.json'))['exit_code']==0
        assert not (out/'go-actor.stderr').read_bytes() and 'GO_TCC_INTEROP_VERIFIED' in (out/'go-actor.stdout').read_text()
        generation=load(out/'tc-generation-0.json');state=generation['container'];cleanup=load(out/'cleanup.json')
        assert cleanup['removed'] and cleanup['tc_removed'] and cleanup['migration_removed']
        assert generation['pid_in_container']==1 and state['State']['Running'] and state['State']['Pid']>0
        assert state['Image']==UBUNTU and state['Config']['Labels']['seata.go-tcc-interop.owner']==cleanup['owner']
        assert state['Config']['Entrypoint']==['/b/seata-server'] and state['Config']['Cmd']==['run','/runtime/config.json']
        assert state['HostConfig']['ReadonlyRootfs'] and state['HostConfig']['NetworkMode'].startswith('container:')
        events=[json.loads(line) for line in (out/'tc.stdout').read_bytes().splitlines()]
        assert [e['event'] for e in events]==['ready','stopped'] and events[0]['pid']==1 and events[0]['address']==config['listen']
        commands={r['label']:r for r in load(out/'commands.json')};missing={'tc-absence','mysql-absence'}
        assert all(r['exit_code']==0 for label,r in commands.items() if label not in missing)
        assert all(commands[label]['exit_code']!=0 for label in missing)
        assert {label for label in commands if label.startswith('tc-start-')}=={'tc-start-0'}
        assert not any(r['argv'][:2]==['docker','kill'] for r in commands.values())
        mysql=load(out/'mysql-inspect.stdout')[0];assert mysql['Image']==MYSQL and mysql['Config']['Labels']['seata.go-tcc-interop']==cleanup['owner']
        verified=verify(out);controls=load(out/'verifier-negative-controls.json')
        assert controls['kind']=='offline copied evidence only' and controls['all_rejected']
        assert len(controls['controls'])==19 and set(controls['controls'])=={'tcc_branch_changed_to_at','wrong_branch_owner','resource_replaced_with_dsn','persisted_receipt_lost','callback_uses_registration_context','callback_changed_to_at','wrong_callback_branch','derived_snapshot_mismatch','fence_committed_before_decision','wrong_cancel_fence_state','missing_try_journal','wrong_journal_delta','cancel_business_left_debited','missing_original_fence_insert','fence_and_business_separate_transactions','missing_locked_fence_read','business_update_replayed','missing_cancel_update','wrong_terminal_status'}
        assert controls['tool_sha256']==sha(ROOT/'tools/formal-source-junit/go_tcc_controls.py')
        results.append(dict(path=out.relative_to(ROOT).as_posix(),rust_version=version,source_inputs=count,original_files=845,patched_original_files=2,
            pid=pid,branches=verified['branches'],states=verified['states'],sql=verified['sql'],negative_controls=19))
    assert versions=={'1.99','1.85'}
    report=dict(status='GO_TCC_NATIVE_INTEROP_AUDITED',results=results,transport_tdd=tdd,containers_removed=6,
        rust_production_modified=False,tcc_sdk_sources_unchanged=True,whole_plan_complete=False,auditor_sha256=sha(Path(__file__)),
        wire_verifier_sha256=sha(ROOT/'tools/formal-source-junit/go_tcc_wire_verify.py'),snapshot_helper_sha256=sha(ROOT/'tools/formal-source-junit/go_at_rm_inflight_wire_verify.py'))
    (directories[0]/'audit.json').write_bytes((json.dumps(report,indent=2)+'\n').encode());print(json.dumps(report))


if __name__=='__main__':main()
