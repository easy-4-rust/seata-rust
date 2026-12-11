"""Execute actual runner finally AST with a failing cohort and observable isolated stop hooks."""
import ast
import hashlib
import json
from pathlib import Path
import sys
import time
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    token = time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:8]
    out = ROOT / 'docs/phase-5/evidence' / ('go-at-cleanup-regression-' + token)
    work = Path('D:/codex-builds') / ('go-at-cleanup-regression-' + token)
    out.mkdir(); work.mkdir()
    (work / 'go-source-before.json').write_bytes(b'[]')
    inputs = [Path(__file__)] + [ROOT / 'tools/formal-source-junit' / name for name in
        ['go_at_linux_tc_crash.py', 'go_at_linux_tc_response_loss.py', 'go_at_rm_process_restart.py',
         'go_at_rm_pending_undo_restart.py', 'go_at_rm_inflight_rollback.py', 'go_at_commit_ack_loss.py']]
    rows = [dict(path=p.relative_to(ROOT).as_posix(), sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in inputs]
    (out / 'source-inputs.json').write_bytes((json.dumps(rows, indent=2) + '\n').encode())
    with zipfile.ZipFile(out / 'source-inputs.zip', 'w', zipfile.ZIP_DEFLATED) as snapshot:
        for path in inputs:
            snapshot.write(path, path.relative_to(ROOT).as_posix())
    results = []
    for path in inputs[1:]:
        tree = ast.parse(path.read_text(encoding='utf-8'))
        main_node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
        block = next(n for n in main_node.body if isinstance(n, ast.Try) and n.finalbody)
        body = ast.fix_missing_locations(ast.Module(body=block.finalbody, type_ignores=[]))
        stopped = []

        def cohort():
            raise RuntimeError('owned source drift')

        class Gate:
            def set(self):
                pass

        class FailingProxy:
            def stop(self):
                stopped.append('mysql-proxy')
                raise RuntimeError('owned proxy cleanup failure')

        namespace = dict(out=work, work=work, actor=object(), actor_label='go-actor', bridge=object(), tc=None,
            actor_stdout=None, actor_stderr=None, bridge_stdout=None, bridge_stderr=None,
            tc_created=False, migration_created=False, created=False,
            blocker=object() if path.name=='go_at_rm_inflight_rollback.py' else None, blocker_errors=[],
            release_blocker=lambda *args: stopped.append('mysql-blocker'),
            mysql_proxy=FailingProxy() if path.name=='go_at_commit_ack_loss.py' else None, gate_release=Gate(),
            cohort=cohort, save=lambda *args: None, sha=lambda p: 'unused-fixture-digest',
            stop=lambda name, *args: stopped.append(name))
        raised = None
        try:
            exec(compile(body, str(path), 'exec'), namespace)
        except RuntimeError as error:
            raised = str(error)
        expected=['go-actor','mysql-blocker','bridge'] if path.name=='go_at_rm_inflight_rollback.py' else ['go-actor','mysql-proxy','bridge'] if path.name=='go_at_commit_ack_loss.py' else ['go-actor','bridge']
        results.append(dict(runner=path.name, source_error=raised, stopped=stopped,
            passed=raised == 'owned source drift' and stopped == expected))
    report = dict(kind='isolated execution of actual finally AST; mocked process stop; no containers',
        results=results, all_passed=all(r['passed'] for r in results), whole_plan_complete=False)
    (out / 'result.json').write_bytes((json.dumps(report, indent=2) + '\n').encode())
    print(str(out)); print(json.dumps(report))
    assert report['all_passed'], 'source drift prevented owned process cleanup'


if __name__ == '__main__':
    main()
