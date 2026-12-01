"""Audit the full sustained increment without promoting smoke or declared gates."""
import argparse
import collections
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import zipfile
from tcc_binding_runtime import ROOT
from verify_tcc_load import verify, load, lines, need, sha
from tcc_load_controls import run as controls

BASELINE='8d4bbcf8a2be06a7efd17bb457f12083b66ee625'
POST=['verify_tcc_load.py','tcc_load_controls.py','test_tcc_load_controls.py','linux_tcc_load_observer.py','test_tcc_load_observer.py','tcc_load_matrix.py','test_tcc_load_cleanup_probe.py','verify_tcc_load_increment.py','test_tcc_load_resume.py']
NATIVE='docs/phase-4/evidence/tcc-managed/mysql_20261201_083040_8bb7dd9b'
SMOKES={'199':'20261201_083511_55d9b22a','185':'20261201_083511_f5a7ccec'}


def save(path,value):
    path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def text(path):
    raw=path.read_bytes()
    return raw.decode('utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8').replace('\r\n','\n')


def catalog_check(folder):
    rows=load(folder/'catalog.json');names={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and p.name!='catalog.json'}
    need(len(rows)==len(names) and {r['path'] for r in rows}==names,'Increment catalog coverage differs')
    for row in rows:
        path=(folder/row['path']).resolve();need(path.is_relative_to(folder.resolve()) and sha(path)==row['sha256'],'Increment catalog digest differs')


def production(audit):
    report=load(audit/'production-source-comparison.json');rows=report['files']
    need(report['basis']==BASELINE and len(rows)==897 and len({r['path'] for r in rows})==897,'Sustained production comparison basis differs')
    names=subprocess.check_output(['git','ls-tree','-r','--name-only',BASELINE],cwd=ROOT).decode().splitlines()
    expected={p for p in names if (p in ['Cargo.toml','Cargo.lock'] or p.startswith(('crates/','examples/','third_party/'))) and (p=='Cargo.lock' or Path(p).name=='Cargo.toml' or ('/src/' in p and p.endswith('.rs')))}
    need({r['path'] for r in rows}==expected,'Sustained production comparison omitted files')
    raw=subprocess.check_output(['git','cat-file','--batch'],cwd=ROOT,input=''.join(BASELINE+':'+r['path']+'\n' for r in rows).encode());cursor=0;changed=[]
    for row in rows:
        end=raw.index(b'\n',cursor);size=int(raw[cursor:end].split()[2]);cursor=end+1;blob=raw[cursor:cursor+size];cursor+=size+1
        before=hashlib.sha256(blob).hexdigest();after=sha(ROOT/row['path'])
        need(before==row['baseline_sha256'] and after==row['current_sha256'] and row['unchanged'] is (before==after),'Sustained production comparison drifted')
        if before!=after:changed.append(row['path'])
    need(changed==report['modified']==['crates/seata_db_mysql/src/mysql_tcc_resource_manager.rs'] and report['unchanged']==896,'Sustained increment changed unrelated production sources')
    return dict(compared=897,unchanged=896,modified=changed)


def native_regression(audit):
    packet=ROOT/NATIVE;catalog_check(packet)
    sources=load(packet/'source-inputs.json')
    with zipfile.ZipFile(packet/'source-inputs.zip') as archive:
        need(set(archive.namelist())=={r['path'] for r in sources},'Fence regression source coverage differs')
        for row in sources:need(hashlib.sha256(archive.read(row['path'])).hexdigest()==row['sha256']==sha(ROOT/row['path']),'Fence regression executed another source')
    result=load(packet/'result.json');need(result['Rust_versions']==['1.99','1.85'] and result['selected_case'] is None and result['expected_failure'] is None and result['whole_plan_complete'] is False,'Fence regression scope differs')
    for version in ['1.99','1.85']:
        artifact=load(packet/(version+'-artifact.json'));need(sha(Path(artifact['path']))==artifact['sha256'],'Fence regression binary differs')
    # 旧验证器使用同名顶层 validate 模块；独立解释器保留各自的真实导入边界。
    code="import sys,json;from pathlib import Path;sys.path.insert(0,'tools/formal-source-junit');from validate_tcc_managed import mysql_case;packet=Path(sys.argv[1]);[(mysql_case(packet,version,index)) for version in ['1.99','1.85'] for index in range(8)];print(json.dumps(dict(cases=16)))"
    argv=['python','-B','-c',code,str(packet)]
    executed=subprocess.run(argv,cwd=ROOT,env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp'),capture_output=True,timeout=120)
    (audit/'native-fence-validator.stdout').write_bytes(executed.stdout);(audit/'native-fence-validator.stderr').write_bytes(executed.stderr)
    save(audit/'native-fence-validator-command.json',dict(argv=argv,exit_code=executed.returncode))
    need(executed.returncode==0 and json.loads(executed.stdout)==dict(cases=16),'Independent native Fence validation failed')
    need(load(packet/'cleanup.json')['owned_container_removed'] is True,'Fence regression database remains')
    return dict(cases=16,source_and_catalog_checked=True,packet=NATIVE,original_tc_rerun=False)


def local_checks(audit):
    results={}
    for version in ['199','185']:
        affected=text(audit/('tcc-load-affected-'+version+'.log'))
        need(re.findall(r'test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;',affected)==[('73','7'),('3','0')],'Affected component test results differ')
        target=text(audit/('tcc-load-final-native-'+version+'.log'))
        need('test result: ok. 3 passed; 0 failed; 2 ignored;' in target,'Final load parameter tests not executed')
        for prefix in ['tcc-load-final-clippy-','tcc-load-final-harness-clippy-','tcc-load-default-check-']:
            log=text(audit/(prefix+version+'.log'));need('Finished `dev` profile' in log and not re.search(r'(^|\n)error(?:\[|:)',log),'Default/strict affected check failed')
        maintenance=text(audit/('tcc-load-maintenance-'+version+'.log'))
        need(re.findall(r'test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;',maintenance)==[('2','0'),('1','0')] and 'original_oneway_undo_cleanup_has_no_reply_and_keeps_the_registered_channel_usable ... ok' in maintenance,'One-way maintenance TCP tests not executed')
        results[version]=dict(affected_local_passed=76,affected_ignored=7,final_load_parameter_passed=3,load_live_ignored=2,maintenance_tcp_passed=3,strict_all_targets=True,strict_final_load_target=True,default_check=True)
    for name,count in [('tcc-load-python-units.log',2),('tcc-load-observer-tests.log',5),('tcc-load-cleanup-probe-tests.log',3),('tcc-load-resume-green.log',5)]:
        log=text(audit/name);need('Ran '+str(count)+' tests' in log and '\nOK\n' in log and 'FAILED' not in log,'Sustained Python component tests not executed')
    return dict(versions=results,python_passed=15,whole_workspace_rerun=False,at_xa_rerun=False)


def retained_controls(packet,work,smoke,recheck):
    if not (work/'result.json').exists():controls(packet,work,smoke)
    proof=controls(packet,work,smoke,True) if recheck else load(work/'result.json')
    expected=28 if smoke else 30
    need(proof['base']['base']==str(packet.resolve()) and proof['base']['catalog_sha256']==sha(packet/'catalog.json') and proof['base']['baseline']==verify(packet,smoke) and proof['base']['smoke'] is smoke and proof['rejected']==expected and len(proof['controls'])==expected and len({r['name'] for r in proof['controls']})==expected and proof['full_counterexamples_instantiated'] is True,'Sustained retained control scope differs')
    if not smoke:need({'maintenance-rewritten-as-sync','maintenance-pretended-tcc'}<={r['name'] for r in proof['controls']},'Sustained maintenance negative coverage missing')
    for row in proof['controls']:need(row['rejected'] is True and row['catalog_recomputed'] is True and sha(work/'deltas'/(row['name']+'.json'))==row['delta_sha256'],'Sustained retained control changed')
    return proof


def resumed_controls(audit,packet,work,positive,version):
    # 仅复用已经实际完成的完整反例检查；当前检查器或原包改变时必须重新执行。
    sources={row['path']:row['sha256'] for row in load(audit/'post-runtime-sources.json')}
    for name in ['verify_tcc_load.py','tcc_load_controls.py']:
        path='tools/formal-source-junit/'+name
        need(path in sources and sources[path]==sha(ROOT/path)==sha(audit/name),'Resumed full control checker changed')
    checkpoint=load(audit/('control-checkpoint-'+version+'.json'))
    need(checkpoint['control_recheck'] is True and checkpoint['positive']==positive,'Resumed full control positive changed')
    proof=retained_controls(packet,work,False,False)
    need(checkpoint['proof']==proof,'Resumed full control proof changed')
    return proof


def source_snapshot(audit):
    rows=[]
    for name in POST:
        path=ROOT/'tools/formal-source-junit'/name;shutil.copyfile(path,audit/name);rows.append(dict(path=path.relative_to(ROOT).as_posix(),sha256=sha(path)))
    save(audit/'post-runtime-sources.json',rows)


def cleanup_probe(owner,audit):
    need(bool(re.fullmatch(r'\d{8}_\d{6}_[a-f0-9]{8}',owner)),'Sustained cleanup owner malformed')
    argv=['docker','--config','D:/Temp/seata-docker-config','ps','-a','--filter','label=seata.tcc.load.owner='+owner,'--format','{{.ID}}'];observations=[]
    for attempt in range(1,4):
        try:
            probe=subprocess.run(argv,capture_output=True,timeout=30)
            observations.append(dict(attempt=attempt,exit_code=probe.returncode,stdout=probe.stdout.decode(errors='replace'),stderr=probe.stderr.decode(errors='replace'),timeout=False))
        except subprocess.TimeoutExpired:
            observations.append(dict(attempt=attempt,timeout=True))
        save(audit/('cleanup-observation-'+owner+'.json'),dict(owner=owner,argv=argv,observations=observations))
        current=observations[-1]
        if not current['timeout'] and current['exit_code']==0:
            need(not current['stdout'].strip(),'Sustained full-owner containers remain')
            return dict(owner=owner,remaining=[],observation_attempts=attempt)
        if attempt<3:time.sleep(.25)
    raise ValueError('Sustained cleanup query unavailable; absence not established')


def preflight(audit,recheck=False):
    audit=Path(audit).resolve();need(audit.is_relative_to((ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-sustained').resolve()),'Sustained audit escaped scope')
    result=dict(status='SUSTAINED_PREFLIGHT_ONLY',production=production(audit),native_fence=native_regression(audit),local=local_checks(audit),smokes={},whole_plan_complete=False,full_host_gate=False,full_security_gate=False)
    for version,token in SMOKES.items():
        packet=ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-sustained'/token;positive=verify(packet,True);need(positive['version']==version,'Sustained smoke version differs')
        try:verify(packet)
        except ValueError as error:need(str(error)=='Short smoke cannot qualify as sustained load','Smoke was rejected for a different requirement')
        else:raise ValueError('Smoke qualified as sustained load')
        work=Path('D:/codex-builds')/('tcc-load-controls-final-smoke-'+version+'-'+token.split('_')[-1]);proof=retained_controls(packet,work,True,recheck)
        result['smokes'][version]=dict(packet=packet.relative_to(ROOT).as_posix(),positive=positive,controls=proof['rejected'],retained_work=str(work),control_recheck=recheck,qualified_as_sustained=False)
    command=subprocess.run(['python','-B','tools/delivery-audit/audit.py','--check'],cwd=ROOT,env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp'),capture_output=True,timeout=30)
    need(command.returncode==0,'Full master plan inventory stale');result['master']=json.loads(command.stdout);need(result['master']['whole_plan_complete'] is False,'Full master plan completion overstated')
    source_snapshot(audit);save(audit/'preflight.json',result)
    return result


def complete(audit,packets,recheck=False,resume_full=False):
    need(len(packets)==2,'Both sustained toolchains are required')
    audit=Path(audit).resolve();need(audit.is_relative_to((ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-sustained').resolve()),'Sustained audit escaped scope')
    positives={};references={};proofs={};cleanup=[];jobs={}
    for packet in map(lambda p:Path(p).resolve(),packets):
        need(packet.is_relative_to((ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-sustained').resolve()),'Sustained packet escaped scope')
        positive=verify(packet);version=positive['version'];need(version not in positives,'Sustained toolchain duplicated');positives[version]=positive;references[version]=packet.relative_to(ROOT).as_posix()
        owner=load(packet/'mysql-started.json')['Config']['Labels']['seata.tcc.load.owner'];work=Path('D:/codex-builds')/('tcc-load-controls-'+owner)
        cleanup_probe(owner,audit)
        jobs[version]=(packet,work,owner)
    need(set(positives)=={'199','185'},'Sustained dual toolchains missing')
    # 两个反例工作目录独立；仅共享只读原包与检查器，避免重复运行实际事务。
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures={(executor.submit(resumed_controls,audit,packet,work,positives[version],version) if resume_full else executor.submit(retained_controls,packet,work,False,recheck)):version for version,(packet,work,owner) in jobs.items()}
        for future in as_completed(futures):
            version=futures[future];proofs[version]=future.result();packet,work,owner=jobs[version]
            save(audit/('control-checkpoint-'+version+'.json'),dict(positive=positives[version],proof=proofs[version],control_recheck=(recheck or resume_full)))
            cleanup.append(dict(cleanup_probe(owner,audit),tracked_removed=len(load(packet/'cleanup.json'))))
    pref=preflight(audit,recheck);totals=collections.Counter()
    for positive in positives.values():totals.update({k:v for k,v in positive.items() if type(v) is int and k not in ['duration_ms','observation_retries']})
    result=dict(status='TCC_SUSTAINED_INCREMENT_VERIFIED',specification='docs/phase-4/mysql-rm-host-tcc-sustained-load-contract.md',packets=references,profiles=positives,totals=dict(totals),controls=sum(p['rejected'] for p in proofs.values()),control_recheck=(recheck or resume_full),full_controls_resumed=resume_full,production=pref['production'],local=pref['local'],native_fence=pref['native_fence'],master=pref['master'],whole_plan_complete=False,full_host_gate=False,full_security_gate=False,maximum_capacity_claim=False)
    save(audit/'full-runtime-controls.json',proofs);save(audit/'independent-cleanup.json',cleanup);save(audit/'independent-validation.json',result)
    source_snapshot(audit);save(audit/'catalog.json',[dict(path=p.relative_to(audit).as_posix(),sha256=sha(p)) for p in sorted(audit.rglob('*')) if p.is_file() and p.name!='catalog.json'])
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--preflight',action='store_true');parser.add_argument('--packet',type=Path,action='append',default=[]);parser.add_argument('--recheck-controls',action='store_true');parser.add_argument('--resume-full-controls',action='store_true');args=parser.parse_args()
    result=preflight(args.audit,args.recheck_controls) if args.preflight else complete(args.audit,args.packet,args.recheck_controls,args.resume_full_controls)
    print(json.dumps(dict(status=result['status'],whole_plan_complete=False,full_host_gate=False)))
