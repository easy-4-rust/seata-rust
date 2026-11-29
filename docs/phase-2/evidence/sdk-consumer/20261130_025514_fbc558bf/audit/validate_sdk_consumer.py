"""Independent source/ZIP, real external dependency graph, API gate and MySQL packet audit."""
import argparse,hashlib,json,subprocess,tomllib,zipfile
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,need,sha

TARGET='x86_64-pc-windows-msvc'
def read(path):return json.loads(path.read_bytes())
def verify(out):
    rows=read(out/'catalog.json')['members'];names=[r['path'] for r in rows];need(len(names)==len(set(names)) and set(names)=={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'},'SDK evidence catalog scope differs')
    for row in rows:need(sha(out/row['path'])==row['sha256'],'SDK evidence member changed')
    audit=read(out/'audit/inputs.json');need(sha(Path(__file__))==sha(out/'audit/validate_sdk_consumer.py')==audit['verifier_sha256'],'SDK audit implementation differs')
    control=tomllib.loads((out/'audit/unpatched-Cargo.toml').read_text());need('patch' not in control and 'workspace' in control and set(control['dependencies'])=={'seata-db-mysql'},'Negative consumer did not omit application patches')
    result=read(out/'result.json');need(result==dict(status='passed',target=TARGET,profiles=4,cold_auth_sessions=4,wrong_password_denials=4,default_commit_denials=2,all_existing_versions_preserved=True,root_sdk_source_changed=False,whole_workspace_repeated=False,source_commit=result['source_commit']),'SDK result scope differs')
    for name,digest in read(out/'source-inputs.json').items():need(sha(ROOT/name)==sha(out/'source'/name)==digest,'SDK source tool/snapshot differs: '+name)
    need(b'FileNotFoundError' in (out/'tdd-red.log').read_bytes() and b'ValueError not raised' in (out/'zip-mode-red.log').read_bytes() and b'Bundle file set differs' in (out/'extracted-red.log').read_bytes(),'Executed TDD red evidence absent')
    commands=read(out/'commands.json');by_label={c['label']:c for c in commands};need(len(commands)==len(by_label),'Duplicate executed SDK command label')
    for command in commands:
        expected=101 if command['label'].endswith('-commit-closed') else 1 if command['label'].endswith('-wrong-password') else 0
        need(command['exit_code']==expected,'SDK executed command failed unexpectedly')
        if command['argv'][0]=='cargo' and command['label'] not in ['initialize-app-lock','unpatched-metadata']:need('--locked' in command['argv'],'Consumer command did not preserve its lock')
    need(b'Ran 9 tests' in (out/'packaging-tests.stderr').read_bytes() and (out/'packaging-tests.stderr').read_bytes().strip().endswith(b'OK'),'Packaging unit tests did not finish')
    descriptor=read(out/'bundle.json');need(descriptor['format']==1 and descriptor['source_commit']==result['source_commit'],'SDK source commit differs')
    need(descriptor['exporter_sha256']==sha(ROOT/'tools/export_sdk.py') and descriptor['template_sha256']==sha(ROOT/'tools/sdk_consumer/main.rs'),'SDK producer/template SHA differs')
    hashes={r['path']:r['sha256'] for r in descriptor['members']};modes={r['path']:r['mode'] for r in descriptor['members']};need(len(hashes)==len(descriptor['members']),'Duplicate SDK member')
    need(hashlib.sha256(b''.join((name+'\0'+hashes[name]+'\n').encode() for name in sorted(hashes) if name.startswith('sdk/'))).hexdigest()==descriptor['source_tree_sha256'],'SDK source tree SHA differs')
    with zipfile.ZipFile(out/'sdk-bundle.zip') as archive:
        need(len(archive.infolist())==len(hashes)+1 and set(archive.namelist())==set(hashes)|{'bundle.json'},'SDK ZIP closure differs')
        need(archive.read('bundle.json')==(out/'bundle.json').read_bytes(),'Archived SDK descriptor differs')
        need(archive.read('verify_bundle.py')==(ROOT/'tools/export_sdk.py').read_bytes() and b'SDK_BUNDLE_VERIFIED' in (out/'standalone-verifier.stdout').read_bytes(),'Standalone bundle verifier missing or changed')
        for member in archive.infolist():
            path=Path(member.filename);need(not path.is_absolute() and '..' not in path.parts and ':' not in member.filename and '\\' not in member.filename,'SDK ZIP path escapes')
            need(member.date_time==(2000,1,1,0,0,0) and member.compress_type==zipfile.ZIP_DEFLATED and member.external_attr>>16==modes.get(member.filename,0o100644),'SDK ZIP fixed metadata differs')
            if member.filename in hashes:need(hashlib.sha256(archive.read(member)).hexdigest()==hashes[member.filename],'SDK ZIP payload differs')
        manifest=tomllib.loads(archive.read('sdk/Cargo.toml').decode());selected=['Cargo.toml','Cargo.lock','LICENSE',*manifest['workspace']['members'],*[v['path'] for v in manifest['patch']['crates-io'].values()]]
        raw=subprocess.check_output(['git','ls-tree','-rz',descriptor['source_commit'],'--',*selected],cwd=ROOT);entries={}
        for line in raw.split(b'\0'):
            if not line:continue
            meta,name=line.split(b'\t',1);mode,kind,blob=meta.decode().split();need(kind=='blob' and mode in ['100644','100755'],'Source inventory includes a link');entries[name.decode()]=(blob,int(mode,8))
        need({'sdk/'+p for p in entries}=={p for p in hashes if p.startswith('sdk/')},'SDK export omitted or added tracked source')
        sources=list(entries)
        for offset in range(0,len(sources),200):
            group=sources[offset:offset+200];blobs=subprocess.check_output(['git','cat-file','--batch'],input=''.join(entries[p][0]+'\n' for p in group).encode(),cwd=ROOT);cursor=0
            for name in group:
                end=blobs.index(b'\n',cursor);header=blobs[cursor:end].split();size=int(header[2]);start=end+1;body=blobs[start:start+size];cursor=start+size+1
                need(header[1]==b'blob' and body==archive.read('sdk/'+name)==(ROOT/name).read_bytes() and modes['sdk/'+name]==entries[name][1],'Compiled SDK bytes do not match pinned Git/current source')
        seed=tomllib.loads(archive.read('sdk/Cargo.lock').decode())['package'];need(archive.read('app/Cargo.lock')==archive.read('sdk/Cargo.lock'),'Application lock was not seeded from SDK')
        app=tomllib.loads(archive.read('app/Cargo.toml').decode());need(app['features']['default']==[] and app['package']['rust-version']=='1.85' and app['workspace']['resolver']=='2','Consumer default/MSRV changed')
        need(app['patch']['crates-io']=={name:dict(path='../sdk/'+v['path']) for name,v in manifest['patch']['crates-io'].items()},'Application root patch closure differs')
        need(archive.read('app/src/main.rs')==(out/'consumer-main.rs').read_bytes()==(ROOT/'tools/sdk_consumer/main.rs').read_bytes(),'Exported application source differs')
        need(archive.read('app/Cargo.toml')==(out/'consumer-Cargo.toml').read_bytes(),'Captured application manifest differs')
    reproducible=read(out/'reproducibility.json');need(reproducible['first_sha256']==reproducible['second_sha256']==sha(out/'sdk-bundle.zip')==sha(Path(reproducible['first'])/'sdk-bundle.zip')==sha(Path(reproducible['second'])/'sdk-bundle.zip'),'Actual export reproducibility differs')
    lock=tomllib.loads((out/'consumer-Cargo.lock').read_text())['package'];seed_versions={(p['name'],p.get('source'),p['version']) for p in seed}
    need(all(p['name']=='seata-sdk-consumer' or (p['name'],p.get('source'),p['version']) in seed_versions for p in lock),'Consumer dependency versions drifted')
    lock_proof=read(out/'lock-initialization.json');need(lock_proof['application_sha256']==sha(out/'consumer-Cargo.lock') and lock_proof['existing_dependency_versions_unchanged'],'Application lock proof differs')
    unpatched=read(out/'unpatched-metadata.stdout')['packages'];need(any(p['name']=='rsa' and p['version']=='0.9.10' for p in unpatched) and next(p for p in unpatched if p['name']=='sqlx-mysql')['source'].startswith('registry+'),'Actual missing-root-patch counterexample absent')
    observations=read(out/'observations.json');need({(r['version'],r['profile']) for r in observations}=={(v,p) for v in ['1.99','1.85'] for p in ['default','expanded']} and len(observations)==4,'SDK consumer profile matrix differs')
    for case in observations:
        version,profile=case['version'],case['profile'];label=version+'-'+profile;app=Path(case['application']);sdk=app.parent/'sdk'
        need(sha(Path(case['binary']))==case['sha256'] and case['cold_auth'] and case['wrong_password_denied'],'Actual consumer executable/probe missing')
        need((app/'Cargo.toml').read_bytes()==(out/'consumer-Cargo.toml').read_bytes() and (app/'src/main.rs').read_bytes()==(out/'consumer-main.rs').read_bytes() and (app/'Cargo.lock').read_bytes()==(out/'consumer-Cargo.lock').read_bytes(),'Executed application inputs changed')
        build=by_label[label+'-build'];need(Path(build['cwd'])==app and ('--all-features' in build['argv'])==(profile=='expanded'),'Actual consumer build profile differs')
        artifacts=[json.loads(line) for line in (out/(label+'-build.stdout')).read_bytes().splitlines()]
        need(any(a.get('executable') and a.get('target',{}).get('name')=='seata-sdk-consumer' for a in artifacts),'Consumer executable artifact missing')
        need(by_label[label+'-run']['argv']==by_label[label+'-mysql']['argv']==[case['binary']],'Actual consumer executable was replaced')
        need(('host: '+TARGET).encode() in (out/(version+'-rustc.stdout')).read_bytes(),'Consumer toolchain host differs')
        metadata=read(out/(label+'-metadata.stdout'));need(Path(metadata['workspace_root'])==app and len(metadata['workspace_members'])==1,'Consumer was built inside SDK workspace')
        need('--filter-platform' in by_label[label+'-metadata']['argv'] and TARGET in by_label[label+'-metadata']['argv'],'Metadata did not inspect the actual build target')
        packages=metadata['packages'];need(not any(p['name']=='rsa' for p in packages),'Consumer graph still resolves rsa')
        for name,value in manifest['patch']['crates-io'].items():
            candidates=[p for p in packages if p['name']==name];need(len(candidates)==1 and candidates[0]['source'] is None and Path(candidates[0]['manifest_path'])==sdk/value['path']/'Cargo.toml','Consumer used an unexpected patch instance')
        for package in packages:
            if package['name'].startswith('seata-') and package['name']!='seata-sdk-consumer':need(Path(package['manifest_path']).is_relative_to(sdk),'Consumer used the original workspace SDK')
        db=next(p for p in packages if p['name']=='seata-db-mysql');node=next(n for n in metadata['resolve']['nodes'] if n['id']==db['id']);need(('experimental_changed_commit' in node['features'])==(profile=='expanded'),'Consumer COMMIT feature gate differs')
        need(b'no method named `commit_changed`' in (out/(version+'-commit-closed.stderr')).read_bytes() and b'E0599' in (out/(version+'-commit-closed.stderr')).read_bytes(),'Actual default COMMIT rejection absent')
        for suffix in ['run','mysql']:need(b'SDK_CONSUMER_CONTEXT_AND_ORM_OK' in (out/(label+'-'+suffix+'.stdout')).read_bytes(),'Consumer did not execute public context/ORM checks')
        need(b'SDK_CONSUMER_MYSQL_CONNECTED 8.4.13' in (out/(label+'-mysql.stdout')).read_bytes() and b'1045' in (out/(label+'-wrong-password.stderr')).read_bytes(),'Actual MySQL success/denial absent')
        folder=out/label;proxy=read(folder/'mysql-proxy-result.json');need(proxy['connections']>=1 and not proxy['tls_translation'] and not proxy['public_key_injection'],'MySQL authentication was replaced')
        events=read(folder/'mysql-auth-frames.json');bodies=[]
        for event in events:
            if event['event']=='channel':need(event['tls'] is False,'Loopback RSA probe unexpectedly used TLS')
            if event['event']!='packet':continue
            raw=bytes.fromhex(event['frame_hex']);need(int.from_bytes(raw[:3],'little')==len(raw)-4 and hashlib.sha256(raw).hexdigest()==event['sha256'],'Original authentication packet differs');bodies.append((event['direction'],raw[4:]))
        need(('server-to-client',b'\x01\x04') in bodies and ('client-to-server',b'\x02') in bodies and any(d=='server-to-client' and b.startswith(b'\x01-----BEGIN PUBLIC KEY-----') for d,b in bodies) and any(d=='client-to-server' and len(b) in [256,512] for d,b in bodies),'Cold-cache RSA key exchange did not execute')
    print('SDK_CONSUMER_VERIFIED profiles=4 cold_auth=4 commit_denials=2 '+sha(out/'catalog.json'))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);verify(parser.parse_args().packet.resolve())
