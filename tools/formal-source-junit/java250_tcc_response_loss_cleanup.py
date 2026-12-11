"""Execute the actual TCC runner finally AST while preserving a primary failure."""
import ast
import hashlib
import json
from pathlib import Path
import time
import uuid
import zipfile

ROOT=Path(__file__).resolve().parents[2]


def main():
    token=time.strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-5/evidence'/('java250-tcc-loss-cleanup-'+token);out.mkdir()
    work=Path('D:/codex-builds')/('java250-tcc-loss-cleanup-'+token);work.mkdir()
    runner=ROOT/'tools/formal-source-junit/java250_tcc_response_loss.py';inputs=[Path(__file__),runner]
    rows=[dict(path=p.relative_to(ROOT).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in inputs]
    (out/'source-inputs.json').write_bytes((json.dumps(rows,indent=2)+'\n').encode())
    with zipfile.ZipFile(out/'source-inputs.zip','w',zipfile.ZIP_DEFLATED) as snapshot:
        for p in inputs:snapshot.write(p,p.relative_to(ROOT).as_posix())
    main_node=next(n for n in ast.parse(runner.read_text(encoding='utf-8')).body if isinstance(n,ast.FunctionDef) and n.name=='main')
    block=next(n for n in main_node.body if isinstance(n,ast.Try) and n.finalbody)
    body=ast.fix_missing_locations(ast.Module(body=block.finalbody,type_ignores=[]));stopped=[]
    namespace=dict(out=work,work=work,actor=object(),bridge=None,tc=None,tc_created=False,migration_created=False,created=False,
        actor_stdout=None,actor_stderr=None,stop=lambda name,*args:stopped.append(name),save=lambda *args:None,sha=lambda p:'unused')
    primary=RuntimeError('owned primary failure');observed=None
    try:
        try:raise primary
        finally:exec(compile(body,str(runner),'exec'),namespace)
    except RuntimeError as error:observed=error
    assert observed is primary and stopped==['java-actor']
    report=dict(kind='actual finally AST; mocked process stop; no containers',primary_error_preserved=True,stopped=stopped,passed=True,whole_plan_complete=False)
    (out/'result.json').write_bytes((json.dumps(report,indent=2)+'\n').encode());print(out);print(json.dumps(report))


if __name__=='__main__':main()
