"""Export an explicit Seata SDK/application-root bundle; never fetch, build or publish."""
import argparse,hashlib,json,subprocess,tomllib,zipfile
from pathlib import Path,PurePosixPath

ROOT=Path(__file__).resolve().parents[1]
REQUIRED=['seata_client','seata_tm','seata_db_mysql','seata_orm_rbatis','seata_orm_seaorm']
PATCHES={'sqlx-mysql','time','rbatis','rbdc','scraper','rbatis-macro-driver'}
HOST_FILES=['deploy/mysql/README.md','deploy/mysql/at_metadata_grants.sql.in',
    'deploy/mysql/at_writer_grants.sql.in','deploy/mysql/at_rm_grants.sql.in']
HOST_CONFIGS=['examples/mysql_rm_host/host_config.example.json','crates/seata_client/examples/client_config.json']


def host_guide(commit):
    return f'''# 显式 MySQL RM 宿主部署材料

来源提交：{commit}。这是正常功能宿主的源码和部署材料，不包含已认证的生产部署、
数据库、Java TC、系统服务安装器、部署证书/私钥或环境文件。随源码保留的公开测试材料只供测试。
导出器不会执行 SQL 或启动服务。

## 构建

先独立核验原包：`python -B verify_bundle.py --verify .`。保留原包，搬迁并在另一份副本构建。
从 `sdk` 运行 `cargo +1.85.0 build --offline --locked -p seata-mysql-rm-host`。
本机必须已有相应 Rust 工具链、链接器及 registry 缓存；离线导出包不是完整 vendor。
需要 Linux 程序时在已有受支持的 GNU 工具链上构建；不要把 Windows exe 用作 Linux 运行证据。
正常宿主不启用 experimental_changed_commit，也没有业务 DML 入口。

## 准备

1. 管理员按批准的版本升级路径选择 `sdk/crates/seata_db_mysql/migrations` 中的迁移，
   预建 Java Undo、业务表及资源/JDBC 绑定。不要对已有库盲目执行全部 SQL 或自动改写绑定。
2. 用 `sdk/deploy/mysql/at_metadata_grants.sql.in`、`at_writer_grants.sql.in`、
   `at_rm_grants.sql.in` 配置既有分离账号。逐项审查模板变量，逐表授权，独立检查完整 SHOW GRANTS；
   模板不删除旧角色/全局权限，不自动创建账号或安装 DEFINER 过程。不要由业务请求替换模板。
3. 复制 `sdk/examples/mysql_rm_host/host_config.example.json` 与
   `sdk/crates/seata_client/examples/client_config.json` 到私有配置目录，替换真实端点、账户、
   SAN、路径、JDBC 配置及全部业务表清单。客户端角色为 rm 或 tm_and_rm。
4. MySQL REQUIRE X509 需要 CA 和成对的 client_certificate_pem/client_private_key_pem；
   它们是数据库 PEM 身份，与 tc_tls 的 DER 身份独立。验证服务端 SAN，不回退明文。
   凭据渠道提供配置指定的密码/探针令牌环境变量与只读私钥文件，不在命令参数、源码包或日志中填秘密。
5. 由部署者准备专有分支日志父目录及权限，例如 Linux 的 /var/lib/seata-rust；
   同一 journal 不能被两个正常宿主同时拥有。启用日志轮转时使用独立的新目录。

## 运行与恢复

把正常构建的可执行文件与两份配置的绝对路径交给宿主：
`seata-mysql-rm-host --client-config <绝对客户端配置路径> --host-config <绝对宿主配置路径>`。
保留正常功能构建及原迁移状态；仅有构建或 started 输出不等于事务已经完成。

同一 Bearer 令牌访问显式回环探针 /livez、/readyz 和 /metrics。readyz 还要求原登记及
数据库绑定采样有效；示例的 at_permissions 启用业务表权限准备采样，但不执行该 DML。
配置缺表、撤权、失去绑定或采样过期均须保留不就绪，不用反复启动掩盖故障。

Windows Ctrl-C/Ctrl-Break、Unix SIGINT/SIGTERM 进入原清理路径。受控父进程可显式启用
--stdin-shutdown；停止请求不等于资源已关闭，保留原 Pending、XID/BranchId、Undo 和摘要。
恢复权限或正确材料后交由原 TC 重试同一分支，不删除历史、重放业务或自行驱动全局结束。

## 原提交参考

原字节 README 的仓库 docs 链接不代表完整历史证据也随包导出；完整契约使用以下固定来源：

- [宿主说明](https://github.com/easy-4-rust/seata-rust/blob/{commit}/examples/mysql_rm_host/README.md)
- [分离授权](https://github.com/easy-4-rust/seata-rust/blob/{commit}/deploy/mysql/README.md)
- [权限健康](https://github.com/easy-4-rust/seata-rust/blob/{commit}/docs/phase-2/mysql-rm-host-access-health-guide.md)
- [恢复与功能矩阵](https://github.com/easy-4-rust/seata-rust/blob/{commit}/docs/phase-2/v1-feature-matrix-and-recovery-guide.md)

全部写入器控制、长期负载、生产证书/凭据运维、完整 WP05–07 与后续阶段仍按原门禁验收。
'''.encode('utf-8')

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

def export(root,output,with_host_deployment=False):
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
    if with_host_deployment:
        need('examples/mysql_rm_host' in members,'Host workspace member required')
        selected+=HOST_FILES
    need(not git(root,'status','--porcelain','--untracked-files=all','--',*selected),'SDK sources are dirty or untracked; commit source changes before export')
    rows=git(root,'ls-files','--stage','-z','--',*selected).split(b'\0');plan={}
    for row in rows:
        if not row:continue
        meta,name=row.split(b'\t',1);mode,blob,stage=meta.decode().split();name=name.decode('utf-8');relative(name)
        need(stage=='0' and mode in ['100644','100755'],'Unmerged or linked source inventory')
        need(name in selected or any(name.startswith(p+'/') for p in roots),'Unexpected source inventory member')
        path=root/name;plain(root,path);plan['sdk/'+name]=(path.read_bytes(),int(mode,8))
    required=['Cargo.toml','Cargo.lock','LICENSE',*[p+'/Cargo.toml' for p in roots]]
    if with_host_deployment:required+=HOST_FILES+HOST_CONFIGS
    for name in required:need('sdk/'+name in plan,'Required tracked source is missing: '+name)
    if with_host_deployment:plan['DEPLOYMENT.md']=(host_guide(head),0o100644)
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
    if with_host_deployment:guide+='\nThis explicit host profile also includes DEPLOYMENT.md and the fixed MySQL grant templates.\n'
    plan['README.md']=(guide.encode(),0o100644)
    entries=[dict(path=name,sha256=sha(raw),mode=mode) for name,(raw,mode) in sorted(plan.items())]
    source_tree=sha(b''.join((r['path']+'\0'+r['sha256']+'\n').encode() for r in entries if r['path'].startswith('sdk/')))
    descriptor=dict(format=1,source_commit=head,source_tree_sha256=source_tree,exporter_sha256=sha(Path(__file__).read_bytes()),template_sha256=sha(template.read_bytes()),workspace_members=members,patches=patches,lock_seed_requires_application_initialization=True,members=entries)
    if with_host_deployment:descriptor['host_deployment']=True
    need(git(root,'rev-parse','HEAD').decode().strip()==head
        and not git(root,'status','--porcelain','--untracked-files=all','--',*selected),
        'SDK source changed during export')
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
    has_deployment='DEPLOYMENT.md' in expected or any(name.startswith('sdk/deploy/') for name in expected)
    need(document.get('host_deployment',False) is has_deployment,'Deployment profile declaration differs')
    if has_deployment:
        need(all('sdk/'+name in expected for name in HOST_FILES+HOST_CONFIGS+['examples/mysql_rm_host/Cargo.toml'])
            and 'DEPLOYMENT.md' in expected and 'examples/mysql_rm_host' in document['workspace_members'],
            'Deployment profile material missing')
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
    parser=argparse.ArgumentParser(description=__doc__);group=parser.add_mutually_exclusive_group(required=True);group.add_argument('--output',type=Path);group.add_argument('--verify',type=Path);parser.add_argument('--source',type=Path,default=ROOT);parser.add_argument('--with-host-deployment',action='store_true');args=parser.parse_args()
    if args.verify and args.with_host_deployment:parser.error('--with-host-deployment applies only to --output')
    if args.verify:result=verify(args.verify);print('SDK_BUNDLE_VERIFIED '+result['source_tree_sha256'])
    else:print('SDK_BUNDLE_EXPORTED '+str(export(args.source,args.output,args.with_host_deployment)))
