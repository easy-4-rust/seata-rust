"""Audit exact SDK candidates, Linux PID-1 kills, same-container restart and physical recovery."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from tc_certificate_auth_audit import source
from tc250_runtime import MYSQL, schema_bytes
from go_eof_reconnect_audit import verify as verify_eof
from go_at_rm_pending_undo_wire_verify import verify as verify_wire

ROOT = Path(__file__).resolve().parents[2]
UBUNTU = 'sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


def load(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    proof = ROOT / sys.argv[1]
    tdd = verify_eof(proof)
    manifests = [load(proof / (name + '-manifest.json')) for name in ['parent', 'candidate']]
    changes = {item['path']: item for manifest in manifests for item in manifest['files']}
    assert len(changes) == 2
    directories = [ROOT / path for path in sys.argv[2:]]; assert len(directories) == 2
    assert not subprocess.check_output(['git', 'diff', '--name-only', '2e52c669dcf335498910df449b279129d066560e', '--',
        'crates', 'server', 'third_party', 'Cargo.toml', 'Cargo.lock'], cwd=ROOT).strip()
    gnu = ROOT / 'docs/phase-5/evidence/gnu-tc-shared-identity-20261211_104305_775ec636'
    assert source(gnu) == 602
    gnu_artifacts = load(gnu / 'artifacts.json')
    results = []; versions = set()
    for out in directories:
        count = source(out); profile = load(out / 'profile.json'); version = profile['rust_version']
        assert version in ['1.99', '1.85'] and version not in versions; versions.add(version)
        assert profile['tc_platform'] == 'x86_64-unknown-linux-gnu' and not profile['original_go_unmodified']
        assert profile['compatibility_patches'] == [m['patch'] for m in manifests]
        assert profile['eof_reconnect_candidate'] and ROOT / profile['eof_tdd_evidence'] == proof
        assert profile['same_tc_container_restarted'] and not profile['original_rm_process_preserved'] and profile['rm_process_restarted'] and profile['sdk_platform']=='windows'
        assert profile['fault'] == 'TC SIGKILL and Windows SDK process kill before RM callback delivery'
        assert load(out / 'result.json')['status'] == 'GO_AT_RM_PENDING_UNDO_EXECUTED_AWAITING_AUDIT'
        assert sha(out / 'original-go.tar.gz') == 'a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'
        before = load(out / 'go-source-before.json'); assert before == load(out / 'go-source-after.json')
        artifact = load(out / 'go-artifact.json'); executable = Path(artifact['path']); cohort = executable.parent / 'source'
        assert sha(executable) == artifact['sha256'] and artifact['compiler_sha256'] == sha(Path('C:/Program Files/Go/bin/go.exe'))
        expected = {}; sums = set()
        with tarfile.open(out / 'original-go.tar.gz', 'r:gz') as archive:
            for member in archive:
                if not member.isfile():
                    continue
                name = '/'.join(member.name.split('/')[1:]); raw = archive.extractfile(member).read()
                digest = hashlib.sha256(raw).hexdigest()
                if name in changes:
                    assert digest == changes[name]['parent_sha256']; digest = changes[name]['patched_sha256']
                assert sha(cohort / name) == digest; expected[name] = digest
                if name == 'go.sum':
                    sums = set(raw.decode().splitlines())
        assert len(expected) == 845 and expected == {row['path']: row['sha256'] for row in before}
        owned = 'tools/rust-tc-rm-pending-undo-actor/main.go'
        assert {p.relative_to(cohort).as_posix() for p in cohort.rglob('*') if p.is_file()} == set(expected) | {owned}
        assert (cohort / owned).read_bytes() == (ROOT / 'tools/formal-source-junit/GoTcRmPendingUndoActor.go').read_bytes()
        for line in (out / 'go-build-info.stdout').read_text().splitlines():
            fields = line.split()
            if len(fields) == 4 and fields[0] in ['dep', '=>']:
                assert ' '.join(fields[1:]) in sums
        tc = load(out / 'tc-artifact.json'); original = gnu_artifacts[version]['host']
        assert tc['sha256'] == original['sha256'] == sha(Path(tc['path']))
        assert tc['compiler_marker'] == original['compiler_marker'] and tc['reused_source_count'] == 602
        assert 'release: ' + version + '.0' in (out / 'rustc.stdout').read_text()
        config = load(out / 'tc-config.json'); credential, = config['credentials']
        assert credential['role'] == 'rm' and credential['allow_tm'] and credential['client_id'] == 'go-shared-instance'
        assert credential['peer_certificate_sha256'] == sha(executable.parent / 'pki/client.der')
        phase = load(out / 'actor/commit-phase-one.json')
        assert credential['resources'] == [dict(branch_type='at', resource_id=phase['resource'])]
        assert (out / 'business-schema.sql').read_bytes() == (b'CREATE DATABASE business; USE business; CREATE TABLE orders(id BIGINT PRIMARY KEY,amount INT NOT NULL) ENGINE=InnoDB; INSERT INTO orders VALUES(1,100),(2,200);\n' + schema_bytes('script/client/at/db/mysql.sql'))
        sdk = load(out / 'actor/sdk-profile.json')
        assert sdk['getty_reconnect_interval'] == 1000000000 and sdk['getty_cron_period_ns'] == 250000000
        assert sdk['at_pool_max_open'] == 1 and sdk['tm_commit_retry_count'] == sdk['tm_rollback_retry_count'] == 1
        assert sdk['rm_report_success_config'] is False and sdk['undo_serializer'] == 'json'
        for name in ['bridge','tc']:
            assert load(out/(name+'-exit.json'))['exit_code']==0
        processes=load(out/'sdk-processes.json');assert len(processes)==4 and len({p['pid'] for p in processes})==4
        for process in processes:
            label=process['label']; mode=process['mode']; direction=process['direction']
            exit_=load(out/(label+'-exit.json'));assert exit_['pid']==process['pid']
            assert (exit_['exit_code']==0)==(mode=='recover')
            assert process['executable_sha256']==artifact['sha256']
            record=load(out/process['runtime_directory']/'process.json')
            assert record==dict(pid=process['pid'],mode=mode,direction=direction)
            assert load(out/process['runtime_directory']/'sdk-profile.json')==sdk
            assert not (out/(label+'.stderr')).read_bytes()
            command=load(out/(label+'-command.json'));args=command['argv']
            assert args[0]==str(executable) and args[4:6]==[mode,direction]
            assert Path(args[2])==executable.parent/process['runtime_directory']
            if mode=='recover':assert 'GO_AT_RM_PENDING_UNDO_RECOVERY_VERIFIED '+direction in (out/(label+'.stdout')).read_text()
        cleanup = load(out / 'cleanup.json'); assert cleanup['removed'] and cleanup['tc_removed'] and cleanup['migration_removed']
        generations = [load(out / ('tc-generation-' + str(i) + '.json')) for i in range(3)]
        ids = {row['container']['Id'] for row in generations}; assert len(ids) == 1
        started = set()
        for generation in generations:
            state = generation['container']; started.add(state['State']['StartedAt'])
            assert generation['pid_in_container'] == 1 and state['State']['Running']
            assert state['Image'] == UBUNTU and state['Config']['Labels']['seata.go-at-rm-pending.owner'] == cleanup['owner']
            assert state['Config']['Entrypoint'] == ['/b/seata-server'] and state['Config']['Cmd'] == ['run', '/runtime/config.json']
            assert state['HostConfig']['ReadonlyRootfs'] and state['HostConfig']['NetworkMode'].startswith('container:')
        assert len(started) == 3
        for direction in ['commit', 'rollback']:
            crash = load(out / (direction + '-crash.json'))
            assert crash['sdk_pid'] == next(p['pid'] for p in processes if p['direction']==direction and p['mode']=='prepare') and crash['signal'] == 'SIGKILL'
            assert crash['before']['Id'] in ids and crash['killed']['Id'] in ids
            assert crash['before']['State']['Running'] and not crash['killed']['State']['Running']
            assert crash['killed']['State']['ExitCode'] == 137 and not crash['killed']['State']['OOMKilled']
            assert crash['gate'] == load(out / 'bridge/wire/fault' / (direction + '-hit.json'))
        events = [json.loads(line) for line in (out / 'tc.stdout').read_bytes().splitlines()]
        assert [event['event'] for event in events] == ['ready', 'ready', 'ready', 'stopped']
        assert all(event['pid'] == 1 and event['address'] == config['listen'] for event in events[:-1])
        commands = {row['label']: row for row in load(out / 'commands.json')}
        missing = {'tc-absence', 'mysql-absence'}
        assert all(row['exit_code'] == 0 for label, row in commands.items() if label not in missing)
        assert all(commands[label]['exit_code'] != 0 for label in missing)
        for direction in ['commit', 'rollback']:
            assert commands[direction + '-sigkill']['argv'][:5] == ['docker', 'kill', '--signal', 'SIGKILL', load(out / 'tc-exit.json')['container']]
        mysql = load(out / 'mysql-inspect.stdout')[0]
        assert mysql['Image'] == MYSQL and mysql['Config']['Labels']['seata.go-at-rm-pending-undo'] == cleanup['owner']
        verified = verify_wire(out)
        controls = load(out / 'verifier-negative-controls.json')
        assert controls['kind'] == 'offline copied evidence only' and controls['all_rejected']
        assert set(controls['controls']) == {'wrong_callback_branch', 'physical_checksum', 'coherent_undo_before_image',
            'duplicate_undo_context_key', 'undo_on_different_mysql_thread', 'missing_reverse_update',
            'held_request_falsely_delivered', 'missing_reconnect_resource_registration', 'wrong_gate_kind', 'duplicate_compensation', 'unexpected_global_finished', 'same_old_new_pid', 'recover_process_begin', 'swapped_recover_connections', 'reused_recover_connection', 'missing_locked_undo_read', 'undo_delete_separate_transaction'}
        assert controls['tool_sha256'] == sha(ROOT / 'tools/formal-source-junit/go_at_rm_pending_undo_controls.py')
        results.append(dict(path=out.relative_to(ROOT).as_posix(), rust_version=version, sources=count,
            original_files=845, patched_original_files=2, sigkills=2, sdk_processes=processes,
            bridge_connections=verified['bridge_connections'], states=verified['states'], local_sql_transactions=verified['local_sql_transactions']))
    assert versions == {'1.99', '1.85'}
    report = dict(status='GO_AT_RM_PENDING_UNDO_AUDITED', results=results, tdd=tdd,
        rust_production_modified=False, original_go_unmodified=False, go_candidate_only=True,
        containers_removed=6, actual_sigkills=4, offline_negative_controls_per_version=17,
        wire_verifier_sha256=sha(ROOT / 'tools/formal-source-junit/go_at_rm_pending_undo_wire_verify.py'),
        whole_plan_complete=False, auditor_sha256=sha(Path(__file__)))
    (directories[0] / 'audit.json').write_bytes((json.dumps(report, indent=2) + '\n').encode())
    print(json.dumps(report))


if __name__ == '__main__':
    main()
