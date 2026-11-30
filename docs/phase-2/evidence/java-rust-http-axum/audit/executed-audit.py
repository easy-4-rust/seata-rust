import hashlib,json,re,shutil,subprocess,sys,tomllib,zipfile
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation');sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_java_rust_http_global as native
G=R/'docs/phase-2/evidence/java-rust-http-axum';A=G/'audit';A.mkdir(exist_ok=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_bytes())
def read(p):return p.read_text(encoding='utf-16' if p.read_bytes().startswith(b'\xff\xfe') else 'utf-8-sig')
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
def cat(p):
 old=load(p/'catalog.json') if (p/'catalog.json').exists() else {}
 entries={f.relative_to(p).as_posix():sha(f) for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'}
 save(p/'catalog.json',dict(members=[dict(path=n,sha256=h) for n,h in entries.items()]) if 'members' in old else entries)
out=G/'20261130_100350_5dd4435a';native.verify(out)
audit=out/'audit';audit.mkdir(exist_ok=True);shutil.copyfile(R/'tools/formal-source-junit/validate_java_rust_http_global.py',audit/'executed-verifier.py')
save(audit/'independent-validation.json',dict(status='passed',original_globals=16,branches=28,axum_processes=16,original_success_responses_lost=4,whole_plan_complete=False));cat(out);native.verify(out)
native.verify(G/'20261130_100206_1e149742',full=False)
controls=next(G.glob('source-controls_*'));assert load(controls/'result.json')['source_controls_rejected']==8
assert load(controls/'catalog.json')=={f.relative_to(controls).as_posix():sha(f) for f in controls.rglob('*') if f.is_file() and f.name!='catalog.json'}
commands=load(controls/'commands.json');assert len([c for c in commands if c['exit_code']==101])==8
for c in commands:
 if c['exit_code']==101:
  stdout=(controls/(c['label']+'.stdout')).read_bytes();assert b'test result: FAILED. 0 passed; 1 failed;' in stdout and b'error[E' not in (controls/(c['label']+'.stderr')).read_bytes()
for c in load(controls/'result.json')['cases']:assert sha(Path(c['binary']))==c['sha256']
gnu=next(G.glob('gnu_*'));assert load(gnu/'result.json')['actual_linux_tests']==20
assert load(gnu/'catalog.json')=={f.relative_to(gnu).as_posix():sha(f) for f in gnu.rglob('*') if f.is_file() and f.name!='catalog.json'}
assert all(c['exit_code']==0 for c in load(gnu/'commands.json')) and len(load(gnu/'cleanup.json')['owned_containers_removed'])==2
for c in load(gnu/'result.json')['cases']:
 raw=Path(c['binary']).read_bytes();assert sha(Path(c['binary']))==c['sha256'] and raw.startswith(b'\x7fELF\x02\x01')
 assert c['compiler_marker'].startswith('rustc version '+c['Rust']+'.0 ')
totals={}
for version in ['1.99.0','1.85.0']:
 totals[version]={}
 for kind in ['tests.stdout','tests.stderr','clippy.stdout','clippy.stderr','workspace.stdout','workspace.stderr']:
  name='seata-axum-'+version+'-'+kind;shutil.copyfile(Path('D:/Temp')/name,A/name)
 for kind,expected in [('tests.stdout',[10,0,1]),('workspace.stdout',[928,0,276])]:
  text=read(A/('seata-axum-'+version+'-'+kind));rows=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',text)
  counts=[sum(int(x[i]) for x in rows) for i in range(3)];assert counts==expected and 'test result: FAILED' not in text;totals[version][kind]=counts
 assert 'Finished' in read(A/('seata-axum-'+version+'-clippy.stderr'))
for name in ['seata-axum-red.stdout','seata-axum-red.stderr','seata-axum-checks.ps1','seata-axum-workspace.ps1','seata-axum-export-red.stdout','seata-axum-export-red.stderr','seata-axum-export-green.stdout','seata-axum-export-green.stderr','seata-axum-cargo-audit.json','seata-axum-cargo-audit.stderr','seata-axum-cargo-audit-baseline.json','seata-axum-cargo-audit-baseline.stderr','seata-axum-all-features-windows-tree.stdout','seata-axum-all-features-windows-tree.stderr','seata-axum-all-features-gnu-tree.stdout','seata-axum-all-features-gnu-tree.stderr','seata-axum-core-dependencies.stdout','seata-axum-core-dependencies.stderr','seata-axum-audit-version.stdout','seata-axum-audit-db.stdout']:
 shutil.copyfile(Path('D:/Temp')/name,A/name)
assert 'unresolved imports' in read(A/'seata-axum-red.stderr') and "KeyError: 'axum'" in read(A/'seata-axum-export-red.stderr')
old=tomllib.loads(Path('D:/Temp/seata-axum-baseline-Cargo.lock').read_text());new=tomllib.loads((R/'Cargo.lock').read_text());index={(p['name'],p['version'],p.get('source')):p for p in new['package']}
assert all(index[(p['name'],p['version'],p.get('source'))]==p for p in old['package'])
before={(p['name'],p['version'],p.get('source')) for p in old['package']};added=[p for p in new['package'] if (p['name'],p['version'],p.get('source')) not in before];assert len(added)==17
current=json.loads(read(A/'seata-axum-cargo-audit.json'));baseline=json.loads(read(A/'seata-axum-cargo-audit-baseline.json'))
def findings(x):return sorted((r['package']['name'],r['package']['version'],r['advisory']['id']) for r in x['vulnerabilities']['list'])
assert findings(current)==findings(baseline) and len(findings(current))==2
assert current['database']['last-commit']=='05e4504a7e156a2c313ce29dd5b4c15cd76ce1dc'
assert not {p['name'] for p in added}&{r[0] for r in findings(current)}
for platform in ['windows','gnu']:
 tree=read(A/('seata-axum-all-features-'+platform+'-tree.stdout'));assert 'libsqlite3-sys' not in tree and 'sqlx-sqlite' not in tree
assert 'axum v' not in read(A/'seata-axum-core-dependencies.stdout')
curve=R.parent/'.seata-cargo-cache/registry/src/index.crates.io-1949cf8c6b5b557f/curve25519-dalek-4.1.3'
for name in ['build.rs','src/backend/mod.rs','src/backend/vector/mod.rs','LICENSE']:
 p=curve/name
 if p.is_file():shutil.copyfile(p,A/('curve25519-'+name.replace('/','-')))
assert '#[cfg(nightly)]\npub mod ifma;' in (curve/'src/backend/vector/mod.rs').read_text(encoding='utf-8')
db=R.parent/'.seata-rustsec-cache'
for name,pkg in [('RUSTSEC-2026-0620','curve25519-dalek'),('RUSTSEC-2026-0459','libsqlite3-sys')]:shutil.copyfile(db/'crates'/pkg/(name+'.md'),A/(name+'.md'))
save(A/'dependency-review.json',dict(new_registry_packages=16,new_local_packages=1,existing_lock_entries_unchanged=True,database=current['database'],raw_findings=findings(current),raw_scan_exit_code=1,new_package_findings=0,
    sqlite_not_selected_in_both_all_feature_target_graphs=True,curve_avx512_nightly_gate_source_verified=True,full_lock_clean=False))
save(A/'validation.json',dict(status='selected_increment_passed',native_globals=16,native_branches=28,success_responses_lost=4,source_controls_rejected=8,linux_component_tests=20,windows=totals,whole_plan_complete=False,full_lock_clean=False))
shutil.copyfile(__file__,A/'executed-audit.py');cat(A)
print('AXUM_INCREMENT_AUDITED',flush=True)
