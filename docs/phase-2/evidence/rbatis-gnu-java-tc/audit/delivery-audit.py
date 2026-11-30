import hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
ROOT=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
OUT=ROOT/'docs/phase-2/evidence/rbatis-gnu-java-tc/audit'
OUT.mkdir(parents=True,exist_ok=False)
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
gnu=ROOT/'docs/phase-2/evidence/rbatis-gnu-java-tc/20261130_124218_c6feb39b'
windows=ROOT/'docs/phase-2/evidence/rbatis-derived-pagination/20261130_124453_9f5bfd0c'
controls=Path('E:/codex-builds/rbatis-gnu-evidence-controls-20261130-1250')
sys.path.insert(0,str(ROOT/'tools/formal-source-junit'))
from validate_rbatis_mysql import verify
verify(gnu,True);verify(windows,True)
rows=[]
for platform,packet in [('gnu',gnu),('windows',windows)]:
    observations=json.loads((packet/'observations.json').read_bytes());assert len(observations)==12
    templates=pages=0
    for observation in observations:
        folder=packet/(observation['version']+'-'+observation['direction'])
        values=json.loads((folder/(observation['id']+'.html-pagination.json')).read_bytes())
        assert [v['mode'] for v in values]==['html_auto','html_manual','python_manual','html_derived']
        templates+=len(values);assert (folder/(observation['id']+'.pagination.json')).is_file();pages+=1
    rows.append(dict(platform=platform,packet=packet.relative_to(ROOT).as_posix(),globals=12,template_calls=templates,native_page_calls=pages,catalog_sha256=sha(packet/'catalog.json')))
control=json.loads((controls/'result.json').read_bytes());assert control['baseline_before_after'] and control['relocated_baseline'] and len(control['controls'])==9 and all(c['rejected'] for c in control['controls'])
shutil.copyfile(controls/'result.json',OUT/'evidence-controls.json')
for row in control['controls']:
    shutil.copyfile(controls/row['case']/'1.99-commit/gnu-live.json',OUT/(row['case']+'.gnu-live.json'))
for name in ['seata-rbatis-gnu-tc-validation.stdout','seata-rbatis-gnu-tc-validation.stderr','seata-rbatis-windows-regression-validation.stdout','seata-rbatis-windows-regression-validation.stderr','seata-rbatis-gnu-controls.stdout','seata-rbatis-gnu-controls.stderr','seata-rbatis-gnu-tc.stdout','seata-rbatis-gnu-tc.stderr','seata-rbatis-windows-regression.stdout','seata-rbatis-windows-regression.stderr']:
    shutil.copyfile(Path('D:/Temp')/name,OUT/name)
for name in ['rbatis_gnu_evidence_controls.py','rbatis_gnu_runner.py','validate_rbatis_gnu.py']:
    shutil.copyfile(ROOT/'tools/formal-source-junit'/name,OUT/name)
shutil.copyfile(Path(__file__),OUT/'delivery-audit.py')
env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config')
for label,stamp in [('gnu','20261130_124218_c6feb39b'),('windows','20261130_124453_9f5bfd0c')]:
    args=['docker','ps','-a','--filter','label=seata.fixture.owner='+stamp,'--format','{{.ID}}']
    run=subprocess.run(args,env=env,capture_output=True,check=True);assert not run.stdout.strip()
    save(OUT/(label+'-remaining-containers.json'),dict(argv=args,exit_code=run.returncode,stdout=run.stdout.decode()))
save(OUT/'validation.json',dict(status='passed',matrices=rows,evidence_controls=9,tool_tests=10,
    source_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip(),
    product_sources_changed=False,new_dependencies=False,full_workspace_rerun=False,
    java_tc_platform='windows',gnu_platform='x86_64-unknown-linux-gnu',
    default_changed_commit_enabled=False,whole_plan_complete=False))
save(OUT/'catalog.json',dict(members=[dict(path=p.relative_to(OUT).as_posix(),sha256=sha(p)) for p in sorted(OUT.rglob('*')) if p.is_file() and p.name!='catalog.json']))
print('GNU_DELIVERY_AUDIT_PASSED',rows)
