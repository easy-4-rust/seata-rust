"""Check deployment closure against Git objects and relocated runtime evidence."""
import argparse,hashlib,io,json,re,subprocess,tarfile,tomllib,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
FILES=['deploy/mysql/README.md','deploy/mysql/at_metadata_grants.sql.in','deploy/mysql/at_writer_grants.sql.in','deploy/mysql/at_rm_grants.sql.in']
CONFIGS=['examples/mysql_rm_host/host_config.example.json','crates/seata_client/examples/client_config.json']
IMAGE='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


def need(value,reason):
    if not value:raise ValueError(reason)


def sha(raw):return hashlib.sha256(raw).hexdigest()


def load(path):return json.loads(path.read_bytes())


def git(*args):return subprocess.check_output(['git','-C',str(ROOT),*args])


def verify(packet):
    need(load(packet/'catalog.json')=={p.relative_to(packet).as_posix():sha(p.read_bytes()) for p in packet.rglob('*') if p.is_file() and p.name!='catalog.json'},'Catalog differs')
    result=load(packet/'result.json');descriptor=load(packet/'bundle.json');commit=result['source_commit']
    need(result['status']=='passed' and result['database_transactions']==result['services_deployed']==0 and result['whole_plan_complete'] is False,'Deployment scope differs')
    need(descriptor.get('host_deployment') is True and descriptor['source_commit']==commit,'Explicit source profile differs')
    manifest=tomllib.loads(git('show',commit+':Cargo.toml').decode())
    need(descriptor['workspace_members']==manifest['workspace']['members']
        and descriptor['patches']=={name:p['path'] for name,p in manifest['patch']['crates-io'].items()},'Source workspace metadata differs')
    roots=manifest['workspace']['members']+[p['path'] for p in manifest['patch']['crates-io'].values()]
    selected=['Cargo.toml','Cargo.lock','LICENSE',*roots,*FILES]
    modes={}
    for record in git('ls-tree','-r','-z',commit,'--',*selected).split(b'\0'):
        if record:
            metadata,name=record.split(b'\t',1);mode,kind,blob=metadata.split()
            need(kind==b'blob' and mode in [b'100644',b'100755'],'Unsupported source object')
            modes[name.decode()]=int(mode,8)
    data=git('archive','--format=tar',commit,'--',*selected)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        # Git archive applies tar.umask to its headers; Git tree modes are authoritative.
        original={row.name:(archive.extractfile(row).read(),modes[row.name]) for row in archive if row.isfile()}
    need(set(original)==set(modes),'Git archive omitted source objects')
    entries={row['path']:row for row in descriptor['members']}
    need(len(entries)==len(descriptor['members']) and {name for name in entries if not name.startswith('sdk/')}==
        {'DEPLOYMENT.md','README.md','verify_bundle.py','app/Cargo.toml','app/Cargo.lock','app/src/main.rs'},'Generated member closure differs')
    ordered=sorted((row for name,row in entries.items() if name.startswith('sdk/')),key=lambda row:row['path'])
    need(sha(b''.join((r['path']+'\0'+r['sha256']+'\n').encode() for r in ordered))==descriptor['source_tree_sha256'],'Source tree digest differs')
    need({name[4:] for name in entries if name.startswith('sdk/')}==set(original),'Source closure differs')
    need('DEPLOYMENT.md' in entries and all('sdk/'+name in entries for name in FILES+CONFIGS+['examples/mysql_rm_host/Cargo.toml']),'Host deployment material missing')
    with zipfile.ZipFile(packet/'sdk-bundle.zip') as archive:
        need(len(archive.infolist())==len(entries)+1 and set(archive.namelist())==set(entries)|{'bundle.json'},'Archive member set differs')
        for member in archive.infolist():
            payload=archive.read(member)
            need(member.date_time==(2000,1,1,0,0,0),'Nonreproducible archive metadata')
            if member.filename=='bundle.json':need(payload==(packet/'bundle.json').read_bytes(),'Archive descriptor differs');continue
            row=entries[member.filename]
            need(sha(payload)==row['sha256'] and member.external_attr>>16==row['mode'],'Archive bytes or mode differ')
            if member.filename.startswith('sdk/'):
                raw,mode=original[member.filename[4:]]
                need(payload==raw and row['mode']==mode,'Git source bytes differ')
        need(archive.read('verify_bundle.py')==git('show',commit+':tools/export_sdk.py')==(packet/'exporter.py').read_bytes(),'Committed standalone verifier differs')
        need(sha(archive.read('verify_bundle.py'))==descriptor['exporter_sha256'] and sha(archive.read('app/src/main.rs'))==descriptor['template_sha256'],'Exporter or template digest differs')
        need(archive.read('app/src/main.rs')==git('show',commit+':tools/sdk_consumer/main.rs'),'Consumer source differs')
        guide=archive.read('DEPLOYMENT.md');need(guide==(packet/'DEPLOYMENT.md').read_bytes() and commit.encode() in guide,'Pinned deployment guide differs')
    default=load(packet/'default-bundle.json')
    need(not default.get('host_deployment',False) and all(not r['path'].startswith('sdk/deploy/') and r['path']!='DEPLOYMENT.md' for r in default['members']),'Default profile changed')
    first=Path(result['first']);duplicate=Path(result['duplicate']);moved=Path(result['relocated'])
    need(sha((first/'sdk-bundle.zip').read_bytes())==sha((duplicate/'sdk-bundle.zip').read_bytes())==sha((packet/'sdk-bundle.zip').read_bytes())==result['zip_sha256'],'Archive reproducibility differs')
    for name,row in entries.items():need(sha((moved/name).read_bytes())==row['sha256'],'Relocated member differs')
    observations=result['observations'];need(len(observations)==4 and {(r['platform'],r['version']) for r in observations}=={(p,v) for p in ['windows','gnu'] for v in ['1.99','1.85']},'Runtime coverage differs')
    commands=load(packet/'commands.json');need(all(c['exit_code']==0 and Path(c['cwd'])==moved/'sdk' for c in commands),'Runtime command failed or escaped relocated SDK')
    for row in observations:
        label=row['platform']+'-'+row['version'];binary=Path(row['binary']);raw=binary.read_bytes()
        need(sha(raw)==row['sha256'] and row['normal_host'] is True and row['help_executed'] is True,'Retained normal host differs')
        need(raw[:2]==b'MZ' if row['platform']=='windows' else raw[:6]==b'\x7fELF\x02\x01','Runtime binary format differs')
        need(('rustc '+row['version']+'.0 ').encode() in (packet/(label+'-rustc.stdout')).read_bytes(),'Compiler identity differs')
        output=(packet/(label+'-help.stdout')).read_bytes();need(b'--client-config' in output and b'--host-config' in output,'Host CLI did not execute')
        need(b'experimental_changed_commit' not in (packet/(label+'-features.stdout')).read_bytes(),'Experimental host graph enabled')
        build=next(c for c in commands if c['label']==label+'-build')
        need('--locked' in build['argv'] and '--offline' in build['argv'] and 'seata-mysql-rm-host' in build['argv'],'Normal host build arguments differ')
        records=[json.loads(line) for line in (packet/(label+'-build.stdout')).read_bytes().splitlines() if line.startswith(b'{')]
        own=[r for r in records if r.get('executable') and r['target']['name']=='seata-mysql-rm-host']
        need(len(own)==1 and Path(own[0]['manifest_path'])==moved/'sdk/examples/mysql_rm_host/Cargo.toml','Host was not built from relocated source')
        invoked=next(c['argv'] for c in commands if c['label']==label+'-help')
        if row['platform']=='windows':need(invoked==[str(binary),'--help'],'Native host entry differs')
        else:
            need(invoked[:4]==['docker','run','--rm','--pull=never'] and IMAGE in invoked and 'none' in invoked and '--read-only' in invoked and invoked[-1]=='--help','GNU isolated CLI entry differs')
            need('type=bind,source='+binary.as_posix()+',target=/host,readonly' in invoked,'GNU CLI mounted a different binary')
    return dict(status='passed',source_commit=commit,runtime_profiles=4,database_transactions=0,services_deployed=0,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(verify(args.packet),indent=2))
