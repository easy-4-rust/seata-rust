"""Export an explicit Seata SDK/application-root bundle; never fetch, build or publish."""
import argparse,hashlib,json,subprocess,tomllib,zipfile
from pathlib import Path,PurePosixPath

ROOT=Path(__file__).resolve().parents[1]
REQUIRED=['seata_client','seata_tm','seata_db_mysql','seata_orm_rbatis','seata_orm_seaorm']
PATCHES={'sqlx-mysql','time','rbatis','rbdc','scraper','rbatis-macro-driver'}

def need(value,message):
    if not value:raise ValueError(message)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def git(root,*args):return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.PIPE)
def encoded(value):return (json.dumps(value,indent=2,sort_keys=True)+'\n').encode()
def relative(value):
    path=PurePosixPath(value)
    need(value and not path.is_absolute() and '\\' not in value and ':' not in value and '..' not in path.parts and path.as_posix()==value,'Invalid bundle path')
    return path
def plain(root,path):
    need(path.resolve().is_relative_to(root.resolve()),'Source/member escapes root')
    cursor=path
    while cursor!=root:
        need(not cursor.is_symlink() and not getattr(cursor,'is_junction',lambda:False)(),'Links are not exported or verified')
        cursor=cursor.parent
    need(path.is_file(),'Expected regular source/member')

def app_manifest(patches,axum=False):
    lines=['[package]','name = "seata-sdk-consumer"','version = "0.0.0"','edition = "2021"','rust-version = "1.85"','publish = false','','[workspace]','resolver = "2"','','[features]','default = []','borrowed_connection = ["seata-orm-seaorm/borrowed_connection"]','experimental_changed_commit = ["seata-db-mysql/experimental_changed_commit", "seata-orm-rbatis/experimental_changed_commit", "seata-orm-seaorm/experimental_changed_commit"]','','[dependencies]']
    for name in REQUIRED:lines.append(name.replace('_','-')+' = { path = "../sdk/crates/'+name+'" }')
    if axum:lines.append('seata-axum = { path = "../sdk/crates/seata_axum", optional = true }')
    feature_at=lines.index('[dependencies]')
    lines[feature_at:feature_at]=['config = ["seata-client/config"]','tls = ["seata-client/tls", "seata-db-mysql/transport_tls"]','xa = ["seata-db-mysql/xa"]','tcc = ["seata-db-mysql/tcc"]','application_signals = ["seata-tm/application_signals"]','']
    if axum:lines.insert(lines.index('[dependencies]'),'axum = ["dep:seata-axum"]')
    lines += ['rbatis = "=4.9.11"','rbs = "=4.8.4"','sea-orm = { version = "=1.1.19", default-features = false }','tokio = { version = "=1.54.1", features = ["rt-multi-thread", "macros"] }','','[patch.crates-io]']
    for name,path in sorted(patches.items()):lines.append(json.dumps(name)+' = { path = '+json.dumps('../sdk/'+path)+' }')
    return ('\n'.join(lines)+'\n').encode()

def export(root,output):
    root=Path(root).resolve();requested=Path(output).absolute()
    need(not requested.exists() and not requested.is_symlink(),'Output already exists; nothing overwritten')
    output=requested.resolve();need(not output.is_relative_to(root),'Output must be outside source repository')
    need(Path(git(root,'rev-parse','--show-toplevel').decode().strip()).resolve()==root,'Source must be repository root')
    head=git(root,'rev-parse','HEAD').decode().strip();need(len(head)==40 and all(c in '0123456789abcdef' for c in head),'Source commit missing')
    manifest=tomllib.loads((root/'Cargo.toml').read_text(encoding='utf-8'));members=manifest['workspace']['members']
    patches={name:value['path'] for name,value in manifest['patch']['crates-io'].items() if set(value)=={'path'}}
    need(len(patches)==len(manifest['patch']['crates-io']),'Only explicit local source patches can be exported')
    need(set(patches)==PATCHES,'Expected complete Seata dependency patch profile')
    roots=[relative(p).as_posix() for p in [*members,*patches.values()]]
    need(all('crates/'+name in members for name in REQUIRED),'Seata SDK member layout missing')
    selected=['Cargo.toml','Cargo.lock','LICENSE',*roots]
    need(not git(root,'status','--porcelain','--untracked-files=all','--',*selected),'SDK sources are dirty or untracked; commit source changes before export')
    rows=git(root,'ls-files','--stage','-z','--',*selected).split(b'\0');plan={}
    for row in rows:
        if not row:continue
        meta,name=row.split(b'\t',1);mode,blob,stage=meta.decode().split();name=name.decode('utf-8');relative(name)
        need(stage=='0' and mode in ['100644','100755'],'Unmerged or linked source inventory')
        need(name in selected or any(name.startswith(p+'/') for p in roots),'Unexpected source inventory member')
        path=root/name;plain(root,path);plan['sdk/'+name]=(path.read_bytes(),int(mode,8))
    for name in ['Cargo.toml','Cargo.lock','LICENSE',*[p+'/Cargo.toml' for p in roots]]:need('sdk/'+name in plan,'Required tracked source is missing: '+name)
    template=ROOT/'tools/sdk_consumer/main.rs';plain(ROOT,template)
    plan['app/Cargo.toml']=(app_manifest(patches,'crates/seata_axum' in members),0o100644);plan['app/Cargo.lock']=(plan['sdk/Cargo.lock'][0],0o100644);plan['app/src/main.rs']=(template.read_bytes(),0o100644)
    plan['verify_bundle.py']=(Path(__file__).read_bytes(),0o100644)
    guide='''# Explicit Seata SDK consumer bundle

The app is a separate Cargo workspace. Keep its six application-root patches;
sub-crate dependencies do not inherit the SDK root patches. No crates.io publish
or full vendor/offline registry is provided. Required toolchains, cached registry
dependencies and a native compiler must already exist; this exporter installs nothing.

From app, first run `cargo +1.85.0 check --offline` to derive the application lock
from the SDK version seed. Review and retain app/Cargo.lock, then use
`cargo +1.85.0 run --offline --locked`. Optional `borrowed_connection` enables the
original SeaORM connection trait. `experimental_changed_commit` stays off by default
and remains experimental. Do not infer production transaction admission from build success.
Optional `axum`, when present, uses the packaged HTTP propagation adapter; the default
graph does not enable it. Authentication, TLS and server budgets remain application policy.

The default executable checks scoped context and original ORM trait compatibility.
Only explicit SEATA_CONSUMER_MYSQL_PORT/USER/PASSWORD/DATABASE enable its loopback
test connection. It does not create a transaction or write business data.
Move sdk and app together. bundle.json records exact bytes and source provenance;
sdk-bundle.zip uses fixed metadata. Run the source exporter's --verify to audit it.
The bundle also carries verify_bundle.py: python -B verify_bundle.py --verify .
Verify the original bundle before use; build and edit a separate extracted copy.
Application lock initialization or local build output intentionally changes that copy.
'''
    plan['README.md']=(guide.encode(),0o100644)
    entries=[dict(path=name,sha256=sha(raw),mode=mode) for name,(raw,mode) in sorted(plan.items())]
    source_tree=sha(b''.join((r['path']+'\0'+r['sha256']+'\n').encode() for r in entries if r['path'].startswith('sdk/')))
    descriptor=dict(format=1,source_commit=head,source_tree_sha256=source_tree,exporter_sha256=sha(Path(__file__).read_bytes()),template_sha256=sha(template.read_bytes()),workspace_members=members,patches=patches,lock_seed_requires_application_initialization=True,members=entries)
    plan['bundle.json']=(encoded(descriptor),0o100644);output.mkdir(parents=True,exist_ok=False)
    for name,(raw,mode) in plan.items():
        path=output/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        if mode==0o100755:path.chmod(0o755)
    with zipfile.ZipFile(output/'sdk-bundle.zip','w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
        for name,(raw,mode) in sorted(plan.items()):
            info=zipfile.ZipInfo(name,(2000,1,1,0,0,0));info.create_system=3;info.external_attr=mode<<16;info.compress_type=zipfile.ZIP_DEFLATED;archive.writestr(info,raw,compresslevel=9)
    verify(output,require_archive=True);return output

def verify(output,require_archive=False):
    output=Path(output).resolve();plain(output,output/'bundle.json');document=json.loads((output/'bundle.json').read_bytes());need(document['format']==1,'Unsupported bundle format')
    expected={};modes={};source=[]
    for row in document['members']:
        name=relative(row['path']).as_posix();need(name not in expected and name not in ['bundle.json','sdk-bundle.zip'],'Duplicate/reserved bundle member');path=output/name;plain(output,path)
        need(sha(path.read_bytes())==row['sha256'],'Bundle member SHA differs: '+name);need(row['mode'] in [0o100644,0o100755],'Invalid member mode');expected[name]=row['sha256'];modes[name]=row['mode']
        if name.startswith('sdk/'):source.append(row)
    need(sha(b''.join((r['path']+'\0'+r['sha256']+'\n').encode() for r in sorted(source,key=lambda r:r['path'])))==document['source_tree_sha256'],'Source tree SHA differs')
    names=set()
    for path in output.rglob('*'):
        need(not path.is_symlink() and not getattr(path,'is_junction',lambda:False)() and path.resolve().is_relative_to(output),'Links are not exported or verified')
        if path.is_file():names.add(path.relative_to(output).as_posix())
    archive_exists=(output/'sdk-bundle.zip').exists()
    need(names==set(expected)|{'bundle.json'}|({'sdk-bundle.zip'} if archive_exists else set()),'Bundle file set differs')
    need(archive_exists or not require_archive,'Transport archive missing')
    if not archive_exists:return document
    plain(output,output/'sdk-bundle.zip');expected['bundle.json']=sha((output/'bundle.json').read_bytes());modes['bundle.json']=0o100644
    with zipfile.ZipFile(output/'sdk-bundle.zip') as archive:
        info=archive.infolist();need(len(info)==len(expected) and {i.filename for i in info}==set(expected),'ZIP member set differs')
        for member in info:
            relative(member.filename);need(member.date_time==(2000,1,1,0,0,0) and (member.external_attr>>16)==modes[member.filename] and member.compress_type==zipfile.ZIP_DEFLATED,'ZIP metadata differs')
            need(sha(archive.read(member))==expected[member.filename],'ZIP member SHA differs')
    return document

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);group=parser.add_mutually_exclusive_group(required=True);group.add_argument('--output',type=Path);group.add_argument('--verify',type=Path);parser.add_argument('--source',type=Path,default=ROOT);args=parser.parse_args()
    if args.verify:result=verify(args.verify);print('SDK_BUNDLE_VERIFIED '+result['source_tree_sha256'])
    else:print('SDK_BUNDLE_EXPORTED '+str(export(args.source,args.output)))
