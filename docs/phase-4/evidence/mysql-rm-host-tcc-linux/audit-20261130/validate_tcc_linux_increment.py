"""Converge the exact GNU TCC increment and its AT/XA regression evidence."""
import argparse
import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
from tcc_binding_runtime import ROOT
from verify_linux_tcc_host import verify as tcc
from validate_linux_rm_host_recovery import verify as at
from validate_linux_xa_original_tc import verify as xa


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def load(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(audit, controls=False):
    catalog = load(audit / 'catalog.json')
    need({r['path'] for r in catalog} == {p.relative_to(audit).as_posix() for p in audit.rglob('*') if p.is_file() and p.name != 'catalog.json'}, 'Increment catalog coverage differs')
    for row in catalog:
        path = (audit / row['path']).resolve()
        need(path.is_relative_to(audit.resolve()) and sha(path) == row['sha256'], 'Increment audit digest differs')
    config = load(audit / 'increment.json')

    def packet(name):
        path = (ROOT / name).resolve()
        need(path.is_relative_to(ROOT.resolve()), 'Increment packet outside repository')
        return path

    tcc_path = packet(config['tcc'])
    tcc_result = tcc(tcc_path)
    at_results = [at(packet(name)) for name in config['at']]
    with contextlib.redirect_stdout(io.StringIO()) as output:
        xa(packet(config['xa']))
    xa_result = json.loads(output.getvalue().strip())
    need(xa_result['status'] == 'verified' and xa_result['globals'] == 8, 'XA regression scope differs')
    need({r['linux_rust'] for r in at_results} == {'1.99','1.85'}, 'AT compiler coverage differs')
    globals_count = tcc_result['globals'] + sum(r['original_tc_globals'] for r in at_results) + xa_result['globals']
    need(globals_count == 20, 'Qualified regression population differs')
    equality = load(audit / 'production-source-equality.json')
    rows = equality['files']; basis = equality['basis']
    need(basis == '723edfdcae6ac755054655d5af3f1bca26d41ec3', 'Increment production baseline changed')
    paths = [r['path'] for r in rows]
    need(len(set(paths)) == len(paths) == 897 and equality['full_workspace_rerun'] is False, 'Production/check scope differs')
    objects = subprocess.check_output(['git','cat-file','--batch'], cwd=ROOT,
        input=''.join(basis+':'+name+'\n' for name in paths).encode())
    cursor = 0
    for row in rows:
        end = objects.index(b'\n',cursor); size = int(objects[cursor:end].split()[2]); cursor = end+1
        previous = objects[cursor:cursor+size]; cursor += size+1
        need(hashlib.sha256(previous).hexdigest() == row['sha256'] == sha(ROOT / row['path']), 'Production source changed since baseline')
    checks = load(audit / 'checks.json')
    need(len(checks) == 6 and all(r['exit_code'] == 0 and sha(audit / r['path']) == r['sha256'] for r in checks), 'Targeted check evidence differs')
    need({(r['version'],r['scope']) for r in checks} == {(v,s) for v in ['199','185'] for s in ['gnu-clippy','native-tests','native-clippy']}, 'Targeted compiler/check coverage differs')
    need(all(r['tests'] == [3,0,0] for r in checks if r['scope'] == 'native-tests'), 'Native mode/preflight checks missing')
    control_result = load(tcc_path / 'validation-controls.json')
    need(control_result['rejected'] == len(control_result['controls']) == 23
         and all(r['rejected'] is True and r['catalog_recomputed'] is True for r in control_result['controls']), 'Semantic control scope differs')
    if controls:
        retained = Path(control_result['retained_work']).resolve()
        need(retained.is_relative_to(Path('E:/codex-builds').resolve()), 'Control artifacts outside owned workspace')
        for row in control_result['controls']:
            case = (retained / row['name']).resolve()
            need(case.is_relative_to(retained), 'Invalid retained semantic control path')
            try:
                tcc(case)
            except ValueError as error:
                need(str(error) == row['reason'], 'Semantic control failed for unexpected reason')
            else:
                raise ValueError('Corrupt control evidence accepted')
    need(config['whole_plan_complete'] is False and config['full_host_gate'] is False, 'Whole-plan scope overstated')
    return dict(status='verified', original_tc_globals=globals_count, tcc=tcc_result,
                at_globals=4, xa_globals=8, semantic_controls=23, production_files_unchanged=897,
                full_workspace_rerun=False, full_host_gate=False, whole_plan_complete=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('audit', type=Path)
    parser.add_argument('--controls', action='store_true')
    args = parser.parse_args()
    print(json.dumps(verify(args.audit,args.controls),sort_keys=True))
