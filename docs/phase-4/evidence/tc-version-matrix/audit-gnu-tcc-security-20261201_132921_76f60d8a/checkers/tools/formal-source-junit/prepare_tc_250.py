"""Download original Apache 2.5.0 distributions to D and verify official SHA-512."""
import hashlib
import json
import os
from pathlib import Path
import re
import tarfile
import urllib.request
from tcc_binding_runtime import ROOT
from tc_250_release import BASE, COMMIT, TAG, CHECKSUMS, catalog


def digest(path,algorithm):
    value=hashlib.new(algorithm)
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1048576),b''):value.update(chunk)
    return value.hexdigest()


def run():
    work=Path('D:/codex-builds/seata-official-250-preparation-20261201');work.mkdir(exist_ok=True)
    out=ROOT/'docs/phase-4/evidence/tc-version-matrix/preparation-20261201';out.mkdir(parents=True,exist_ok=True)
    reference=json.loads((out/'official-tag-reference.json').read_bytes());tag=json.loads((out/'official-tag-object.json').read_bytes())
    assert reference['object']==dict(sha=TAG,type='tag',url='https://api.github.com/repos/apache/incubator-seata/git/tags/'+TAG)
    assert tag['sha']==TAG and tag['object']['sha']==COMMIT and tag['object']['type']=='commit' and tag['tag']=='v2.5.0'
    rows=[]
    for kind in ['src','bin']:
        name='apache-seata-2.5.0-incubating-'+kind+'.tar.gz';path=work/name;url=BASE+name
        checksum_path=out/(name+'.sha512')
        if not checksum_path.exists():
            with urllib.request.urlopen(url+'.sha512',timeout=60) as response:checksum_path.write_bytes(response.read(4096))
        checksum=checksum_path.read_text().strip();matches=re.findall(r'\b[a-fA-F0-9]{128}\b',checksum);assert len(matches)==1
        expected=matches[0].lower();assert expected==CHECKSUMS[kind],'Official checksum differs from the reviewed release pin'
        if not path.exists():
            temporary=path.with_suffix('.partial')
            with urllib.request.urlopen(url,timeout=60) as response,temporary.open('wb') as output:
                while chunk:=response.read(1048576):output.write(chunk)
            assert digest(temporary,'sha512')==expected,'Official distribution checksum differs'
            os.replace(temporary,path)
        assert digest(path,'sha512')==expected
        inventory=[]
        with tarfile.open(path,'r:gz') as archive:
            for member in archive.getmembers():
                resolved=(work/'inspection'/member.name).resolve();assert resolved.is_relative_to((work/'inspection').resolve()),'Archive member escaped owned scope'
                assert member.isfile() or member.isdir(),'Unexpected archive link or special member'
                inventory.append(dict(path=member.name,size=member.size,regular_file=member.isfile()))
        (out/(kind+'-archive-members.json')).write_text(json.dumps(inventory,indent=2)+'\n')
        rows.append(dict(kind=kind,path=str(path),url=url,bytes=path.stat().st_size,sha256=digest(path,'sha256'),sha512=expected,official_checksum_url=url+'.sha512',members=len(inventory)))
        print(kind,'official SHA-512 verified',path.stat().st_size,flush=True)
    result=dict(status='ORIGINAL_DISTRIBUTIONS_PREPARED_ONLY',tag='v2.5.0',tag_object=TAG,commit=COMMIT,artifacts=rows,tag_signed=tag['verification']['verified'],signature_verification_performed=False,runtime_transactions=0,full_matrix_complete=False,whole_plan_complete=False)
    (out/'preparation.json').write_text(json.dumps(result,indent=2)+'\n')
    catalog(out)
    print(json.dumps(dict(status=result['status'],runtime_transactions=0)))


if __name__=='__main__':run()
