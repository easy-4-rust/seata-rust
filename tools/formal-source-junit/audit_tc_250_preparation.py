"""Verify published preparation evidence and retained negative cases offline."""
import argparse
import hashlib
from pathlib import Path
from tcc_binding_runtime import ROOT
from verify_tc_250_preparation import verify, read, need
from tc_250_preparation_controls import run as controls

SOURCES=['prepare_tc_250.py','inspect_tc_250.py','tc_250_release.py','verify_tc_250_preparation.py','tc_250_preparation_controls.py','audit_tc_250_preparation.py']


def audit(folder,recheck=False):
    folder=Path(folder).resolve();rows=read(folder/'catalog.json');names={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and p.name!='catalog.json'}
    need(len(rows)==len(names) and {r['path'] for r in rows}==names,'TC preparation audit catalog differs')
    for row in rows:
        path=(folder/row['path']).resolve();need(path.is_relative_to(folder) and hashlib.sha256(path.read_bytes()).hexdigest()==row['sha256'],'TC preparation audit file changed')
    post=read(folder/'post-sources.json');need(len(post)==len(SOURCES) and {r['path'] for r in post}=={'tools/formal-source-junit/'+name for name in SOURCES},'TC preparation checker source coverage differs')
    for row in post:need(hashlib.sha256((ROOT/row['path']).read_bytes()).hexdigest()==row['sha256']==hashlib.sha256((folder/Path(row['path']).name).read_bytes()).hexdigest(),'TC preparation checker source changed')
    packet=ROOT/'docs/phase-4/evidence/tc-version-matrix/preparation-20261201';positive=verify(packet)
    need(positive==read(folder/'independent-validation.json'),'TC preparation stored verdict differs')
    negatives=read(folder/'controls.json');work=Path(negatives['retained_work']).resolve()
    need(work.is_relative_to(Path('D:/codex-builds').resolve()) and work.name.startswith('tc-250-preparation-controls-'),'TC preparation controls escaped scope')
    need(negatives['baseline']==positive and negatives['base_catalog_sha256']==hashlib.sha256((packet/'catalog.json').read_bytes()).hexdigest() and negatives['rejected']==9 and len(negatives['controls'])==9 and len({r['name'] for r in negatives['controls']})==9,'TC preparation negative coverage differs')
    if recheck:need(controls(packet,work,True)==negatives,'TC preparation retained negatives differ')
    else:
        for row in negatives['controls']:
            try:verify(work/row['name'])
            except ValueError as error:need(str(error)==row['reason'] and row['rejected'] is True and row['catalog_recomputed'] is True,'TC preparation negative reason changed')
            else:raise ValueError('TC preparation negative no longer rejects')
    return dict(positive,controls=9,checker_sources=len(SOURCES),retained_controls_rechecked=True)


if __name__=='__main__':
    import json
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--recheck-controls',action='store_true');args=parser.parse_args();print(json.dumps(audit(args.audit,args.recheck_controls),sort_keys=True))
