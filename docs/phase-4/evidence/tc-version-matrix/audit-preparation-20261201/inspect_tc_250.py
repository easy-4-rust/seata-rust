"""Verify released source Git blobs and stage original server jars without rewriting."""
import hashlib
import io
import json
from pathlib import Path
import tarfile
import zipfile
from prepare_tc_250 import ROOT, COMMIT, digest
from tc_250_release import catalog


def run():
    out=ROOT/'docs/phase-4/evidence/tc-version-matrix/preparation-20261201'
    preparation=json.loads((out/'preparation.json').read_bytes());assert preparation['commit']==COMMIT
    artifacts={row['kind']:row for row in preparation['artifacts']}
    for row in artifacts.values():assert digest(Path(row['path']),'sha512')==row['sha512']
    tree=json.loads((out/'official-git-tree.json').read_bytes());commit=json.loads((out/'official-commit.json').read_bytes())
    assert tree['truncated'] is False and tree['sha']==commit['tree']['sha'] and commit['sha']==COMMIT
    blobs={row['path']:row for row in tree['tree'] if row['type']=='blob'}
    verified=[];unmapped=[];seen=set();mismatches=[]
    with tarfile.open(artifacts['src']['path'],'r:gz') as archive:
        prefix='apache-seata-2.5.0-incubating-src/'
        for member in archive.getmembers():
            if not member.isfile():continue
            assert member.name.startswith(prefix);relative=member.name[len(prefix):];raw=archive.extractfile(member).read();seen.add(relative)
            blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
            row=dict(path=relative,git_blob=blob,sha256=hashlib.sha256(raw).hexdigest())
            if relative not in blobs:unmapped.append(row)
            elif blob!=blobs[relative]['sha']:mismatches.append(row|dict(expected_git_blob=blobs[relative]['sha']))
            else:verified.append(row)
    comparison=dict(commit=COMMIT,tree=tree['sha'],matching=verified,mismatches=mismatches,archive_only=unmapped,git_only=sorted(set(blobs)-seen))
    (out/'source-git-comparison.json').write_text(json.dumps(comparison,indent=2)+'\n')
    assert not mismatches,'Official source distribution differs from the pinned Git blobs'
    required=['script/server/db/mysql.sql','server/src/main/java/org/apache/seata/server/ServerApplication.java','core/src/main/java/org/apache/seata/core/protocol/RegisterRMRequest.java','core/src/main/java/org/apache/seata/core/protocol/RegisterTMRequest.java']
    assert set(required)<={r['path'] for r in verified},'Required source provenance missing'
    destination=Path('D:/codex-builds/seata-official-250-preparation-20261201/original-server');destination.mkdir(exist_ok=True)
    selected=[];manifest=None
    with tarfile.open(artifacts['bin']['path'],'r:gz') as archive:
        prefix='apache-seata-2.5.0-incubating-bin/seata-server/'
        for member in archive.getmembers():
            if not member.isfile() or not member.name.startswith(prefix):continue
            relative=member.name[len(prefix):]
            if not (relative.startswith(('lib/','conf/')) or relative=='target/seata-server.jar'):continue
            target=(destination/relative).resolve();assert target.is_relative_to(destination.resolve())
            raw=archive.extractfile(member).read();target.parent.mkdir(parents=True,exist_ok=True)
            if target.exists():assert target.read_bytes()==raw,'Original distribution extraction changed'
            else:target.write_bytes(raw)
            selected.append(dict(path=relative,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
            if relative=='target/seata-server.jar':
                with zipfile.ZipFile(io.BytesIO(raw)) as jar:
                    manifest=jar.read('META-INF/MANIFEST.MF').decode();assert 'org/springframework/boot/loader/PropertiesLauncher.class' in jar.namelist()
    assert manifest and 'Implementation-Version: 2.5.0' in manifest and 'Start-Class: org.apache.seata.server.ServerApplication' in manifest
    (out/'original-server-manifest.txt').write_bytes(manifest.encode('utf-8'))
    profile=dict(status='STAGED_ORIGINAL_SERVER_ONLY',path=str(destination),jar='target/seata-server.jar',launcher='org.springframework.boot.loader.PropertiesLauncher',loader_path='/original-server/lib,/mysql-driver.jar',files=selected,server_jars=sum(row['path'].startswith('lib/') and row['path'].endswith('.jar') for row in selected),runtime_transactions=0,full_matrix_complete=False,whole_plan_complete=False)
    (out/'runtime-profile.json').write_text(json.dumps(profile,indent=2)+'\n')
    catalog(out)
    print(json.dumps(dict(matching_git_blobs=len(verified),archive_only=len(unmapped),git_only=len(comparison['git_only']),mismatches=0,server_jars=profile['server_jars'],runtime_transactions=0)))


if __name__=='__main__':run()
