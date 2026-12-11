"""Independently audit baseline/candidate real MySQL COMMIT OK loss on both Rust versions."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from tc_certificate_auth_audit import source
from tc250_runtime import MYSQL, schema_bytes
from go_commit_unknown_report_audit import verify as verify_tdd
from go_at_commit_ack_timeout_verify import verify as verify_wire

ROOT = Path(__file__).resolve().parents[2]
UBUNTU = 'sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


def load(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    proof = ROOT / sys.argv[1]
    tdd = verify_tdd(proof)
    manifests = [load(proof / (name + '-manifest.json')) for name in ['parent7', 'parent8', 'candidate']]
    compat = ROOT / 'compatibility/seata-go/82570d905919c1c66bb025a3a5979f25390de498'
    for manifest in manifests:
        assert sha(compat / manifest['patch']) == manifest['patch_sha256']
    assert manifests[2]['requires'] == {m['patch']: m['patch_sha256'] for m in manifests[:2]}
    assert not subprocess.check_output(['git', 'diff', '--name-only', '72c1f6691c01c902c081013fd022e98e0048e6e0', '--',
        'crates', 'server', 'third_party', 'Cargo.toml', 'Cargo.lock'], cwd=ROOT).strip()
    gnu = ROOT / 'docs/phase-5/evidence/gnu-tc-shared-identity-20261211_104305_775ec636'
    assert source(gnu) == 602
    artifacts = load(gnu / 'artifacts.json')
    directories = [ROOT / value for value in sys.argv[2:]]
    assert len(directories) == 4
    combinations = set(); results = []
    for out in directories:
        count = source(out); profile = load(out / 'profile.json')
        version = profile['rust_version']; candidate = profile['commit_unknown_candidate']
        assert version in ['1.99', '1.85'] and isinstance(candidate, bool)
        assert (version, candidate) not in combinations; combinations.add((version, candidate))
        selected = manifests if candidate else manifests[:2]
        assert profile['compatibility_patches'] == [m['patch'] for m in selected]
        assert profile['baseline_only'] is (not candidate) and profile['original_go_unmodified'] is False
        assert profile['tc_continuously_running'] and not profile['same_tc_container_restarted']
        assert not profile['original_rm_process_preserved'] and profile['rm_process_restarted']
        assert profile['tc_platform'] == 'x86_64-unknown-linux-gnu' and profile['sdk_platform'] == 'windows'
        assert profile['fault'] == 'original first-phase MySQL COMMIT OK dropped; SDK killed before TM decision; TC timeout recovers new RM'
        assert load(out / 'result.json')['status'] == 'GO_AT_COMMIT_ACK_TIMEOUT_EXECUTED_AWAITING_AUDIT'
        assert not (out / 'failure.json').exists()
        assert sha(out / 'original-go.tar.gz') == 'a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'
        changes = {item['path']: item for m in selected for item in m['files']}
        assert len(changes) == (4 if candidate else 2)
        before = load(out / 'go-source-before.json'); assert before == load(out / 'go-source-after.json')
        artifact = load(out / 'go-artifact.json'); executable = Path(artifact['path']); cohort = executable.parent / 'source'
        assert sha(executable) == artifact['sha256'] and artifact['compiler_sha256'] == sha(Path('C:/Program Files/Go/bin/go.exe'))
        expected = {}; sums = set()
        with tarfile.open(out / 'original-go.tar.gz', 'r:gz') as archive:
            for member in archive:
                if not member.isfile(): continue
                name = '/'.join(member.name.split('/')[1:]); raw = archive.extractfile(member).read()
                digest = hashlib.sha256(raw).hexdigest()
                if name in changes:
                    assert digest == changes[name]['parent_sha256']; digest = changes[name]['patched_sha256']
                assert sha(cohort / name) == digest; expected[name] = digest
                if name == 'go.sum': sums = set(raw.decode().splitlines())
        assert len(expected) == 845 and expected == {r['path']: r['sha256'] for r in before}
        own = 'tools/rust-tc-commit-timeout-actor/main.go'
        assert {p.relative_to(cohort).as_posix() for p in cohort.rglob('*') if p.is_file()} == set(expected) | {own}
        assert (cohort / own).read_bytes() == (ROOT / 'tools/formal-source-junit/GoTcCommitAckTimeoutActor.go').read_bytes()
        for line in (out / 'go-build-info.stdout').read_text().splitlines():
            fields = line.split()
            if len(fields) == 4 and fields[0] in ['dep', '=>']: assert ' '.join(fields[1:]) in sums
        tc = load(out / 'tc-artifact.json'); original = artifacts[version]['host']
        assert tc['sha256'] == original['sha256'] == sha(Path(tc['path']))
        assert tc['compiler_marker'] == original['compiler_marker'] and tc['reused_source_count'] == 602
        assert 'release: ' + version + '.0' in (out / 'rustc.stdout').read_text()
        config = load(out / 'tc-config.json'); credential, = config['credentials']
        assert credential['role'] == 'rm' and credential['allow_tm'] and credential['client_id'] == 'go-shared-instance'
        assert credential['peer_certificate_sha256'] == sha(executable.parent / 'pki/client.der')
        phase = load(out / 'actor/prepare/before-commit.json')
        assert credential['resources'] == [dict(branch_type='at', resource_id=phase['resource'])]
        assert (out / 'business-schema.sql').read_bytes() == (b'CREATE DATABASE business; USE business; CREATE TABLE orders(id BIGINT PRIMARY KEY,amount INT NOT NULL) ENGINE=InnoDB; INSERT INTO orders VALUES(1,100),(2,200);\n' + schema_bytes('script/client/at/db/mysql.sql'))
        processes=load(out/'sdk-processes.json');assert len(processes)==2 and len({p['pid'] for p in processes})==2
        for process in processes:
            label=process['label'];mode=process['mode'];directory=out/process['runtime_directory']
            assert label=='go-'+mode and process['runtime_directory']=='actor/'+mode and process['executable_sha256']==artifact['sha256']
            assert load(directory/'process.json')==dict(pid=process['pid'],mode=mode)
            exit_=load(out/(label+'-exit.json'));assert exit_['pid']==process['pid'] and (exit_['exit_code']==0)==(mode=='recover')
            sdk=load(directory/'sdk-profile.json')
            assert sdk['getty_reconnect_interval']==1000000000 and sdk['getty_cron_period_ns']==250000000
            assert sdk['at_pool_max_open']==1 and sdk['tm_commit_retry_count']==sdk['tm_rollback_retry_count']==1
            assert sdk['rm_report_success_config'] is False and sdk['undo_serializer']=='json'
            args=load(out/(label+'-command.json'))['argv']
            assert args[0]==str(executable) and Path(args[2])==executable.parent/process['runtime_directory'] and args[3:]==[phase['resource'],mode]
            if mode=='prepare':
                assert 'unexpected EOF' in (out/(label+'.stderr')).read_text() and 'panic:' not in (out/(label+'.stderr')).read_text()
                assert load(directory/'commit-returned.json')['pid']==process['pid']==phase['pid']
            else:
                assert not (out/(label+'.stderr')).read_bytes() and 'GO_AT_COMMIT_ACK_TIMEOUT_OBSERVED' in (out/(label+'.stdout')).read_text()
                assert load(directory/'finished.json')['pid']==process['pid']
        assert load(out/'bridge-exit.json')['exit_code']==load(out/'tc-exit.json')['exit_code']==0
        cleanup = load(out / 'cleanup.json'); assert cleanup['removed'] and cleanup['tc_removed'] and cleanup['migration_removed']
        generation = load(out / 'tc-generation-0.json'); state = generation['container']
        assert generation['pid_in_container'] == 1 and state['State']['Running'] and state['State']['Pid'] > 0
        assert state['Image'] == UBUNTU and state['Config']['Labels']['seata.go-at-commit-timeout.owner'] == cleanup['owner']
        assert state['Config']['Entrypoint'] == ['/b/seata-server'] and state['Config']['Cmd'] == ['run', '/runtime/config.json']
        assert state['HostConfig']['ReadonlyRootfs'] and state['HostConfig']['NetworkMode'].startswith('container:')
        events = [json.loads(line) for line in (out / 'tc.stdout').read_bytes().splitlines()]
        assert [e['event'] for e in events] == ['ready', 'stopped']
        assert events[0]['pid'] == 1 and events[0]['address'] == config['listen']
        commands = {r['label']: r for r in load(out / 'commands.json')}; missing = {'tc-absence', 'mysql-absence'}
        assert all(r['exit_code'] == 0 for label, r in commands.items() if label not in missing)
        assert all(commands[label]['exit_code'] != 0 for label in missing)
        assert {label for label in commands if label.startswith('tc-start-')} == {'tc-start-0'}
        assert not any(r['argv'][:2] == ['docker', 'kill'] for r in commands.values())
        mysql = load(out / 'mysql-inspect.stdout')[0]
        assert mysql['Image'] == MYSQL and mysql['Config']['Labels']['seata.go-at-commit-ack-timeout'] == cleanup['owner']
        verified = verify_wire(out)
        controls = load(out / 'verifier-negative-controls.json')
        assert controls['kind'] == 'offline copied evidence only' and controls['all_rejected'] and controls['candidate'] is candidate
        common = {'dropped_ok_falsely_forwarded', 'not_original_success_ok', 'commit_not_forwarded', 'wrong_physical_connection',
            'wrong_prepared_undo_statement', 'coherent_undo_before_image', 'database_not_committed_at_hold',
            'snapshot_derived_mismatch', 'invented_public_error_type', 'business_update_replayed','timeout_before_deadline','timeout_task_not_closed','tc_restarted','same_old_new_pid','tm_rollback_instead_of_timeout',
            'swapped_process_connections','reused_old_registration_channel','wrong_registration_pid'}
        extra = {'missing_compensation', 'undo_delete_separate_transaction', 'unknown_reported_as_phase_one_failed', 'wrong_callback_branch'} if candidate else {'unsafe_baseline_declared_candidate'}
        assert set(controls['controls']) == common | extra and len(controls['controls']) == len(common | extra)
        assert controls['tool_sha256'] == sha(ROOT / 'tools/formal-source-junit/go_at_commit_ack_timeout_controls.py')
        results.append(dict(path=out.relative_to(ROOT).as_posix(), rust_version=version, candidate=candidate,
            source_inputs=count, original_files=845, patched_original_files=len(changes), sdk_processes=processes,
            status=verified['status'], states=verified['states'], callback_count=verified['callback_count'],wall_clock_before=verified['wall_clock_before'],wall_clock_after=verified['wall_clock_after'],begin_time=verified['begin_time'],timeout_ms=verified['timeout_ms'],schedule=verified['schedule'],
            negative_controls=len(controls['controls']), original_commit_packet=verified['original_commit_packet'], original_ok_packet=verified['original_ok_packet']))
    assert combinations == {(v, c) for v in ['1.99', '1.85'] for c in [False, True]}
    report = dict(status='GO_AT_COMMIT_ACK_TIMEOUT_BASELINE_CANDIDATE_AUDITED', results=results, tdd=tdd,
        unsafe_baselines_reproduced=2, candidate_recoveries_verified=2, containers_removed=12, rust_production_modified=False,actual_sdk_terminations=4,tc_restarts=0,
        whole_plan_complete=False, auditor_sha256=sha(Path(__file__)),
        wire_verifier_sha256=sha(ROOT / 'tools/formal-source-junit/go_at_commit_ack_timeout_verify.py'),
        snapshot_helper_sha256=sha(ROOT / 'tools/formal-source-junit/go_at_rm_inflight_wire_verify.py'))
    (directories[0] / 'audit.json').write_bytes((json.dumps(report, indent=2) + '\n').encode())
    print(json.dumps(report))


if __name__ == '__main__':
    main()
