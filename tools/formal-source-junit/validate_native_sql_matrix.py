"""Independent initial SQL matrix audit: data, Undo, exact locks, original frames and Java parser."""
import argparse
import hashlib
import json
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT, module, need, reg, sha


def normalize(value):
    if isinstance(value, dict): return {k: normalize(v) for k, v in value.items() if k != '@class'}
    if isinstance(value, list):
        if len(value) == 2 and isinstance(value[0], str) and value[0].startswith('java.util.') and isinstance(value[1], list): return normalize(value[1])
        return [normalize(v) for v in value]
    return value


def verify(out, full):
    names = set()
    for row in json.loads((out / 'catalog.json').read_bytes())['members']:
        name = row['path']; need(not Path(name).is_absolute() and '..' not in Path(name).parts and name not in names, 'Invalid member')
        names.add(name); need(sha(out / name) == row['sha256'], 'Catalog member differs')
    need(names == {p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name != 'catalog.json'}, 'Catalog coverage differs')
    result = json.loads((out / 'result.json').read_bytes()); versions, directions = result['versions'], result['directions']
    scalar=result.get('matrix_kind','initial')=='scalar_functions'
    numeric=result.get('matrix_kind')=='numeric_functions'
    string=result.get('matrix_kind')=='string_functions'
    case_expression=result.get('matrix_kind')=='case_expressions'
    selection=result.get('matrix_kind')=='dml_selection'
    need(result.get('matrix_kind','initial') in ['initial','scalar_functions','case_expressions','dml_selection','numeric_functions','string_functions'],'Unknown matrix kind')
    accepted,rejected,no_match=(16,26,4) if scalar or numeric or string else (48,36,7)
    reference_prefix='scalar-function' if scalar else 'write-like'
    if numeric:reference_prefix='numeric-function'
    if string:reference_prefix='string-function'
    if case_expression:accepted,rejected,no_match=16,26,4;reference_prefix='case-expression'
    if selection:accepted,rejected,no_match=16,26,4;reference_prefix='dml-selection'
    if full: need(versions == ['1.99', '1.85'] and directions == ['commit', 'rollback'], 'Full matrix missing')
    need(result['status'] == 'passed' and result['accepted'] == accepted and result['rejected'] == rejected
         and result['execution_rejected'] == 1 and result['globals'] == accepted * len(versions) * len(directions)
         and result['mocks'] is False and result['tc_sha256'] == reg.JAR_SHA, 'Native scope/count differs')
    for row in json.loads((out / 'source-inputs.json').read_bytes()):
        need(sha(ROOT / row['path']) == row['sha256'] == sha(out / 'source' / row['path']), 'Executed source differs')
    for row in json.loads((out / 'dependencies.json').read_bytes()): need(sha(Path(row['path'])) == row['sha256'], 'Java dependency differs')
    asset='mysql_string_function_matrix.json' if string else ('mysql_numeric_function_matrix.json' if numeric else ('mysql_dml_selection_matrix.json' if selection else ('mysql_case_expression_matrix.json' if case_expression else ('mysql_scalar_function_matrix.json' if scalar else 'mysql_sql_matrix.json'))))
    matrix = json.loads((ROOT / ('crates/seata_db_mysql/tests/data/'+asset)).read_bytes())
    cases = {c['id']: c for c in matrix['accepted']}; need(len(cases) == accepted and len(matrix['rejected']) == rejected, 'Matrix asset differs')
    reference = json.loads((out / ('java-'+reference_prefix+'-reference.json')).read_bytes())
    need(reference['no_match'] == no_match and reference['collation'] == 'utf8mb4_0900_ai_ci', 'Original JDBC no-match/collation differs')
    case_prefix='selection_' if selection else ('case_' if case_expression else ('func_' if scalar or numeric or string else 'like_'))
    need(len(reference['cases']) == (16 if scalar or numeric or string or case_expression or selection else 20) and {r['id'] for r in reference['cases']} == {id for id in cases if id.startswith(case_prefix)}, 'Original Druid coverage differs')
    for row in reference['cases']:
        need(row['table'].replace('`','') == 'sql_matrix_records' and (scalar or numeric or string or case_expression or selection or 'LIKE' in row['where'].upper()) and row['rollback_restored'] is True
             and row['rows'] == cases[row['id']]['expected'] and row['affected'] > 0, 'Original Druid/JDBC result differs')
        if selection:need(row['selected']==cases[row['id']]['selected'] and row['order'] and 'ORDER BY' in row['order'].upper(),'Original parameter-aware Druid selection differs')
    for version in versions:
        for direction in directions:
            value = json.loads((out / (version+'-'+direction) / 'no-match.json').read_bytes())
            need(value == dict(cases=no_match, affected_rows=0, undo_logs=0, rows=matrix['seed']), 'Rust zero-match image/Undo differs')
    binaries = json.loads((out / 'rust-binaries.json').read_bytes()); commands = json.loads((out / 'commands.json').read_bytes())
    need(all(c['exit_code'] == 0 for c in commands), 'Native command failed')
    for version in versions:
        need(sha(Path(binaries[version]['path'])) == binaries[version]['sha256'], 'Rust binary differs')
        need(('rustc ' + version + '.0').encode() in (out / ('rustc-' + version + '.stdout')).read_bytes(), 'Rust version differs')
        need(b'test result: ok. 1 passed;' in (out / ('classify-' + version + '.stdout')).read_bytes(), 'Classifier did not execute')
        need(any(c['label'] == 'clippy-' + version and c['argv'][-2:] == ['-D', 'warnings'] for c in commands), 'Strict Clippy missing')
    observations = json.loads((out / 'observations.json').read_bytes())
    need(len(observations) == result['globals'] and {(o['version'], o['direction'], o['id']) for o in observations}
         == {(v, d, id) for v in versions for d in directions for id in cases}, 'Observed coverage differs')
    oracle = json.loads((out / 'java-oracle.json').read_bytes())
    need(oracle['jackson'] == '2.18.3' and len(oracle['cases']) == len(observations), 'Original Java parser coverage differs')
    decoder = module('initial_sql_matrix_wire', ROOT / 'tools/java-go-at-shared-lock/wire.py')
    def decode(row):
        if row['payload_type'] != 111: return decoder.decode(row)
        # 原 TC 的定期单向清理指令；独立读原帧，不把它误算成分支业务或改写报文。
        frame = bytes.fromhex(row['frame_hex']); head = int.from_bytes(frame[7:9], 'big')
        need(frame[:3] == b'\xda\xda\x01' and int.from_bytes(frame[3:7], 'big') == len(frame)
             and frame[10:12] == b'\x01\x00' and head == 16 and frame[9] == row['kind'] == 2
             and row['direction'] == 'tc-to-sdk' and hashlib.sha256(frame).hexdigest() == row['sha256']
             and int.from_bytes(frame[12:16], 'big', signed=True) == row['id']
             and int.from_bytes(frame[head:head+2], 'big') == 111, 'Invalid original cleanup envelope')
        reader = decoder.Reader(frame[head+2:]); branch_type = reader.integer(1); resource = reader.string(); days = reader.integer(2, True); reader.end()
        need(branch_type == 0 and days == 7 and resource.startswith('jdbc:mysql://127.0.0.1:'), 'Original cleanup fields differ')
        return dict(code=111, resource=resource, days=days)
    xids = set(); completed = set()
    for observation in observations:
        version, direction, id = observation['version'], observation['direction'], observation['id']
        case = cases[id]; label = version + '-' + direction; prefix = label + '-' + id; folder = out / label
        phase = json.loads((folder / (id + '.held.json')).read_bytes()); xid, branch = phase['xid'], phase['branch_id']
        need(phase == observation['phase'] and xid not in xids and phase['checksum_persisted'] is True, 'Phase identity differs'); xids.add(xid)
        command = json.loads((folder / 'command.json').read_bytes())
        need(command['argv'][0] == binaries[version]['path'] and command['sha256'] == binaries[version]['sha256'], 'Executed binary differs')
        need(b'test result: ok. 1 passed;' in (folder / 'client-stdout.log').read_bytes(), 'Native test missing')
        rejected = json.loads((folder / 'execution-rejected.json').read_bytes())
        need(rejected == dict(cases=1, reason='primary key update', rows=matrix['seed']), 'Metadata rejection differs')
        rows = [json.loads(line) for line in (out / (prefix + '-business.stdout')).read_text().splitlines()]
        need(rows == case['expected'] == phase['phase_one'], 'Independent phase one differs')
        before = {r[0]: r for r in matrix['seed']}; after = {r[0]: r for r in case['expected']}
        changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
        lock = phase['lock']; need(lock.startswith('sql_matrix_records:') and {int(k) for k in lock.split(':', 1)[1].split(',')} == changed, 'Exact lock keys differ')
        tc_rows = [line.split('\t') for line in (out / (prefix + '-tc.stdout')).read_text().splitlines()]
        need(tc_rows[0] == [xid, str(branch), phase['resource'], '2'] and len(tc_rows) == len(changed) + 1
             and all(r[:3] == [xid, str(branch), 'sql_matrix_records'] for r in tc_rows[1:])
             and {int(r[3]) for r in tc_rows[1:]} == changed, 'Independent TC rows differ')
        undo = (folder / (id + '.undo.json')).read_bytes(); digest = hashlib.sha256(undo).hexdigest()
        raw = (out / (prefix + '-undo.stdout')).read_text().strip().split('\t')
        need(bytes.fromhex(raw[0]) == undo and raw[1].lower() == digest and raw[2:] == ['1', '1'], 'Atomic Undo SHA differs')
        graph = json.loads(undo); logs = graph['sqlUndoLogs'][1]
        need(graph['xid'] == xid and graph['branchId'] == branch and len(logs) == 1, 'Original Undo identity differs')
        log = logs[0]; kind = case['sql'].split()[0].upper()
        need(log['sqlType'] == kind and log['tableName'] == 'sql_matrix_records', 'Original SQL Undo kind differs')
        for image, expected in [('beforeImage', [] if kind == 'INSERT' else [before[k] for k in sorted(changed)]),
                                ('afterImage', [] if kind == 'DELETE' else [after[k] for k in sorted(changed)])]:
            decoded = []
            for row in normalize(log[image])['rows']:
                fields = {f['name']: f for f in row['fields']}
                need(set(fields) == {'id', 'v', 'note'} and fields['id']['type'] == fields['v']['type'] == 4
                     and fields['note']['type'] == 12 and fields['id']['keyType'] == 'PRIMARY_KEY', 'Original JDBC field model differs')
                decoded.append([fields[n]['value'] for n in ['id', 'v', 'note']])
            need(sorted(decoded, key=lambda r: r[0]) == expected, 'Original before/after values differ')
            if selection and (image=='beforeImage' or kind=='UPDATE'):
                need([r[0] for r in decoded]==case['selected'],'Original DML selection image order differs')
        java_path = folder / (id + '.undo.json.java.json')
        need(normalize(graph) == normalize(json.loads(java_path.read_bytes())), 'Java parser changed semantic fields')
        java_observation, = [r for r in oracle['cases'] if r['path'] == label + '/' + id + '.undo.json']
        need(java_observation['xid'] == xid and java_observation['branch_id'] == branch and java_observation['logs'] == 1, 'Original Java read differs')
        terminal = [c for c in commands if c['label'].startswith(prefix + '-terminal')]
        need(terminal and (out / (terminal[-1]['label'] + '.stdout')).read_bytes().strip() == b'0\t0\t0\t0', 'TC/normal Undo remains')
        final = [json.loads(line) for line in (out / (prefix + '-final.stdout')).read_text().splitlines()]
        need(final == observation['final'] == (case['expected'] if direction == 'commit' else matrix['seed']), 'Final business differs')
        recovery = (out / (prefix + '-recovery.stdout')).read_text().strip().split('\t')
        need(recovery[:4] == (['1','0','1','1'] if direction == 'commit' else ['2','1','0','1']) and recovery[4].lower() == digest, 'Recovery history/checksum differs')
        completed.add((xid, branch))
        fences = [r.split('\t') for r in (out / (prefix + '-fences.stdout')).read_text().splitlines()]
        need(['\t'.join(r) for r in fences] == observation['fences'] and all(r[2] == '1' and (r[0], int(r[1])) in completed for r in fences), 'Unexpected Undo/fence')
        frames = [(r, decode(r)) for r in json.loads((folder / 'proxy-events.json').read_bytes()) if r['event'] == 'wire']
        proxy = json.loads((folder / 'proxy-result.json').read_bytes()); need(not proxy['errors'] and not proxy['field_translation'] and not proxy['fault_injection'], 'Proxy changed execution')
        registrations = [v for r, v in frames if r['direction'] == 'sdk-to-tc' and v['code'] == 11 and v['xid'] == xid]
        need(len(registrations) == 1 and registrations[0]['lock_key'] == lock and registrations[0]['resource'] == phase['resource'], 'Original registration differs')
        def reply(request, code):
            matches = [v for r, v in frames if r['direction'] == 'tc-to-sdk' and v['code'] == code
                       and v['connection'] == request['connection'] and v['id'] == request['id']]
            need(len(matches) == 1, 'Native response pairing differs'); return matches[0]
        registered = reply(registrations[0], 12)
        need(registered['result'] == 1 and registered['branch_id'] == branch, 'Original register response differs')
        reports = [v for r, v in frames if r['direction'] == 'sdk-to-tc' and v['code'] == 13 and v['xid'] == xid]
        need(len(reports) == 1 and reports[0]['branch_id'] == branch and reports[0]['status'] == 2
             and reply(reports[0], 14)['result'] == 1, 'Original phase-one report differs')
        decisions = [v for r, v in frames if r['direction'] == 'sdk-to-tc' and v['code'] == (7 if direction == 'commit' else 9) and v['xid'] == xid]
        need(len(decisions) == 1, 'Original TM decision missing')
        decided = reply(decisions[0], 8 if direction == 'commit' else 10)
        need(decided['result'] == 1 and decided['status'] in ({8, 9} if direction == 'commit' else {11}), 'Original TM decision response differs')
        code, reply_code, status = (3, 4, 5) if direction == 'commit' else (5, 6, 8)
        callbacks = [v for r, v in frames if r['direction'] == 'tc-to-sdk' and v['code'] == code and v['xid'] == xid]
        need(callbacks, 'Original callback missing')
        for request in callbacks:
            replies = [v for r, v in frames if r['direction'] == 'sdk-to-tc' and v['code'] == reply_code and v['connection'] == request['connection'] and v['id'] == request['id']]
            need(len(replies) == 1 and request['branch_id'] == branch and replies[0]['xid'] == xid and replies[0]['branch_id'] == branch
                 and replies[0]['result'] == 1 and replies[0]['status'] == status, 'Original callback pairing/status differs')
    lines = (out / 'oracle-class-load.log').read_text().splitlines()
    oracle_command, = [c for c in commands if c['label'] == 'java-oracle']
    classes = Path(oracle_command['argv'][oracle_command['argv'].index('-cp') + 1].split(';')[0])
    for compiled in (out / 'classes').rglob('*.class'):
        need(sha(compiled) == sha(classes / compiled.relative_to(out / 'classes')), 'Executed oracle class differs')
    need(any(' SqlMatrixUndoOracle source: ' in line and classes.as_posix() in line.replace('file:/D:', 'D:') for line in lines), 'Fresh oracle origin differs')
    for symbol, origin in [('org.apache.seata.rm.datasource.undo.parser.JacksonUndoLogParser', 'seata-rm-datasource-2.8.0-SNAPSHOT.jar'),
                            ('com.fasterxml.jackson.databind.ObjectMapper', 'jackson-databind-2.18.3.jar')]:
        need(any(' ' + symbol + ' source: ' in line and origin in line for line in lines), 'Original Java class origin differs')
    like_lines = (out / (reference_prefix+'-class-load.log')).read_text(encoding='utf-8').splitlines()
    for symbol, origin in [('org.apache.seata.sqlparser.druid.mysql.MySQLUpdateRecognizer', 'seata-sqlparser-druid-2.8.0-SNAPSHOT.jar'),
                           ('org.apache.seata.sqlparser.druid.mysql.MySQLDeleteRecognizer', 'seata-sqlparser-druid-2.8.0-SNAPSHOT.jar'),
                           ('com.mysql.cj.jdbc.Driver', 'mysql-connector-java-8.0.27.jar')]:
        need(any(' ' + symbol + ' source: ' in line and origin in line for line in like_lines), 'Original Druid/JDBC class source differs')
    print('INITIAL_SQL_MATRIX_VERIFIED globals=' + str(len(xids)) + ' ' + sha(out / 'catalog.json'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('packet', type=Path); parser.add_argument('--full', action='store_true')
    args = parser.parse_args(); verify(args.packet, args.full)
