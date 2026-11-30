"""独立检查原生 ORM 每块原回执、真实 MySQL 1062 与本地回滚证据。"""
import json
from java_writer_jdbc_profile_tc import need


def model(value, case, orm):
    need(value['model_rows'] == case['native_expected'] and value['native_count'] == len(case['expected'])
         and value['read_own_ids'] == [int(r[0]) for r in case['expected']]
         and value['native_returned_id'] == case['native_returned_id'], 'Native batch model/return differs')
    calls = value['statement_receipts']
    need(len(calls) == case['statements'] and [c['last_insert_id'] for c in calls] == case['statement_ids']
         and [c['rows'] for c in calls] == ([2, 2, 2] if case['statements'] == 3 else [3])
         and all(c['ok'] and c['arguments'] == c['parameters'] and c['arguments'] > 0
                 and '?' in c['sql'] and '中文' not in c['sql'] and '9007199254740993' not in c['sql'] for c in calls), 'Original batch receipts/bindings differ')
    if orm == 'rbatis':
        need(value['native_api'] == 'rbatis_insert_batch', 'Native rbatis API differs')
    else:
        sparse = case['id'] == 'batch_sparse'
        need(value['native_api'] == ('seaorm_insert_many_exec_without_returning' if sparse else 'seaorm_insert_many_exec')
             and value['returned_ids'] == ([] if sparse else case['statement_ids'])
             and value['count_returned'] == (3 if sparse else None), 'Native SeaORM API differs')


def failure(folder):
    value = json.loads((folder / 'batch-failure.json').read_bytes()); calls = value['calls']
    need(len(calls) == 2 and calls[0]['ok'] and calls[0]['rows'] == 2 and calls[0]['last_insert_id'] == 101
         and calls[1]['ok'] is False and all(c['arguments'] == c['parameters'] and '?' in c['sql'] for c in calls)
         and value['poisoned'] is True and value['uncommitted_visible_rows'] == 2
         and value['after_rollback_ids'] == [1, 2] and value['mysql_errors']
         and all(e[0] == 1062 and e[1] == '23000' for e in value['mysql_errors']), 'Real second-chunk failure/rollback differs')


def audit(out, versions, directions, cases, binaries, orm):
    for version in versions:
        folder = out / 'local' / version
        command = json.loads((folder / 'command.json').read_bytes())
        need(command['exit_code'] == 0 and command['argv'][0] == binaries[version]['path']
             and command['sha256'] == binaries[version]['sha256']
             and command['argv'][1:] == ['native_batch_receipts_and_failure_are_real', '--ignored', '--exact', '--nocapture']
             and b'test result: ok. 1 passed;' in (folder / 'stdout.log').read_bytes(), 'Native batch local test missing')
        model(json.loads((folder / 'batch-local.json').read_bytes()), cases['batch_generated'], orm)
        failure(folder)
        for direction in directions:
            folder = out / (version + '-' + direction)
            failure(folder)
            controls = json.loads((folder / 'batch-failure-controls.json').read_bytes())
            need(controls == [0, 0, 0, 0], 'Failure persisted global/branch/lock/normal Undo')
            history = json.loads((folder / 'batch-failure-history.json').read_bytes())
            need(len(history) == 2 and history[0] == history[1] and len(history[0]) == 2, 'Failure added branch history or Undo fence')
