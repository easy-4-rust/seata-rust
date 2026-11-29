"""Seal dual regressions, original TC/Druid selection and actual order/limit mutants."""
import argparse,json,os,re,subprocess
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,need,put,save,sha
from validate_native_sql_matrix import verify
from validate_dml_selection_component import verify as component_verify,catalog


def mutation(packet,limited):
    catalog(packet)
    need(json.loads((packet/'result.json').read_bytes())==dict(status='passed',versions=['1.99','1.85'],real_source_mutants=2,wrong_identity_same_row_count=not limited),'Actual mutation matrix differs')
    source=ROOT/'crates/seata_at/src/mysql_dml_selection.rs'
    need(sha(source)==sha(packet/'original.rs'),'Mutation original differs')
    original=source.read_text(encoding='utf-8')
    old='self.limit_sql.as_deref().unwrap_or("1025")' if limited else 'order_sql: order.to_string(),'
    changed='"1025"' if limited else 'order_sql: "ORDER BY id".to_owned(),'
    need(original.count(old)==1 and (packet/'mutated.rs').read_text(encoding='utf-8')==original.replace(old,changed),'Real mutation changed unrelated production logic')
    results=json.loads((packet/'results.json').read_bytes());need([r['version'] for r in results]==['1.99','1.85'],'Mutant versions incomplete')
    wrong=None if limited else [[1],[2]]
    for row in results:
        version=row['version'];binary=Path(row['binary']['path']);need(sha(binary)==row['binary']['sha256'],'Actual mutant binary changed')
        candidate=ROOT/row['packet'];catalog(candidate)
        need(json.loads((candidate/'counterexample.json').read_bytes())==row and row['rejected'] and row['actual_wrong_keys']==wrong and row['required_keys']==[[4],[3]] and row['same_affected_rows']==(None if limited else 2),'Actual wrong-row proof differs')
        need(json.loads((candidate/'result.json').read_bytes())['status']=='incomplete_evidence','Mutant component was counted as a passing profile')
        native=json.loads((candidate/'binaries.json').read_bytes())[version];need(native['sha256']==row['binary']['sha256'] and sha(Path(native['path']))==native['sha256'],'Component did not execute actual mutant')
        transcript=(candidate/('native-'+version+'.stderr')).read_text(encoding='utf-8')
        need(('affected business rows require Undo image' in transcript) if limited else (('left: '+str(wrong)) in transcript and 'right: [[4], [3]]' in transcript),'Original selection rejection absent')
        commands=json.loads((candidate/'commands.json').read_bytes());need([r['exit_code'] for r in commands if r['label']=='native-'+version]==[101],'Expected mutation test did not fail')
        clone=binary.parents[3]/'source'
        need((clone/'Cargo.lock').read_bytes()==(ROOT/'Cargo.lock').read_bytes(),'Mutant changed lockfile')
        for path in (clone/'crates').rglob('*'):
            if not path.is_file():continue
            name=path.relative_to(clone)
            expected=packet/'mutated.rs' if name.as_posix()=='crates/seata_at/src/mysql_dml_selection.rs' else ROOT/name
            need(sha(path)==sha(expected),'Unrelated cloned source changed: '+str(name))
    return results


def run(packet,component,order,limit):
    verify(packet,True);component_verify(component)
    out=packet/'regression';out.mkdir(exist_ok=False)
    frozen={r['path']:r['sha256'] for r in json.loads((packet/'source-inputs.json').read_bytes())}
    for path in [Path(__file__),ROOT/'tools/formal-source-junit/validate_dml_selection_component.py',ROOT/'tools/formal-source-junit/dml_selection_mutant.py']:
        frozen[path.relative_to(ROOT).as_posix()]=sha(path)
    save(out/'source-inputs.json',frozen)
    controls=mutation(order,False)+mutation(limit,True);save(out/'real-source-controls.json',controls)
    for name in ['seata-dml-selection-red.log','seata-dml-selection-builtin-red.log','seata-dml-selection-qualified-red.log','seata-dml-selection-qualified-red.rs','seata-dml-selection-qualified-before.rs']:
        put(out/name,(Path('D:/Temp')/name).read_bytes())
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[];totals={}
    for version in ['1.99','1.85']:
        raw=(Path('D:/Temp')/('seata-dml-selection-workspace-'+version+'.log')).read_bytes()
        rows=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored',raw);total=[sum(int(row[i]) for row in rows) for i in range(3)]
        need(total==[921,0,430] and b'test result: FAILED' not in raw and b'error: test failed' not in raw,'Executed workspace outcome differs')
        put(out/(version+'-workspace.combined.log'),raw);totals[version]=total
        commands.append(dict(label=version+'-workspace',argv=['cargo','+'+version+'.0','test','--offline','--locked','--workspace','--all-features'],exit_code=0,imported_completed_exec_session=True))
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'));base=['cargo','+'+version+'.0']
        checks=[('affected-clippy',base+['clippy','--offline','--locked','-p','seata-at','-p','seata-db-mysql','-p','seata-client','-p','seata-orm-rbatis','-p','seata-orm-seaorm','--all-targets','--all-features','--','-D','warnings']),
                ('host-clippy',base+['clippy','--offline','--locked','-p','seata-mysql-rm-host','--all-targets','--','-D','warnings']),
                ('default-check',base+['check','--offline','--locked','-p','seata-at','-p','seata-db-mysql','--all-targets']),
                ('normal-host-tree',base+['tree','--offline','--locked','-p','seata-mysql-rm-host','--edges','features'])]
        for label,argv in checks:
            label=version+'-'+label;print(label,flush=True)
            result=subprocess.run(argv,cwd=ROOT,env=env,capture_output=True,timeout=900,creationflags=subprocess.CREATE_NO_WINDOW)
            put(out/(label+'.stdout'),result.stdout);put(out/(label+'.stderr'),result.stderr);commands.append(dict(label=label,argv=argv,exit_code=result.returncode));save(out/'commands.json',commands)
            need(result.returncode==0,label+': '+result.stderr[-3000:].decode(errors='replace'))
            if label.endswith('normal-host-tree'):need(b'experimental_changed_commit' not in result.stdout,'Normal host enabled business first-phase commit')
    need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Executed source drift')
    save(out/'source-end.json',frozen);save(out/'result.json',dict(status='passed',totals=totals,globals=64,java_parameter_aware_selection_cases=16,real_source_mutants=4,component=component.relative_to(ROOT).as_posix(),order_mutant=order.relative_to(ROOT).as_posix(),limit_mutant=limit.relative_to(ROOT).as_posix(),complete_sql_gate=False))
    save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p)) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('DML_SELECTION_REGRESSION_PASS '+str(packet),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('component',type=Path);parser.add_argument('order',type=Path);parser.add_argument('limit',type=Path);args=parser.parse_args();run(args.packet.resolve(),args.component.resolve(),args.order.resolve(),args.limit.resolve())
