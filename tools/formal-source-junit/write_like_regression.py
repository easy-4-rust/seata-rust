"""Bind full SQL/Java TC execution to dual-Rust regressions and the actual pre-fix failures."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from java_writer_jdbc_profile_tc import ROOT, need, save, sha
from validate_native_sql_matrix import verify

BASELINE = '5877630b68bafe2c8744bbbde2ba8a0f8047073e'
PACKAGES = ['seata-at', 'seata-db-mysql', 'seata-orm-seaorm', 'seata-orm-rbatis', 'seata-client']


def run(packet):
    verify(packet, True)
    out = packet / 'regression'
    out.mkdir(exist_ok=False)
    frozen = {r['path']: r['sha256'] for r in json.loads((packet / 'source-inputs.json').read_bytes())}
    frozen[Path(__file__).relative_to(ROOT).as_posix()] = sha(Path(__file__))
    save(out / 'source-inputs.json', frozen)
    shutil.copyfile(__file__, out / 'write_like_regression.py')
    red = packet / 'red-executions'
    red.mkdir()
    initial = Path('D:/codex-builds/mysql-write-like-red')
    for name in ['1.99.log', '1.85.log', 'base_mysql_recognizer.rs', 'mysql_write_like.rs']:
        shutil.copyfile(initial / name, red / name)
    source = subprocess.check_output(['git','show', BASELINE + ':crates/seata_at/src/mysql/base_mysql_recognizer.rs'], cwd=ROOT)
    need(source == (red / 'base_mysql_recognizer.rs').read_bytes(), 'RED production source differs from baseline')
    save(red / 'baseline.json', dict(commit=BASELINE, production_path='crates/seata_at/src/mysql/base_mysql_recognizer.rs',
        production_sha256=sha(red / 'base_mysql_recognizer.rs'), test_sha256=sha(red / 'mysql_write_like.rs'),
        executions=[dict(version=v, exit_code=101, argv=['cargo','+'+v+'.0','test','-p','seata-at','--offline','--locked','--test','mysql_write_like']) for v in ['1.99','1.85']]))
    env = os.environ | dict(CARGO_HOME=str(ROOT.parent / '.seata-cargo-cache'), TEMP='D:/Temp', TMP='D:/Temp',
        CARGO_PROFILE_TEST_DEBUG='0', CARGO_PROFILE_DEV_DEBUG='0', CARGO_INCREMENTAL='0', CARGO_BUILD_JOBS='2')
    commands = []
    for version in ['1.99','1.85']:
        env['CARGO_TARGET_DIR'] = str(ROOT.parent / ('.seata-target-nodebug' if version == '1.99' else '.seata-target-nodebug-185'))
        clippy = ['cargo','+'+version+'.0','clippy','--offline','--locked']
        for package in PACKAGES: clippy.extend(['-p',package])
        clippy.extend(['--all-targets','--all-features','--','-D','warnings'])
        for suffix, argv in [('workspace',['cargo','+'+version+'.0','test','--offline','--locked','--workspace','--all-features']),('clippy',clippy)]:
            label = version+'-'+suffix
            print(label, flush=True)
            result = subprocess.run(argv, cwd=ROOT, env=env, capture_output=True, timeout=1200, creationflags=subprocess.CREATE_NO_WINDOW)
            (out / (label+'.stdout')).write_bytes(result.stdout)
            (out / (label+'.stderr')).write_bytes(result.stderr)
            commands.append(dict(label=label, argv=argv, exit_code=result.returncode))
            save(out / 'commands.json', commands)
            need(result.returncode == 0, label+': '+(result.stdout+result.stderr)[-3500:].decode(errors='replace'))
    need(all(sha(ROOT/name) == digest for name,digest in frozen.items()), 'Regression source drift')
    save(out / 'source-end.json', frozen)
    save(packet / 'catalog.json', dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p))
        for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    verify_regression(packet)


def verify_regression(packet):
    verify(packet, True)
    reference = {r['id']:r for r in json.loads((packet/'java-write-like-reference.json').read_bytes())['cases']}
    reference_meta = json.loads((packet/'java-write-like-reference.json').read_bytes())
    need(reference_meta['default_escape']==[1,1] and reference_meta['profile_escape']==[0,1] and 'NO_BACKSLASH_ESCAPES' in reference_meta['profile'], 'Default/profile escape boundary missing')
    observations = json.loads((packet/'observations.json').read_bytes())
    compared = 0
    for row in observations:
        if row['id'] in reference:
            need(row['phase']['affected_rows'] == reference[row['id']]['affected'], 'Original Java/Rust statement count differs')
            compared += 1
    need(compared == 80, 'Dual-version/direction Java affected-row comparison missing')
    out = packet / 'regression'
    need(sha(Path(__file__)) == sha(out/'write_like_regression.py'), 'Regression tool snapshot differs')
    inputs = json.loads((out/'source-inputs.json').read_bytes())
    need(inputs == json.loads((out/'source-end.json').read_bytes()), 'Regression source end differs')
    for name,digest in inputs.items():
        need(sha(ROOT/name) == digest, 'Current regression source differs: '+name)
    commands = json.loads((out/'commands.json').read_bytes())
    need(len(commands) == 4 and len({r['label'] for r in commands}) == 4 and all(r['exit_code']==0 for r in commands), 'Regression coverage/exit differs')
    by_label = {r['label']:r for r in commands}
    for version in ['1.99','1.85']:
        row = by_label[version+'-workspace']
        need(row['argv']==['cargo','+'+version+'.0','test','--offline','--locked','--workspace','--all-features'], 'Workspace command scope differs')
        raw = (out/(version+'-workspace.stdout')).read_bytes()
        groups = re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',raw)
        need([sum(int(g[i]) for g in groups) for i in range(3)]==[873,0,421], 'Full workspace count differs')
        clippy = by_label[version+'-clippy']['argv']
        need([clippy[i+1] for i,v in enumerate(clippy[:-1]) if v=='-p']==PACKAGES and clippy[-5:]==['--all-targets','--all-features','--','-D','warnings'], 'Strict package scope differs')
        red = (packet/('red-executions/'+version+'.log')).read_text(encoding='utf-8')
        need('test result: FAILED. 2 passed; 1 failed;' in red and 'update_and_delete_like_keep_where_bindings_and_original_sql ... FAILED' in red
             and 'Unsupported { feature: "expression/function/subquery/variable" }' in red, 'Actual missing-behavior RED differs')
    baseline = json.loads((packet/'red-executions/baseline.json').read_bytes())
    need(baseline['commit']==BASELINE and baseline['production_sha256']==sha(packet/'red-executions/base_mysql_recognizer.rs')
         and baseline['test_sha256']==sha(packet/'red-executions/mysql_write_like.rs'), 'RED source binding differs')
    print('WRITE_LIKE_REGRESSIONS_VERIFIED '+sha(packet/'catalog.json'),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('packet',type=Path)
    parser.add_argument('--verify-only',action='store_true')
    args=parser.parse_args()
    (verify_regression if args.verify_only else run)(args.packet)
