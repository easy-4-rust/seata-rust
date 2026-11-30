"""Audit original wire identities, two real actions, durable recovery and physical rows."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import struct
import zlib
import zipfile
from native_rm_host_recovery import module, reg
from tcc_binding_runtime import ROOT

wire = module('normal_tcc_host_wire', ROOT / 'tools/java-go-at-shared-lock/wire.py')
primitive = module('normal_tcc_host_journal', ROOT / 'tools/formal-rm-java/validate.py')


def need(value, reason):
    if not value:
        raise ValueError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def journal(data):
    need(data[:8] == b'SRMJNL01', 'Journal header differs')
    at, records = 8, []
    while at < len(data):
        need(at + 4 <= len(data), 'Truncated journal prefix')
        length = struct.unpack('>I', data[at:at+4])[0]
        at += 4
        need(13 <= length <= 65532 and at + length <= len(data), 'Journal record budget differs')
        raw = data[at:at+length]
        at += length
        sequence, state = struct.unpack('>QB', raw[:9])
        need(sequence == len(records) + 1 and zlib.crc32(raw[:-4]) == struct.unpack('>I', raw[-4:])[0], 'Journal sequence/CRC differs')
        records.append(dict(state=state, **primitive.callback(raw[9:-4])))
    return records


def verify_case(out, version, direction, mode):
    label = '-'.join([version, direction, mode])
    case = out / label
    load = lambda name: json.loads((case / name).read_bytes())
    tried, completed, execution = load('tried.json'), load('completed.json'), load('execution.json')
    need(tried['pid'] == completed['pid'] == execution['producer_pid'] and execution['producer_exit'] == execution['host_exit'] == 0,
         'Actual producer/host lifetime differs')
    need(tried['try_committed'] is True and tried['producer_rm_closed'] is True, 'Producer retained callback owner')
    need(sha(Path(execution['binary'])) == execution['sha256'], 'Actual actor binary differs')
    branches = tried['branches']
    need(branches == completed['branches'] and len(branches) == 2, 'Original branch receipts differ')
    names = ['tcc-host-static', 'tcc-host-reporting']
    need([b['resource_id'] for b in branches] == names and len({b['branch_id'] for b in branches}) == 2, 'Two distinct actions/branches missing')
    expected = {}
    for index, branch in enumerate(branches):
        need(branch['xid'] == tried['xid'] and json.loads(branch['application_data']) ==
             dict(actionContext=dict(useTCCFence=True, id=index+1, amount=7)), 'Original action parameters differ')
        expected[int(branch['branch_id'])] = branch
    need((out / (label + '-tc.stdout')).read_text().strip() == '0\t0\t0', 'Original TC did not converge')
    physical = [line.split('\t') for line in (out / (label + '-fence.stdout')).read_text().splitlines()]
    need(len(physical) == 2, 'Fence missing')
    status = 2 if direction == 'commit' else 3
    for xid, branch_id, resource, actual_status in physical:
        b = expected[int(branch_id)]
        need(bytes.fromhex(xid).decode() == b['xid'] and bytes.fromhex(resource).decode() == b['resource_id'] and int(actual_status) == status,
             'Physical Fence changed original identity or direction')
    business = (out / (label + '-business.stdout')).read_text().strip()
    need(business == ('1\t14\n2\t14' if direction == 'commit' else ''), 'Physical business terminal differs')
    need(completed['business'] == ([[1,14],[2,14]] if direction == 'commit' else []), 'Producer business terminal differs')
    health = load('health.json')
    need(health['pid'] == load('host-started.json')['pid'] and [c['stage'] for c in health['checks']] ==
         ['initial', 'fence-damaged', 'fence-restored', 'context-damaged', 'context-restored'], 'Health coverage differs')
    need([c['observations'][-1]['status'] for c in health['checks']] == [200,503,200,503,200], 'Same host schema readiness did not recover')
    rows = load('proxy-events.json')
    decoded = [dict(wire.decode(row), direction=row['direction']) for row in rows if row['event'] == 'wire']
    outbound = [r for r in decoded if r['direction'] == 'sdk-to-tc']
    need(sum(r['code'] == 1 for r in outbound) == 1 and sum(r['code'] == 11 for r in outbound) == 2
         and sum(r['code'] in [7,9] for r in outbound) == 1
         and sum(r['code'] == (7 if direction == 'commit' else 9) for r in outbound) == 1,
         'Try registration/global Begin/End replayed')
    register = [r for r in outbound if r['code'] == 11]
    need({r['resource'] for r in register} == set(names) and all(r['branch_type'] == 1 and r['xid'] == tried['xid'] for r in register), 'Original TCC registration differs')
    by_name = {b['resource_id']: b for b in branches}
    # 原线缆用零长度表示无锁键；独立字节读取器把它呈现为空串。
    need(all(r['lock_key'] == '' and r['application_data'] == by_name[r['resource']]['application_data'] for r in register), 'Original Try registration parameters differ')
    need({r['branch_id'] for r in decoded if r['direction'] == 'tc-to-sdk' and r['code'] == 12} == set(expected), 'Original TC branch issuance differs')
    callbacks = [r for r in decoded if r['direction'] == 'tc-to-sdk' and r['code'] in [3,5]]
    need({r['branch_id'] for r in callbacks} == set(expected), 'Original TC did not call both resources')
    for row in callbacks:
        b = expected[row['branch_id']]
        need(row['code'] == (3 if direction == 'commit' else 5) and row['branch_type'] == 1 and row['xid'] == b['xid']
             and row['resource'] == b['resource_id'] and row['application_data'] == b['application_data'], 'Callback identity/data changed')
    successes = [r for r in outbound if r['code'] == (4 if direction == 'commit' else 6) and r['status'] == (5 if direction == 'commit' else 8)]
    need({r['branch_id'] for r in successes} == set(expected), 'Successful replies missing')
    records = journal((case / 'host.log').read_bytes())
    for branch_id, b in expected.items():
        history = [r for r in records if r['branch_id'] == branch_id]
        need([r['state'] for r in history] == [1,3], 'Durable Pending/Completed history differs')
        need(all(r['xid'] == b['xid'] and r['resource'] == b['resource_id'] and r['data'] == b['application_data']
                 and r['branch_type'] == 1 and r['kind'] == (3 if direction == 'commit' else 5) for r in history), 'Journal changed original callback')
    if mode == 'recover':
        recovery = load('recovery.json')
        need(recovery['killed'] is True and recovery['first_pid'] == health['pid'] and recovery['recovered_pid'] == execution['host_pid']
             and recovery['first_pid'] != recovery['recovered_pid'] and recovery['gate_release_exit'] == 0, 'Actual process takeover missing')
        pending = (case / 'pending-journal.bin').read_bytes()
        need(sha(case / 'pending-journal.bin') == recovery['original_pending_sha256']
             and (case / 'host.log').read_bytes().startswith(pending), 'Original journal replaced')
        need(journal(pending) and all(r['state'] == 1 for r in journal(pending)), 'Killed process had no durable Pending')
    sql_rows = [(kind, bytes.fromhex(sql)) for _, kind, sql in
                (line.split('\t') for line in (out / (label + '-queries.stdout')).read_text().splitlines())]
    dml = [sql for kind, sql in sql_rows if kind == 'Execute' and sql.startswith((b'INSERT INTO tcc_managed', b'UPDATE tcc_managed', b'DELETE FROM tcc_managed'))]
    need(len(dml) == 4 and sum(sql.startswith(b'INSERT') for sql in dml) == 2
         and sum(sql.startswith(b'UPDATE' if direction == 'commit' else b'DELETE') for sql in dml) == 2, 'Business Try/end executed unexpected number of times')
    return dict(globals=1, branches=2, takeover=int(mode == 'recover'), health_transitions=4)


def verify(out):
    load = lambda name: json.loads((out / name).read_bytes())
    catalog = load('catalog.json')
    need({r['path'] for r in catalog} == {p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name != 'catalog.json'}, 'Catalog coverage differs')
    for row in catalog:
        need((out / row['path']).resolve().is_relative_to(out.resolve()) and sha(out / row['path']) == row['sha256'], 'Evidence digest differs')
    with zipfile.ZipFile(out / 'source-inputs.zip') as archive:
        for row in load('source-inputs.json'):
            need(hashlib.sha256(archive.read(row['path'])).hexdigest() == row['sha256'] and sha(ROOT / row['path']) == row['sha256'], 'Executed source differs')
    need(load('original-java.json')['jar_sha256'] == reg.JAR_SHA and load('original-java.json')['test_overlay'] is False, 'Original Java changed')
    result = load('result.json')
    need(result.get('full_native_matrix') is True and result.get('versions') == ['199','185']
         and result.get('directions') == ['commit','rollback'] and result.get('globals') == 8, 'Full native matrix missing')
    need(load('cleanup.json')['owned_container_removed'] is True, 'MySQL remains')
    need(all(r['exit_code'] is not None for r in load('process-cleanup.json')), 'Actor remains live')
    totals = collections.Counter()
    for version in ['199', '185']:
        for direction in ['commit', 'rollback']:
            for mode in ['normal', 'recover']:
                totals.update(verify_case(out, version, direction, mode))
    need(load('result.json')['full_host_gate'] is False and load('result.json')['recovery_verified'] is True, 'Scope overstated')
    return dict(totals, full_host_gate=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('evidence', type=Path)
    print(json.dumps(verify(parser.parse_args().evidence), sort_keys=True))
