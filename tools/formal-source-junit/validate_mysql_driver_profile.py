"""Audit actual compiler rejections, real driver source selection and unchanged auth bytes."""
import argparse,json,re,subprocess
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,need,sha

MARKER='SEATA_AUTH_PROFILE_VERSION'
BASELINE='eeaf680b1d1990281768d6bae7bb2128d35872d4'

def read(path):return json.loads(path.read_bytes())
def verify(out,regression=True):
    rows=read(out/'catalog.json')['members'];need(len(rows)==len({r['path'] for r in rows}) and {r['path'] for r in rows}=={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'},'Driver guard catalog scope differs')
    for row in rows:need(sha(out/row['path'])==row['sha256'],'Driver guard catalog SHA differs')
    audit=read(out/'audit/inputs.json');need(sha(Path(__file__))==sha(out/'audit/validate_mysql_driver_profile.py')==audit['verifier_sha256'],'Driver audit source differs')
    red=read(out/'audit/red-commands.json');need(any(c['label']=='1.99-missing-default' and c['exit_code']==0 for c in red) and b'Finished' in (out/'audit/red-compiler.stderr').read_bytes(),'Old unsafe configuration did not actually compile')
    for name,digest in read(out/'source-inputs.json').items():need(sha(ROOT/name)==sha(out/'source'/name)==digest,'Driver guard source differs')
    need(read(out/'result.json')==dict(status='passed',target='x86_64-pc-windows-msvc',cases=12,accepted=4,rejected=8,authentication_bytes_changed=False),'Driver guard runtime scope differs')
    for relative in ['third_party/sqlx_mysql/src/connection/auth.rs','third_party/sqlx_mysql/Cargo.toml']:
        need(subprocess.check_output(['git','show',BASELINE+':'+relative],cwd=ROOT)==(ROOT/relative).read_bytes(),'Authentication implementation/dependencies changed')
    upstream=read(ROOT/'third_party/sqlx_mysql/upstream-manifest.json');changed={r['path']:r['sha256'] for r in upstream['modified']}
    need(set(changed)=={'Cargo.toml','src/connection/auth.rs','src/lib.rs','src/connection/mod.rs','src/connection/establish.rs'} and upstream['crate_sha256']=='aa003f0038df784eb8fecbbac13affe3da23b45194bd57dba231c8f48199c526','Maintained driver provenance differs')
    for row in upstream['members']:need(sha(ROOT/'third_party/sqlx_mysql'/row['path'])==changed.get(row['path'],row['sha256']),'Unexpected maintained driver source edit')
    before=subprocess.check_output(['git','show',BASELINE+':third_party/sqlx_mysql/src/lib.rs'],cwd=ROOT).decode().replace('\r\n','\n')
    current=(ROOT/'third_party/sqlx_mysql/src/lib.rs').read_text(encoding='utf-8');insert='/// Seata 维护认证配置的兼容性版本；供 SDK 构建门禁使用，不是来源签名。\n/// 对应 Java: 无直接对象；Rust SQLx 维护副本的显式集成标识。\npub const '+MARKER+': u32 = 1;\n\n'
    need(current.count(insert)==1 and current.replace(insert,'')==before,'Driver changes exceeded the declared compatibility marker')
    options=(ROOT/'crates/seata_db_mysql/src/mysql_options.rs').read_text(encoding='utf-8');guard='// 构建时固定已审阅的维护认证配置，避免外部应用漏配根 patch 后静默换回 registry 驱动。\n// 此检查不受事务模式或实验 feature 控制，也不替代维护源码及依赖来源核验。\nconst _: () = assert!(\n    sqlx::mysql::SEATA_AUTH_PROFILE_VERSION == 1,\n    "Seata MySQL requires maintained auth profile 1; keep the consumer root SQLx patch"\n);\n\n'
    original_options=subprocess.check_output(['git','show',BASELINE+':crates/seata_db_mysql/src/mysql_options.rs'],cwd=ROOT).decode().replace('\r\n','\n')
    need(options.count(guard)==1 and options.replace(guard,'')==original_options,'SDK option runtime logic changed')
    observations=read(out/'observations.json');need(len(observations)==12 and {(r['version'],r['mode'],r['profile']) for r in observations}=={(v,m,p) for v in ['1.99','1.85'] for m in ['missing','incompatible','valid'] for p in ['default','expanded']},'Driver guard matrix incomplete')
    commands=read(out/'commands.json');by_label={c['label']:c for c in commands};need(len(commands)==18 and len(commands)==len(by_label),'Compiler command scope differs')
    for row in observations:
        version,mode,profile=(row[k] for k in ['version','mode','profile']);label='-'.join([version,mode,profile]);command=by_label[label]
        expected=0 if mode=='valid' else 101;need(row['exit_code']==command['exit_code']==expected and '--locked' in command['argv'] and ('expanded' in command['argv'])==(profile=='expanded'),'Actual compiler result/profile differs')
        error=(out/(label+'.stderr')).read_bytes()
        if mode=='missing':need(b'E0425' in error and MARKER.encode() in error and b'seata-db-mysql' in error,'Missing profile failed for unrelated reason')
        if mode=='incompatible':need(b'E0080' in error and b'Seata MySQL requires maintained auth profile 1' in error,'Incompatible profile failed for unrelated reason')
        metadata=read(out/(version+'-'+mode+'-resolve.stdout'));need(Path(metadata['workspace_root'])==Path(command['cwd']) and len(metadata['workspace_members'])==1,'Consumer was not external')
        driver,=[p for p in metadata['packages'] if p['name']=='sqlx-mysql'];manifest=(out/(version+'-'+mode+'-Cargo.toml')).read_text()
        import tomllib
        parsed=tomllib.loads(manifest);need(set(parsed['patch']['crates-io'])==({'time','rbatis','rbdc','scraper','rbatis-macro-driver'} if mode=='missing' else {'time','rbatis','rbdc','scraper','rbatis-macro-driver','sqlx-mysql'}),'Other patches were not held constant')
        if mode=='missing':need(driver['source'].startswith('registry+') and driver['version']=='0.8.6','Missing-profile control did not choose stock driver')
        else:
            need(driver['source'] is None and Path(driver['manifest_path'])==Path(parsed['patch']['crates-io']['sqlx-mysql']['path'])/'Cargo.toml','Patched driver source differs')
            if mode=='incompatible':need((out/(version+'-incompatible-driver.rs')).read_text().replace('pub const '+MARKER+': u32 = 2;','pub const '+MARKER+': u32 = 1;')==current,'Wrong profile changed unrelated driver code')
    if regression:
        folder=out/'regression';value=read(folder/'result.json');need(value['status']=='passed' and value['compile_profile_guard_added'] and not value['production_runtime_algorithm_changed'],'Guard regression incomplete')
        for name,digest in read(folder/'source-inputs.json').items():need(sha(ROOT/name)==digest,'Guard regression source drift')
        need(all(c['exit_code']==0 for c in read(folder/'commands.json')),'Actual guard regression command failed')
        for version in ['1.99','1.85']:
            raw=(folder/(version+'-workspace.stdout')).read_bytes();counts=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',raw);total=[sum(int(r[i]) for r in counts) for i in range(3)]
            need(total==value['workspace'][version] and total[0]>=927 and total[1]==0 and b'test result: FAILED' not in raw,'Executed full workspace scope differs')
    print('MYSQL_DRIVER_PROFILE_VERIFIED accepted=4 rejected=8 '+sha(out/'catalog.json'))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('--without-regression',action='store_true');args=parser.parse_args();verify(args.packet.resolve(),not args.without_regression)
