"""Instantiate complete, recataloged corrupt preparation packets and retain them."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from tc_250_release import catalog
from verify_tc_250_preparation import verify, read


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def run(base,work,recheck=False):
    base=Path(base).resolve();work=Path(work).resolve()
    assert work.is_relative_to(Path('D:/codex-builds').resolve()) and work.name.startswith('tc-250-preparation-controls-')
    baseline=verify(base)
    if recheck:
        prior=read(work/'result.json');assert prior['baseline']==baseline and prior['base_catalog_sha256']==hashlib.sha256((base/'catalog.json').read_bytes()).hexdigest()
        cases=[row['name'] for row in prior['controls']]
    else:
        work.mkdir();cases=['wrong-reviewed-archive-pin','rewritten-git-blob-map','omitted-source-file','promoted-runtime-claim','promoted-signature-claim','changed-manifest-bytes','wrong-launcher','omitted-staged-file','actual-staged-jar-corruption']
    results=[]
    for name in cases:
        target=work/name
        if not recheck:
            shutil.copytree(base,target)
            if name=='wrong-reviewed-archive-pin':
                value=read(target/'preparation.json');value['artifacts'][0]['sha512']='00'*64;save(target/'preparation.json',value)
                (target/'apache-seata-2.5.0-incubating-src.tar.gz.sha512').write_text('00'*64+'  apache-seata-2.5.0-incubating-src.tar.gz\n')
            elif name=='rewritten-git-blob-map':
                value=read(target/'official-git-tree.json');next(row for row in value['tree'] if row['type']=='blob')['sha']='00'*20;save(target/'official-git-tree.json',value)
            elif name=='omitted-source-file':
                value=read(target/'source-git-comparison.json');value['matching'].pop();save(target/'source-git-comparison.json',value)
            elif name in ['promoted-runtime-claim','promoted-signature-claim']:
                value=read(target/'preparation.json');value['runtime_transactions' if name=='promoted-runtime-claim' else 'signature_verification_performed']=1 if name=='promoted-runtime-claim' else True;save(target/'preparation.json',value)
            elif name=='changed-manifest-bytes':
                path=target/'original-server-manifest.txt';path.write_bytes(path.read_bytes()+b'\n')
            else:
                value=read(target/'runtime-profile.json')
                if name=='wrong-launcher':value['launcher']='org.springframework.boot.loader.launch.PropertiesLauncher'
                elif name=='omitted-staged-file':value['files'].pop()
                else:
                    original=Path(value['path']);stage=work/'corrupt-original-server';shutil.copytree(original,stage);path=stage/'target/seata-server.jar';raw=bytearray(path.read_bytes());raw[-1]^=1;path.write_bytes(raw);value['path']=str(stage)
                save(target/'runtime-profile.json',value)
            catalog(target)
        try:verify(target)
        except ValueError as error:reason=str(error)
        else:raise RuntimeError('Corrupt original TC preparation accepted: '+name)
        if recheck:assert reason==next(row['reason'] for row in prior['controls'] if row['name']==name)
        results.append(dict(name=name,reason=reason,rejected=True,catalog_recomputed=True))
    result=dict(baseline=baseline,base_catalog_sha256=hashlib.sha256((base/'catalog.json').read_bytes()).hexdigest(),retained_work=str(work),rejected=len(results),controls=results)
    if recheck:assert result==prior
    else:save(work/'result.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('evidence',type=Path);parser.add_argument('work',type=Path);parser.add_argument('--recheck',action='store_true');args=parser.parse_args();print(json.dumps(run(args.evidence,args.work,args.recheck),sort_keys=True))
