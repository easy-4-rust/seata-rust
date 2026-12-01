"""Copy immutable selected original GNU results; never rerun successful transactions."""
import json
from pathlib import Path
import shutil
from tc250_runtime import ROOT
from tc250_owned_service import save,sha
from verify_tc250_gnu_matrix import verify
from tc250_gnu_remainder import BASE_PACKET,BASE_CATALOG_SHA

REMAINDER=ROOT/'docs/phase-4/evidence/tc-version-matrix/gnu-remainder-20261201_112057_3ee9327c'
BUNDLE=REMAINDER.parent/('gnu-bundle-'+REMAINDER.name.removeprefix('gnu-remainder-'))


def catalog(folder):
    save(folder/'catalog.json',[dict(path=p.relative_to(folder).as_posix(),sha256=sha(p)) for p in sorted(folder.rglob('*')) if p.is_file() and p!=folder/'catalog.json'])


def assemble():
    assert sha(BASE_PACKET/'catalog.json')==BASE_CATALOG_SHA
    BUNDLE.mkdir();members=[];cases=[]
    for role,source in [('primary',BASE_PACKET),('remainder',REMAINDER)]:
        target=BUNDLE/'runs'/role;shutil.copytree(source,target);selected=json.loads((source/'cases.json').read_bytes());cases+=selected
        for case in selected:shutil.copytree(source/case['folder'],BUNDLE/case['folder'])
        members.append(dict(role=role,packet=source.relative_to(ROOT).as_posix(),catalog_sha256=sha(source/'catalog.json'),selected_folders=[r['folder'] for r in selected]))
    save(BUNDLE/'assembly.json',dict(status='TC250_GNU_EXISTING_RESULTS_ASSEMBLED',members=members,runtime_transactions_repeated=False));save(BUNDLE/'cases.json',cases)
    save(BUNDLE/'result.json',dict(status='TC250_GNU_MATRIX_ASSEMBLED',cases=12,globals=20,branches=20,versions=['1.99','1.85'],platform='x86_64-unknown-linux-gnu',original_tc='2.5.0',runtime_transactions_repeated=False,recovery_matrix_complete=False,full_matrix_complete=False,whole_plan_complete=False))
    catalog(BUNDLE);return verify(BUNDLE)


if __name__=='__main__':print(json.dumps(assemble(),sort_keys=True))
