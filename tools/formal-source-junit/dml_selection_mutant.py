"""Actual source mutation: wrong image ordering with unchanged original DML and row count."""
import argparse,datetime,json,os,re,shutil,subprocess,uuid
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,need,put,save,sha
import native_dml_selection_component as native


def run(kind='order',resume=None,resume_component=None,build_only=False):
    stamp=resume.name if resume else datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]
    out=resume or ROOT/('docs/phase-2/evidence/mysql-dml-selection-mutant' if kind=='order' else 'docs/phase-2/evidence/mysql-dml-selection-limit-mutant')/stamp
    work=Path('D:/codex-builds')/('dml-selection-mutant-'+stamp)
    if not resume:out.mkdir(parents=True);work.mkdir(parents=True)
    print('DML_SELECTION_MUTANT '+str(out),flush=True)
    clone=work/'source'
    manifest=(ROOT/'Cargo.toml').read_text(encoding='utf-8')
    manifest=re.sub(r'path = "(third_party/[^"]+)"',lambda m:'path = "'+(ROOT/m[1]).as_posix()+'"',manifest)
    if not resume:
        clone.mkdir();put(clone/'Cargo.toml',manifest);put(clone/'Cargo.lock',(ROOT/'Cargo.lock').read_bytes())
        shutil.copytree(ROOT/'crates',clone/'crates');shutil.copytree(ROOT/'examples/mysql_rm_host',clone/'examples/mysql_rm_host')
    source=clone/'crates/seata_at/src/mysql_dml_selection.rs'
    original=(ROOT/'crates/seata_at/src/mysql_dml_selection.rs').read_text(encoding='utf-8')
    old='order_sql: order.to_string(),' if kind=='order' else 'self.limit_sql.as_deref().unwrap_or("1025")'
    replacement_source='order_sql: "ORDER BY id".to_owned(),' if kind=='order' else '"1025"'
    need(original.count(old)==1,'Actual selection mutation location differs')
    if resume:
        need(source.read_text(encoding='utf-8')==original.replace(old,replacement_source) and sha(source)==sha(out/'mutated.rs') and sha(ROOT/'crates/seata_at/src/mysql_dml_selection.rs')==sha(out/'original.rs'),'Resume source differs')
    else:
        source.write_text(original.replace(old,replacement_source),encoding='utf-8')
        put(out/'original.rs',(ROOT/'crates/seata_at/src/mysql_dml_selection.rs').read_bytes());put(out/'mutated.rs',source.read_bytes())
    results=[]
    for version in ['1.99','1.85']:
        target=work/('target-'+version)
        env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_TARGET_DIR=str(target),CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
        argv=['cargo','+'+version+'.0','test','--offline','--locked','--manifest-path',str(clone/'Cargo.toml'),'-p','seata-db-mysql','--test','live_dml_selection','--no-run','--message-format=json']
        value=subprocess.run(argv,cwd=work,env=env,capture_output=True,timeout=1200,creationflags=subprocess.CREATE_NO_WINDOW)
        build_label=version+('-resume-build-'+uuid.uuid4().hex[:8] if resume else '-build')
        put(out/(build_label+'.stdout'),value.stdout);put(out/(build_label+'.stderr'),value.stderr);need(value.returncode==0,'Selection mutant failed compilation')
        artifacts=[json.loads(line) for line in value.stdout.splitlines() if line.startswith(b'{')]
        binary,=[Path(row['executable']) for row in artifacts if row.get('executable') and row['target']['name']=='live_dml_selection'];replacement=binary.read_bytes()
        if build_only:continue
        folder=ROOT/'docs/phase-2/evidence/mysql-dml-selection-component';before=set(folder.iterdir());forwarded=native.put;substitutions=[]
        def substitute(path,data):
            if Path(path).name=='dml-'+version+'.exe':substitutions.append(str(path));return forwarded(path,replacement)
            return forwarded(path,data)
        error=None
        if resume_component and version=='1.99':
            packet=resume_component;error=json.loads((packet/'result.json').read_bytes())['reason']
            need(json.loads((packet/'binaries.json').read_bytes())[version]['sha256']==sha(binary),'Resumed actual binary differs')
        else:
            native.put=substitute
            try:native.run([version])
            except ValueError as caught:error=str(caught)
            finally:native.put=forwarded
            packets=set(folder.iterdir())-before;need(len(packets)==1 and len(substitutions)==1,'Wrong-order fixture identity differs');packet=packets.pop()
        expected=('left: [[1], [2]]' in (error or '') and 'right: [[4], [3]]' in (error or '')) if kind=='order' else 'affected business rows require Undo image' in (error or '')
        need(error and expected,'Selection mutant accepted or failed for unrelated reason: '+str(error))
        facts=dict(version=version,rejected=True,reason=error,actual_wrong_keys=[[1],[2]] if kind=='order' else None,required_keys=[[4],[3]],same_affected_rows=2 if kind=='order' else None,packet=packet.relative_to(ROOT).as_posix(),binary=dict(path=str(binary),sha256=sha(binary)),mutation='replace image ORDER BY with id ascending; original DML unchanged' if kind=='order' else 'discard original image LIMIT; original DML unchanged')
        save(packet/'counterexample.json',facts)
        save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p)) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
        results.append(facts);save(out/'results.json',results)
    need(sha(ROOT/'crates/seata_at/src/mysql_dml_selection.rs')==sha(out/'original.rs'),'Production selection source drift')
    if build_only:
        save(out/'build-only.json',dict(versions=['1.99','1.85'],status='built_not_executed',kind=kind))
        save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))
        print('DML_SELECTION_MUTANT_BUILT '+str(out),flush=True);return
    save(out/'result.json',dict(status='passed',versions=['1.99','1.85'],real_source_mutants=2,wrong_identity_same_row_count=kind=='order'))
    save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('DML_SELECTION_MUTANT_REJECTED '+str(out),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--kind',choices=['order','limit'],default='order');parser.add_argument('--resume',type=Path);parser.add_argument('--resume-component',type=Path);parser.add_argument('--build-only',action='store_true');args=parser.parse_args();run(args.kind,args.resume.resolve() if args.resume else None,args.resume_component.resolve() if args.resume_component else None,args.build_only)
