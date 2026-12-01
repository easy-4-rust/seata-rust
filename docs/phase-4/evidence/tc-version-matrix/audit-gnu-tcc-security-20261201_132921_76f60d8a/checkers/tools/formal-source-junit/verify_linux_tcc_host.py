"""Independently check GNU process isolation, native wire, original journal and SQL facts."""
import argparse
import collections
from decimal import Decimal
import hashlib
import json
import re
from pathlib import Path
import zipfile
from tcc_binding_runtime import ROOT, IMAGE
from linux_tcc_host import UBUNTU, JRE
from verify_tcc_host import journal, wire, reg
from verify_tcc_binding import CASES, MARKER


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def binding_semantic(schema, retirement, queries, physical):
    need(schema['missing_context_rejected'] is True and schema['legacy_without_context_passed'] is True, 'Optional context compatibility missing')
    need(len(schema['cases']) == 6 and {r['name'] for r in schema['cases']} == set(CASES), 'Schema cases missing')
    for row in schema['cases']:
        need(row['static_passed'] is CASES[row['name']] and row['reporting_rejected'] is True and row['restored'] is True,
             'Schema mutation admitted or restoration missing')
    need(schema['business_and_control_rows'] == 0 and physical.strip() == '0\t0\t0', 'Probe wrote rows')
    failed = {retirement['cancelled_connection'], retirement['timed_out_connection']}
    need(len(failed) == 2 and retirement['remaining_failed_sessions'] == 0 and retirement['post_failure_check_passed'] is True, 'Retirement/resume missing')
    ids = {thread for thread, kind, sql in queries if kind == 'Execute' and sql == MARKER}
    need(len(ids) == 31 and failed <= ids, 'Exact original probe session population differs')
    for thread in ids:
        session = [(kind,sql) for t,kind,sql in queries if t == thread]
        need(('Query','BEGIN') in session and ('Query','ROLLBACK') in session, 'Original probe did not roll back')
        # Quit 是客户端协议命令；失败连接允许硬关闭，但只限已独立观察消失的两个原会话。
        if thread not in failed:
            need(('Quit','') in session, 'Normal probe did not retire gracefully')
        else:
            observers = [index for index,(t,kind,sql) in enumerate(queries) if t != thread and kind == 'Execute'
                         and re.search(r'FROM performance_schema\.threads WHERE PROCESSLIST_ID\s*=\s*'+str(thread)+r'(?:\s|$)',sql)]
            need(observers, 'Original failed session was not independently observed')
        for kind,sql in session:
            if kind in ['Query','Prepare','Execute']:
                need(sql.split(None,1)[0].upper() in ['SELECT','SHOW','SET','BEGIN','ROLLBACK'], 'Probe executed a write or global end')
    return len(ids)


def process(state, version):
    need(state['Image'] == UBUNTU and state['State']['Running'] is True and state['State']['Pid'] > 0, 'Not a running owned GNU actor')
    need(state['Config']['User'] == '65532:65532' and state['HostConfig']['ReadonlyRootfs'] is True
         and state['HostConfig']['CapDrop'] == ['ALL'] and 'no-new-privileges' in state['HostConfig']['SecurityOpt'], 'Actor sandbox differs')
    need(state['Config']['Cmd'][0] == '/artifacts/actor-' + version and state['HostConfig']['NetworkMode'].startswith('container:'), 'Actor command/network differs')
    return state['State']['Pid']


def reported_value(data, final):
    context = json.loads(data,parse_float=Decimal)['actionContext']
    precise = Decimal('1.23000000000000000000000000001')
    need(type(context['amount']) is int and context['amount'] == 9 and type(context['id']) is int and context['id'] == 2
         and context['useTCCFence'] is True and context['array'] == '[1,2]' and context['precise'] == precise
         and context['object'] == '{"a":1,"precise":1.23000000000000000000000000001}'
         and data.count('"precise":1.23000000000000000000000000001') == 1, 'Dynamic context precision/value changed')
    need((context.get('final') == 9 and type(context.get('final')) is int) if final else 'final' not in context, 'Immediate/deferred report boundary differs')


def verify_case(out, version, direction, mode, context_report=None):
    label = '-'.join([version, direction, mode]); case = out / label
    load = lambda name: json.loads((case / name).read_bytes())
    tried, completed = load('tried.json'), load('completed.json')
    need(tried['pid'] == completed['pid'] == 1 and tried['branches'] == completed['branches'] and len(tried['branches']) == 2, 'Original namespace producer/receipts differ')
    producer_pid = process(load('producer-started.json'), version)
    first_pid = process(load('host-container-started.json'), version)
    need(producer_pid != first_pid and tried['try_committed'] is True and tried['producer_rm_closed'] is True, 'Callback owner not handed off')
    for name in ['producer-stopped.json', 'host-container-stopped.json']:
        stopped = load(name)
        need(stopped['State']['Running'] is False and stopped['State']['ExitCode'] == 0, 'GNU actor did not shut down normally')
    branches = {int(b['branch_id']): b for b in tried['branches']}
    names = {'tcc-host-static', 'tcc-host-reporting'}
    need(len(branches) == 2 and {b['resource_id'] for b in branches.values()} == names, 'Distinct business actions missing')
    for index, b in enumerate(tried['branches']):
        need(b['xid'] == tried['xid'] and json.loads(b['application_data']) == dict(actionContext=dict(useTCCFence=True, id=index+1, amount=7)), 'Original Try parameters changed')
    reporting = next(b for b in branches.values() if b['resource_id'] == 'tcc-host-reporting')
    report_count = (2 if context_report == 'immediate' else 1) if context_report else 0
    versions = reporting['reported_versions'] if context_report else [reporting['application_data']]
    need(len(versions) == report_count+1 and versions[0] == reporting['application_data'], 'Dynamic report version population differs')
    if context_report:
        need(reporting['context_report'] == context_report and reporting['reported_application_data'] == versions[-1]
             and versions[-1] != versions[0], 'Dynamic latest/original identity differs')
        for revision,data in enumerate(versions[1:],1):
            reported_value(data,context_report == 'immediate' and revision == 2)
    need((out / (label + '-tc.stdout')).read_text().strip() == '0\t0\t0', 'Original TC global not terminal')
    fence = [line.split('\t') for line in (out / (label + '-fence.stdout')).read_text().splitlines()]
    need(len(fence) == 2, 'Fence missing')
    for xid, branch_id, resource, status in fence:
        b = branches[int(branch_id)]
        need(bytes.fromhex(xid).decode() == b['xid'] and bytes.fromhex(resource).decode() == b['resource_id']
             and int(status) == (2 if direction == 'commit' else 3), 'Physical Fence identity/terminal differs')
    value = 18 if context_report else 14
    need((out / (label + '-business.stdout')).read_text().strip() == (f'1\t14\n2\t{value}' if direction == 'commit' else ''), 'Physical business terminal differs')
    context = [line.split('\t') for line in (out / (label + '-context.stdout')).read_text().splitlines()]
    need(len(context) == report_count+1, 'Original reporting context ledger missing')
    for expected_revision,row in enumerate(context):
        xid, branch_id, revision, resource, original, current, server_uuid, schema, checksum = row
        b = branches[int(branch_id)]
        need(b['resource_id'] == 'tcc-host-reporting' and int(revision) == expected_revision and schema == '1'
             and bytes.fromhex(xid).decode() == b['xid'] and bytes.fromhex(resource).decode() == b['resource_id']
             and bytes.fromhex(original).decode() == b['application_data'] and bytes.fromhex(current).decode() == versions[expected_revision], 'Original reporting context identity/data differs')
        digest = hashlib.sha256(b'seata-rs-tcc-context-v1')
        for item in [xid,resource,original,current,server_uuid]:
            raw = bytes.fromhex(item); digest.update(len(raw).to_bytes(8,'big')); digest.update(raw)
        digest.update(int(branch_id).to_bytes(8,'big',signed=True)); digest.update(int(revision).to_bytes(2,'big'))
        need(digest.hexdigest().upper() == checksum, 'Reporting context checksum differs')
    health = load('health.json')
    need(health['kernel_pid'] == first_pid and [r['stage'] for r in health['checks']] == ['initial','fence-damaged','fence-restored','context-damaged','context-restored']
         and [r['observations'][-1]['status'] for r in health['checks']] == [200,503,200,503,200], 'Same GNU host schema health did not recover')
    rows = load('proxy-events.json')
    frames = [dict(wire.decode(row), direction=row['direction']) for row in rows if row['event'] == 'wire']
    outbound = [r for r in frames if r['direction'] == 'sdk-to-tc']
    need(sum(r['code'] == 1 for r in outbound) == 1 and sum(r['code'] == 11 for r in outbound) == 2
         and sum(r['code'] in [7,9] for r in outbound) == 1 and any(r['code'] == (7 if direction == 'commit' else 9) for r in outbound), 'Global/branch replay observed')
    registered = [r for r in outbound if r['code'] == 11]
    need({r['resource'] for r in registered} == names and all(r['xid'] == tried['xid'] and r['branch_type'] == 1 and r['lock_key'] == '' for r in registered), 'Original TCC registration differs')
    need({r['branch_id'] for r in frames if r['code'] == 12 and r['direction'] == 'tc-to-sdk'} == set(branches), 'Original TC branch IDs differ')
    reports = [r for r in outbound if r['code'] == 13]
    need(len(reports) == report_count, 'Dynamic registered report population differs')
    for index,row in enumerate(reports,1):
        need(row['xid'] == reporting['xid'] and row['branch_id'] == int(reporting['branch_id']) and row['branch_type'] == 1
             and row['status'] == 1 and row['resource'] == '' and row['application_data'] == versions[index], 'Dynamic registered report identity/data differs')
        acks = [r for r in frames if r['direction'] == 'tc-to-sdk' and r['code'] == 14 and r['connection'] == row['connection'] and r['id'] == row['id']]
        need(len(acks) == 1 and acks[0]['result'] == 1, 'Original dynamic report acknowledgement missing')
    callbacks = [r for r in frames if r['direction'] == 'tc-to-sdk' and r['code'] in [3,5]]
    need({r['branch_id'] for r in callbacks} == set(branches), 'Original TC did not call both actions')
    for r in callbacks:
        b = branches[r['branch_id']]
        need(r['code'] == (3 if direction == 'commit' else 5) and r['branch_type'] == 1 and r['resource'] == b['resource_id']
             and r['xid'] == b['xid'] and r['application_data'] == b.get('reported_application_data',b['application_data']), 'Original callback data changed')
    replies = [r for r in outbound if r['code'] == (4 if direction == 'commit' else 6) and r['status'] == (5 if direction == 'commit' else 8)]
    need({r['branch_id'] for r in replies} == set(branches), 'Original successful replies missing')
    records = journal((case / 'host.log').read_bytes())
    for branch_id, b in branches.items():
        history = [r for r in records if r['branch_id'] == branch_id]
        need([r['state'] for r in history] == [1,3] and all(r['xid'] == b['xid'] and r['resource'] == b['resource_id'] and r['data'] == b['application_data'] and r['branch_type'] == 1 for r in history), 'GNU durable original branch history differs')
    if mode == 'recover':
        killed = load('host-killed.json')
        need(killed['Id'] == load('host-container-started.json')['Id'] and killed['State']['Running'] is False and killed['State']['ExitCode'] == 137, 'Actual SIGKILL not observed')
        recovered_pid = process(load('recovered-container-started.json'), version)
        need(recovered_pid != first_pid and load('host-recovered-started.json')['pid'] == 1, 'Kernel process takeover missing')
        pending = (case / 'pending-journal.bin').read_bytes()
        need(journal(pending) and all(r['state'] == 1 for r in journal(pending)) and (case / 'host.log').read_bytes().startswith(pending), 'Original Pending journal replaced')
    queries = [(int(t),kind,bytes.fromhex(sql)) for t,kind,sql in (line.split('\t') for line in (out / (label + '-queries.stdout')).read_text().splitlines())]
    dml = [(t,sql) for t,kind,sql in queries if kind == 'Execute' and sql.startswith((b'INSERT INTO tcc_managed',b'UPDATE tcc_managed',b'DELETE FROM tcc_managed'))]
    committed, abandoned_dml = [], []
    for thread,sql in dml:
        session = [(k,s) for t,k,s in queries if t == thread]
        need(session.count(('Query',b'BEGIN')) == 1, 'Business transaction boundary differs')
        if ('Query',b'COMMIT') in session:
            need(session.count(('Query',b'COMMIT')) == 1, 'Business transaction committed repeatedly')
            committed.append(sql)
        else:
            abandoned_dml.append((thread,sql))
    expected = [f'INSERT INTO tcc_managed(id,v) VALUES({index},7)'.encode() for index in [1,2]]
    terminal = [(f'UPDATE tcc_managed SET v={18 if context_report and index==2 else 14} WHERE id={index}' if direction == 'commit' else f'DELETE FROM tcc_managed WHERE id={index}').encode() for index in [1,2]]
    need(collections.Counter(committed) == collections.Counter(expected+terminal), 'Try or committed business terminal replayed')
    if mode == 'recover':
        abandoned = load('abandoned-mysql-session.json')
        need(abandoned['business_wait_observed'] is True and len(abandoned_dml) == 1
             and abandoned_dml[0][0] == abandoned['connection_id'] and abandoned_dml[0][1] in terminal,
             'Abandoned original business attempt not bound to real wait')
        need((out / (label + '-abandoned-session-count.stdout')).read_text().strip() == '0', 'Killed host SQL session remains')
        need((out / (label + '-killed-business.stdout')).read_text().strip() == '1\t7\n2\t7'
             and (out / (label + '-killed-fence.stdout')).read_text().strip() == '1\n1', 'Killed attempt changed committed business/Fence')
    else:
        need(not abandoned_dml, 'Normal case abandoned business DML')
    return dict(globals=1, branches=2, takeovers=int(mode == 'recover'), health_transitions=4, context_reports=report_count)


def verify(out, full=True):
    load = lambda name: json.loads((out / name).read_bytes())
    catalog = load('catalog.json')
    need(len({r['path'] for r in catalog}) == len(catalog) and {r['path'] for r in catalog} == {p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name != 'catalog.json'}, 'Catalog coverage differs')
    for row in catalog:
        need((out / row['path']).resolve().is_relative_to(out.resolve()) and sha(out / row['path']) == row['sha256'], 'Catalog digest differs')
    with zipfile.ZipFile(out / 'source-inputs.zip') as archive:
        sources = load('source-inputs.json')
        need(set(archive.namelist()) == {r['path'] for r in sources}, 'Source coverage differs')
        for row in sources:
            need(hashlib.sha256(archive.read(row['path'])).hexdigest() == row['sha256'] and sha(ROOT / row['path']) == row['sha256'], 'Executed source differs')
    result = load('result.json')
    context_report = result.get('context_report')
    need(context_report in [None,'immediate','delayed'], 'Unknown dynamic report mode')
    if full:
        need(result['versions'] == ['199','185'] and result['directions'] == ['commit','rollback'] and result['modes'] == ['normal','recover'] and result['globals'] == 8, 'Full GNU matrix missing')
    need(result['all_linux_tc_and_actors'] is True and result['full_host_gate'] is False, 'Runtime scope overstated')
    need(load('original-java.json')['jar_sha256'] == reg.JAR_SHA and load('original-java.json')['test_overlay'] is False, 'Original TC changed')
    tc = load('tc-started.json')
    need(tc['Image'] == JRE and tc['State']['Running'] is True and tc['State']['Pid'] > 0
         and tc['Config']['Entrypoint'] == ['java'] and 'org.springframework.boot.loader.launch.PropertiesLauncher' in tc['Config']['Cmd'], 'Actual Linux original TC missing')
    need(load('mysql-started.json')['Image'] == IMAGE, 'Actual pinned MySQL missing')
    for value in load('artifacts.json').values():
        path = Path(value['path']); header = path.read_bytes()[:64]
        need(sha(path) == value['sha256'] and header[:6] == b'\x7fELF\x02\x01' and int.from_bytes(header[18:20],'little') == 62, 'Actual GNU artifact differs')
    need(all(r['removed'] is True and r['image'] in [IMAGE,UBUNTU,JRE] for r in load('cleanup.json')), 'Owned Linux runtime remains')
    totals = collections.Counter()
    for version in result['versions']:
        compiler = (out / (version + '-rustc.stdout')).read_text()
        need(('rustc ' + ('1.99.0' if version == '199' else '1.85.0')) in compiler, 'Compiler version differs')
        components = load(version + '-components.json')
        need(len(components) == 5 and len({r['test'] for r in components}) == 5, 'GNU component coverage missing')
        for row in components:
            need(row['stopped']['State']['ExitCode'] == 0 and row['started']['Image'] == UBUNTU
                 and row['started']['Config']['User'] == '65532:65532', 'GNU component did not complete in owned image')
            need(b'test result: ok. 1 passed;' in (out / ('component-result-' + row['name'] + '.stdout')).read_bytes(), 'GNU component was skipped')
        component_queries = [(int(t), k, bytes.fromhex(s).decode()) for t,k,s in (line.split('\t') for line in (out / (version + '-component-queries.stdout')).read_text().splitlines())]
        sessions = binding_semantic(load(version + '-binding-schema.json'), load(version + '-binding-retirement.json'), component_queries,
                                    (out / (version + '-component-physical.stdout')).read_text())
        need((out / (version + '-component-retired-sessions.stdout')).read_text().strip() == '0', 'Original failed probe sessions remain active')
        totals.update(components=len(components), probe_sessions=sessions)
        for direction in result['directions']:
            for mode in result['modes']:
                totals.update(verify_case(out, version, direction, mode, context_report))
    return dict(totals, full_host_gate=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('evidence', type=Path)
    parser.add_argument('--partial', action='store_true')
    args = parser.parse_args()
    print(json.dumps(verify(args.evidence, not args.partial), sort_keys=True))
