"""Independently bind TCC probe results to captured SQL, sources and exact binaries."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
MARKER = 'SELECT 1 FROM seata_rs_tcc_fence_v1 LIMIT 0 FOR UPDATE'
CASES = {'fence_column': False, 'context_column': True, 'fence_default': False,
         'fence_engine': False, 'fence_trigger': False, 'context_trigger': True}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def semantic(schema, retirement, queries, physical):
    need(schema['missing_context_rejected'] is True and schema['legacy_without_context_passed'] is True,
         'Optional context compatibility missing')
    need(len(schema['cases']) == 6 and {r['name'] for r in schema['cases']} == set(CASES), 'Schema cases missing')
    for row in schema['cases']:
        need(row['static_passed'] is CASES[row['name']] and row['reporting_rejected'] is True
             and row['restored'] is True, 'Schema mutation admitted or restoration missing')
    need(schema['business_and_control_rows'] == 0 and physical.strip() == '0\t0\t0', 'Probe wrote rows')
    failed = {retirement['cancelled_connection'], retirement['timed_out_connection']}
    need(len(failed) == 2 and retirement['remaining_failed_sessions'] == 0
         and retirement['post_failure_check_passed'] is True, 'Retirement/resume missing')
    ids = {thread for thread, kind, sql in queries if sql == MARKER and kind == 'Execute'}
    need(len(ids) == 31 and failed <= ids, 'Exact original probe session population differs')
    for thread in ids:
        session = [(kind, sql) for t, kind, sql in queries if t == thread]
        need(('Query', 'BEGIN') in session and ('Query', 'ROLLBACK') in session and ('Quit', '') in session,
             'Probe did not rollback and retire original session')
        for kind, sql in session:
            if kind in ['Query', 'Prepare', 'Execute']:
                verb = sql.split(None, 1)[0].upper()
                need(verb in ['SELECT', 'SHOW', 'SET', 'BEGIN', 'ROLLBACK'], 'Probe executed write/end: ' + verb)
    return len(ids)


def verify(out):
    load = lambda p: json.loads(p.read_text(encoding='utf-8'))
    catalog = load(out / 'catalog.json')
    need(len({r['path'] for r in catalog}) == len(catalog), 'Duplicate catalog path')
    for row in catalog:
        path = (out / row['path']).resolve()
        need(path.is_relative_to(out.resolve()) and sha(path) == row['sha256'], 'Evidence catalog mismatch')
    source_rows = load(out / 'source-inputs.json')
    with zipfile.ZipFile(out / 'source-inputs.zip') as archive:
        need(set(archive.namelist()) == {r['path'] for r in source_rows}, 'Source archive coverage differs')
        for row in source_rows:
            need(hashlib.sha256(archive.read(row['path'])).hexdigest() == row['sha256'], 'Archived source mismatch')
            need(sha(ROOT / row['path']) == row['sha256'], 'Executed source differs: ' + row['path'])
    need(load(out / 'cleanup.json')['owned_container_removed'] is True, 'Runtime cleanup missing')
    commands = load(out / 'commands.json')
    need(all(r['exit_code'] == (1 if r['label'] == 'confirm-removed' else 0) for r in commands), 'Command failure')
    controls = 0
    sessions = 0
    for version, expected in [('199', '1.99.0'), ('185', '1.85.0')]:
        need(('rustc ' + expected) in (out / (version + '-rustc.stdout')).read_text(), 'Wrong compiler version')
        case = out / version
        execution = load(case / 'execution.json')
        need(execution['exit_code'] == 0 and sha(Path(execution['binary'])) == execution['sha256'], 'Actual binary missing/differs')
        need('test result: ok. 2 passed;' in (case / 'test.stdout').read_text(), 'Tests did not execute')
        schema = load(case / 'binding-schema.json')
        retirement = load(case / 'binding-retirement.json')
        queries = [(int(thread), kind, bytes.fromhex(sql).decode('utf-8')) for thread, kind, sql in
                   (line.split('\t') for line in (out / (version + '-queries.stdout')).read_text().splitlines())]
        physical = (out / (version + '-physical-rows.stdout')).read_text()
        sessions += semantic(schema, retirement, queries, physical)
        # 故意破坏原证据的副本；每个控制必须因语义校验失败，不能靠目录/hash 失败充数。
        bad = copy.deepcopy(schema)
        bad['cases'][0]['reporting_rejected'] = False
        bad_optional = copy.deepcopy(schema)
        bad_optional['legacy_without_context_passed'] = False
        bad_retirement = dict(retirement, timed_out_connection=retirement['cancelled_connection'])
        thread = next(t for t, kind, sql in queries if kind == 'Execute' and sql == MARKER)
        variants = [(bad, retirement, queries, physical), (bad_optional, retirement, queries, physical),
                    (schema, bad_retirement, queries, physical),
                    (schema, retirement, queries + [(thread, 'Query', 'COMMIT')], physical),
                    (schema, retirement, queries + [(thread, 'Execute', 'INSERT INTO tcc_managed VALUES(1,1)')], physical),
                    (schema, retirement, [(t, k, q) for t, k, q in queries if not (t == thread and q == 'ROLLBACK')], physical),
                    (schema, retirement, queries, '0\t0\t1')]
        for variant in variants:
            try:
                semantic(*variant)
            except ValueError:
                controls += 1
            else:
                raise ValueError('Invalid evidence was accepted')
    need(load(out / 'result.json')['full_host_gate'] is False, 'Binding evidence claims full host gate')
    return dict(probe_sessions=sessions, rejected_semantic_controls=controls, full_host_gate=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('evidence', type=Path)
    print(json.dumps(verify(parser.parse_args().evidence), sort_keys=True))
