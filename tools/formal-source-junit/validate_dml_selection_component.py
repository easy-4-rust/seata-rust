"""Audit actual local selection separately from TC/persisted-Undo evidence."""
import argparse,json
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,need,sha


def catalog(out):
    seen=set()
    for row in json.loads((out/'catalog.json').read_bytes())['members']:
        name=row['path'];need(not Path(name).is_absolute() and '..' not in Path(name).parts and name not in seen,'Invalid component member');seen.add(name)
        need(sha(out/name)==row['sha256'],'Component member changed')
    need(seen=={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'},'Component coverage differs')


def verify(out):
    catalog(out)
    result=json.loads((out/'result.json').read_bytes())
    need(result==dict(status='passed',versions=['1.99','1.85'],scope='real DML selection and in-memory Undo images/local rollback only',tc_globals=0,persisted_undo=False),'Component scope differs')
    for name,digest in json.loads((out/'source-inputs.json').read_bytes()).items():need(sha(ROOT/name)==digest==sha(out/'source'/name),'Actual component source differs')
    need(all(row['exit_code']==0 for row in json.loads((out/'commands.json').read_bytes())),'Component command failed')
    binaries=json.loads((out/'binaries.json').read_bytes())
    expected=[[[4],[3]],[[2]],[[2],[1]],[[4]],[[4],[3],[2],[1]],[[2,2],[2,1],[1,2]],[[2]]]
    for version in ['1.99','1.85']:
        need(sha(Path(binaries[version]['path']))==binaries[version]['sha256'] and b'test result: ok. 1 passed;' in (out/('native-'+version+'.stdout')).read_bytes(),'Component actual executable/assertions absent')
        value=json.loads((out/version/'observations.json').read_bytes())
        need(value['zero_match_cases']==2 and value['rejected_cases']==6 and value['persisted_undo'] is False and value['tc_globals']==0,'Local rejection/zero match scope differs')
        need(value['final_rows']==[[1,10],[2,10],[3,20],[4,30]] and value['final_composite']==[[1,1,10],[1,2,10],[2,1,20],[2,2,20]],'Component rollback changed business rows')
        need(len(value['cases'])==7 and value['final_keywords']==[[1,10,0],[2,10,0]],'Component cases/keyword-column rollback missing')
        for case,keys in zip(value['cases'],expected):
            need(case['before_keys']==keys and case['affected']==len(keys) and case['after_keys']==(keys if case['sql'].startswith('UPDATE') else []),'Actual selected identity/order differs')
        need((out/('independent-'+version+'.stdout')).read_text().splitlines()==['1\t10','2\t10','3\t20','4\t30','1\t1\t10','1\t2\t10','2\t1\t20','2\t2\t20','1\t10\t0','2\t10\t0'],'Independent SQL rollback differs')
    print('DML_SELECTION_COMPONENT_VERIFIED '+sha(out/'catalog.json'))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);verify(parser.parse_args().packet.resolve())
