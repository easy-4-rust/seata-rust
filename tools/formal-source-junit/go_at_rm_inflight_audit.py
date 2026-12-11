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
from go_at_rm_inflight_wire_verify import verify as verify_wire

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
    assert not subprocess.check_output(['git', 'diff', '--name-only', '7841d65a6ee90d2eaaf8d10234ff96ebf42ec218', '--',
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
        assert not profile['same_tc_container_restarted'] and profile['tc_continuously_running'] and not profile['original_rm_process_preserved'] and profile['rm_process_restarted'] and profile['sdk_platform']=='windows'
        assert profile['fault'] == 'Windows SDK killed inside compensation UPDATE fixture trigger while awaiting owned MySQL named lock; TC stays running'
        assert load(out / 'result.json')['status'] == 'GO_AT_RM_INFLIGHT_ROLLBACK_EXECUTED_AWAITING_AUDIT'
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
        owned = 'tools/rust-tc-rm-inflight-actor/main.go'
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
        phase = load(out / 'actor/rollback-phase-one.json')
        assert credential['resources'] == [dict(branch_type='at', resource_id=phase['resource'])]
        assert (out / 'business-schema.sql').read_bytes() == (b'CREATE DATABASE business; USE business; CREATE TABLE orders(id BIGINT PRIMARY KEY,amount INT NOT NULL) ENGINE=InnoDB; INSERT INTO orders VALUES(1,100),(2,200);\n' + schema_bytes('script/client/at/db/mysql.sql'))
        sdk = load(out / 'actor/sdk-profile.json')
        assert sdk['getty_reconnect_interval'] == 1000000000 and sdk['getty_cron_period_ns'] == 250000000
        assert sdk['at_pool_max_open'] == 1 and sdk['tm_commit_retry_count'] == sdk['tm_rollback_retry_count'] == 1
        assert sdk['rm_report_success_config'] is False and sdk['undo_serializer'] == 'json'
        for name in ['bridge','tc']:
            assert load(out/(name+'-exit.json'))['exit_code']==0
        processes=load(out/'sdk-processes.json');assert len(processes)==2 and len({p['pid'] for p in processes})==2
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
        generation=load(out/'tc-generation-0.json');state=generation['container'];identity=state['Id']
        assert generation['pid_in_container']==1 and state['State']['Running'] and state['State']['Pid']>0
        assert state['Image']==UBUNTU and state['Config']['Labels']['seata.go-at-rm-inflight.owner']==cleanup['owner']
        assert state['Config']['Entrypoint']==['/b/seata-server'] and state['Config']['Cmd']==['run','/runtime/config.json']
        assert state['HostConfig']['ReadonlyRootfs'] and state['HostConfig']['NetworkMode'].startswith('container:')
        crash=load(out/'rollback-sdk-crash.json')
        assert crash['old_sdk_pid']==next(p['pid'] for p in processes if p['mode']=='prepare') and crash['tc_restarted'] is False
        assert crash['tc_before']==load(out/'tc-before-sdk-loss.stdout')[0] and crash['tc_after']==load(out/'tc-after-sdk-loss.stdout')[0]
        for current in [crash['tc_before'],crash['tc_after']]:
            assert current['Id']==identity and current['State']['Running'] and current['State']['Pid']==state['State']['Pid'] and current['State']['StartedAt']==state['State']['StartedAt']
        events=[json.loads(line) for line in (out/'tc.stdout').read_bytes().splitlines()]
        assert [event['event'] for event in events]==['ready','stopped']
        assert events[0]['pid']==1 and events[0]['address']==config['listen']
        blocker=load(out/'blocker.json');exited=load(out/'mysql-blocker-exit.json')
        assert exited['pid']==blocker['cli_pid'] and exited['exit_code']!=0
        assert 'ERROR 2013' in (out/'mysql-blocker.stderr').read_text()
        owned_lock=blocker['owned_lock']
        trigger="CREATE TRIGGER business.seata_owned_reverse_wait BEFORE UPDATE ON business.orders FOR EACH ROW SET NEW.amount=IF(OLD.id=2 AND OLD.amount=193 AND NEW.amount=200,IF(GET_LOCK('"+owned_lock+"',60)=1,IF(RELEASE_LOCK('"+owned_lock+"')=1,NEW.amount,NULL),NULL),NEW.amount)"
        assert (out/'rollback-trigger.sql').read_bytes()==trigger.encode()
        commands = {row['label']: row for row in load(out / 'commands.json')}
        missing = {'tc-absence', 'mysql-absence'}
        assert all(row['exit_code'] == 0 for label, row in commands.items() if label not in missing)
        assert all(commands[label]['exit_code'] != 0 for label in missing)
        assert {label for label in commands if label.startswith('tc-start-')}=={'tc-start-0'}
        assert not any(row['argv'][:2]==['docker','kill'] for row in commands.values())
        assert commands['rollback-install-trigger']['argv'][-1]==trigger
        mysql = load(out / 'mysql-inspect.stdout')[0]
        assert mysql['Image'] == MYSQL and mysql['Config']['Labels']['seata.go-at-rm-inflight-rollback'] == cleanup['owner']
        verified = verify_wire(out)
        controls = load(out / 'verifier-negative-controls.json')
        assert controls['kind'] == 'offline copied evidence only' and controls['all_rejected']
        assert controls['all_rejected'] and set(controls['controls'])=={'wrong_callback_branch','physical_checksum','coherent_undo_before_image',
            'missing_locked_undo_read','undo_delete_separate_transaction','wrong_waiting_blocker','waiting_select_instead_of_update',
            'missing_granted_undo_lock','different_granted_transaction','old_transaction_committed','duplicate_committed_compensation',
            'same_old_new_pid','recover_process_begin','swapped_process_connections','snapshot_without_consistent_transaction','tc_restarted'}
        assert controls['tool_sha256'] == sha(ROOT / 'tools/formal-source-junit/go_at_rm_inflight_controls.py')
        results.append(dict(path=out.relative_to(ROOT).as_posix(), rust_version=version, sources=count,
            original_files=845, patched_original_files=2, tc_sigkills=0, sdk_processes=processes,
            bridge_connections=verified['bridge_connections'], states=verified['states'], local_sql_transactions=verified['sql_transactions']))
    assert versions == {'1.99', '1.85'}
    report = dict(status='GO_AT_RM_INFLIGHT_ROLLBACK_AUDITED', results=results, tdd=tdd,
        rust_production_modified=False, original_go_unmodified=False, go_candidate_only=True,
        containers_removed=6, actual_tc_sigkills=0, actual_sdk_terminations=2, offline_negative_controls_per_version=16,
        wire_verifier_sha256=sha(ROOT / 'tools/formal-source-junit/go_at_rm_inflight_wire_verify.py'),
        whole_plan_complete=False, auditor_sha256=sha(Path(__file__)))
    (directories[0] / 'audit.json').write_bytes((json.dumps(report, indent=2) + '\n').encode())
    print(json.dumps(report))


if __name__ == '__main__':
    main()
