"""Offline verification of original release archives, complete Git trees and staging."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile
import zipfile
from tc_250_release import BASE, COMMIT, TAG, TREE, CHECKSUMS
from prepare_tc_250 import digest


def need(condition,reason):
    if not condition:raise ValueError(reason)


def read(path):return json.loads(path.read_bytes())


def verify(out):
    out=Path(out).resolve();rows=read(out/'catalog.json');paths={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'}
    need(len(rows)==len(paths) and {r['path'] for r in rows}==paths,'TC preparation catalog coverage differs')
    for row in rows:
        path=(out/row['path']).resolve();need(path.is_relative_to(out) and hashlib.sha256(path.read_bytes()).hexdigest()==row['sha256'],'TC preparation catalog digest differs')
    preparation=read(out/'preparation.json');reference=read(out/'official-tag-reference.json');tag=read(out/'official-tag-object.json');commit=read(out/'official-commit.json');tree=read(out/'official-git-tree.json')
    need(preparation['status']=='ORIGINAL_DISTRIBUTIONS_PREPARED_ONLY' and preparation['tag']=='v2.5.0' and preparation['tag_object']==TAG and preparation['commit']==COMMIT and preparation['runtime_transactions']==0 and preparation['full_matrix_complete'] is False and preparation['whole_plan_complete'] is False and preparation['signature_verification_performed'] is False,'TC preparation scope/pin differs')
    need(reference['object']['sha']==TAG and tag['sha']==TAG and tag['tag']=='v2.5.0' and tag['object']['sha']==COMMIT and tag['object']['type']=='commit' and preparation['tag_signed']==tag['verification']['verified'] and commit['sha']==COMMIT and commit['tree']['sha']==TREE==tree['sha'] and tree['truncated'] is False,'TC official Git chain differs')
    entries=tree['tree'];by_path={r['path']:r for r in entries};need(len(by_path)==len(entries),'TC Git tree duplicates paths')
    children={}
    for row in entries:
        parent,_,name=row['path'].rpartition('/');children.setdefault(parent,[]).append((name,row))
    directories={p:r['sha'] for p,r in by_path.items() if r['type']=='tree'}|{'':TREE}
    for directory,expected in directories.items():
        raw=b''
        for name,row in sorted(children[directory],key=lambda pair:(pair[0]+('/' if pair[1]['type']=='tree' else '')).encode()):
            raw+=row['mode'].lstrip('0').encode()+b' '+name.encode()+b'\0'+bytes.fromhex(row['sha'])
        need(hashlib.sha1(b'tree '+str(len(raw)).encode()+b'\0'+raw).hexdigest()==expected,'TC Git directory object differs')
    artifacts={r['kind']:r for r in preparation['artifacts']};need(set(artifacts)=={'src','bin'} and len(preparation['artifacts'])==2,'TC original archive matrix differs')
    for kind,row in artifacts.items():
        name='apache-seata-2.5.0-incubating-'+kind+'.tar.gz';path=Path(row['path']).resolve()
        need(path.is_relative_to(Path('D:/codex-builds').resolve()) and path.name==name and row['url']==BASE+name and row['official_checksum_url']==BASE+name+'.sha512' and row['sha512']==CHECKSUMS[kind],'TC reviewed archive pin differs')
        checksum=re.findall(r'\b[a-fA-F0-9]{128}\b',(out/(name+'.sha512')).read_text());need(checksum==[CHECKSUMS[kind]],'TC original checksum response differs')
        need(path.stat().st_size==row['bytes'] and digest(path,'sha512')==CHECKSUMS[kind] and digest(path,'sha256')==row['sha256'],'TC original archive bytes differ')
    blobs={p:r['sha'] for p,r in by_path.items() if r['type']=='blob'};actual=[]
    with tarfile.open(artifacts['src']['path'],'r:gz') as archive:
        prefix='apache-seata-2.5.0-incubating-src/'
        for member in archive.getmembers():
            if not member.isfile():continue
            need(member.name.startswith(prefix),'TC source archive prefix differs');relative=member.name[len(prefix):];raw=archive.extractfile(member).read();blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
            need(blobs.get(relative)==blob,'TC source file differs from pinned Git blob');actual.append(dict(path=relative,git_blob=blob,sha256=hashlib.sha256(raw).hexdigest()))
    comparison=read(out/'source-git-comparison.json')
    need(len(actual)==len(blobs)==3575 and {r['path'] for r in actual}==set(blobs) and comparison==dict(commit=COMMIT,tree=TREE,matching=actual,mismatches=[],archive_only=[],git_only=[]),'TC complete source comparison differs')
    profile=read(out/'runtime-profile.json');stage=Path(profile['path']).resolve();need(stage.is_relative_to(Path('D:/codex-builds').resolve()) and profile['status']=='STAGED_ORIGINAL_SERVER_ONLY' and profile['runtime_transactions']==0 and profile['whole_plan_complete'] is False and profile['full_matrix_complete'] is False,'TC staged profile scope differs')
    selected=[];manifest=None
    with tarfile.open(artifacts['bin']['path'],'r:gz') as archive:
        prefix='apache-seata-2.5.0-incubating-bin/seata-server/'
        for member in archive.getmembers():
            if not member.isfile() or not member.name.startswith(prefix):continue
            relative=member.name[len(prefix):]
            if not (relative.startswith(('lib/','conf/')) or relative=='target/seata-server.jar'):continue
            path=(stage/relative).resolve();need(path.is_relative_to(stage),'TC extracted path escaped stage');raw=archive.extractfile(member).read();need(path.read_bytes()==raw,'TC staged original server bytes differ')
            selected.append(dict(path=relative,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
            if relative=='target/seata-server.jar':
                with zipfile.ZipFile(io.BytesIO(raw)) as jar:manifest=jar.read('META-INF/MANIFEST.MF').decode();need('org/springframework/boot/loader/PropertiesLauncher.class' in jar.namelist(),'TC original launcher missing')
    need(selected==profile['files'] and {p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file()}=={r['path'] for r in selected} and profile['server_jars']==212 and profile['jar']=='target/seata-server.jar' and profile['launcher']=='org.springframework.boot.loader.PropertiesLauncher' and profile['loader_path']=='/original-server/lib,/mysql-driver.jar','TC original runtime footprint differs')
    need((out/'original-server-manifest.txt').read_bytes()==manifest.encode() and 'Implementation-Version: 2.5.0' in manifest,'TC original manifest differs')
    return dict(status='ORIGINAL_TC_250_PREPARATION_VERIFIED',git_blobs=3575,git_directories=len(directories),server_jars=212,staged_files=len(selected),runtime_transactions=0,signature_verification_performed=False,full_matrix_complete=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('evidence',type=Path);args=parser.parse_args();print(json.dumps(verify(args.evidence),sort_keys=True))
