"""Verify original natural failure, deterministic RED/GREEN and the exact one-file candidate."""
import hashlib
import json
from pathlib import Path
import zipfile
from tc_certificate_auth_audit import source
from java250_rm_wire_verify import frame,rows

ROOT=Path(__file__).resolve().parents[2]
PIN='82570d905919c1c66bb025a3a5979f25390de498'
def load(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def verify(proof):
    proof=Path(proof).resolve();source_count=source(proof)
    manifest=load(proof/'patch-manifest.json');folder=ROOT/'compatibility/seata-go'/PIN
    assert manifest==load(folder/'heartbeat_future_manifest.json') and manifest['requires']=={}
    patch=folder/manifest['patch'];assert patch.read_bytes()==(proof/manifest['patch']).read_bytes() and sha(patch)==manifest['patch_sha256']
    assert manifest['candidate_only'] and manifest['grpc_unchanged'] and manifest['wire_unchanged'] and len(manifest['files'])==1
    original_before=load(proof/'original-before.json');original_after=load(proof/'original-after.json')
    candidate_before=load(proof/'candidate-before.json');candidate_after=load(proof/'candidate-after.json')
    assert original_before==original_after and candidate_before==candidate_after and len(original_before)==len(candidate_before)==845
    old={row['path']:row['sha256'] for row in original_before};new={row['path']:row['sha256'] for row in candidate_before}
    changed=[name for name in old if old[name]!=new[name]];target=manifest['files'][0]
    assert changed==[target['path']] and old[target['path']]==target['parent_sha256'] and new[target['path']]==target['patched_sha256']
    commands={row['label']:row for row in load(proof/'commands.json')}
    assert commands['original-red']['exit_code']!=0 and commands['candidate-green']['exit_code']==commands['candidate-regression']['exit_code']==0
    red=(proof/'original-red.stdout').read_text();assert '--- FAIL: TestOwnedHeartbeatCannotRemoveSameIDBusinessFuture' in red and 'PONG removed the pending business future' in red and '[build failed]' not in red
    assert load(proof/'result.json')['status']=='GETTY_HEARTBEAT_FUTURE_CANDIDATE_TDD_VERIFIED'
    failed=ROOT/manifest['original_failure'];phase=load(failed/'actor/commit-phase-one.json');xid=phase['xid']
    assert 'wait response timeout' in (failed/'go-actor.stderr').read_text() and load(failed/'go-actor-exit.json')['exit_code']!=0
    assert rows(failed/'failure-business.stdout')==[['1','93'],['2','200']]
    assert not rows(failed/'failure-branches.stdout') and not rows(failed/'failure-locks.stdout') and not rows(failed/'failure-claims.stdout')
    state=rows(failed/'failure-globals.stdout');assert len(state)==1 and state[0][1:3]==['9','7']
    payload=bytes.fromhex(state[0][4]);assert hashlib.sha256(payload).hexdigest()==state[0][5].lower() and json.loads(payload)['xid']==xid
    client=[];server=[]
    for path in (failed/'bridge/wire').glob('*.bin'):
        value=frame(path);value['sequence']=int(path.stem.split('-')[2]);value['filename']=path.name
        (client if '-client-' in path.name else server).append(value)
    commit=next(row for row in client if row.get('kind')==7);assert commit['xid']==xid
    reply=next(row for row in server if row.get('kind')==8 and row['id']==commit['id']);assert reply['status']==9
    pong=next(row for row in server if row['envelope']==4 and row['id']==commit['id'])
    assert pong['sequence']<reply['sequence']
    assert 'GlobalCommitResponse' in (failed/'actor/sdk.log').read_text() and load(failed/'cleanup.json')['removed']
    assert sha(failed/'original-go.tar.gz')=='a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f'
    inputs=load(failed/'go-source-before.json');assert inputs==load(failed/'go-source-after.json') and len(inputs)==845
    assert next(row['sha256'] for row in inputs if row['path']==target['path'])==target['parent_sha256']
    # 原运行器与原源码快照保留在失败现场；不把候选结果计为原始 SDK 成功。
    with zipfile.ZipFile(failed/'source-inputs.zip') as snapshot:
        path='server/seata_server/src/service/tc_server.rs'
        assert snapshot.read(path)==(ROOT/path).read_bytes()
    report=dict(status='ORIGINAL_GETTY_HEARTBEAT_COLLISION_AND_CANDIDATE_TDD_VERIFIED',proof=proof.relative_to(ROOT).as_posix(),sources=source_count,
        patched_files=1,owned_test_files=2,original_failure=failed.relative_to(ROOT).as_posix(),business_request_id=commit['id'],
        pong_file=pong['filename'],commit_response_file=reply['filename'],tc_committed=True,original_tm_timed_out=True,candidate_only=True,
        verifier_sha256=sha(Path(__file__)))
    (proof/'audit.json').write_bytes((json.dumps(report,indent=2)+'\n').encode());return report
