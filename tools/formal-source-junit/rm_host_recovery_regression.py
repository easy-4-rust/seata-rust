"""Verify original parser images and run both Rust workspace/strict gates for host recovery."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from java_writer_jdbc_profile_tc import ROOT, need, save, sha
from validate_rm_host_recovery import verify


def details(packet):
    oracle=json.loads((packet/'java-oracle.json').read_bytes())['cases']
    observations=json.loads((packet/'observations.json').read_bytes())
    for row in observations:
        label=row['version']+'-'+row['direction'];phase=row['phase']
        matches=[case for case in oracle if case['path']==label+'/original.undo.json']
        need(matches==[dict(path=label+'/original.undo.json',xid=phase['xid'],branch_id=phase['branch_id'],logs=1)],'Original Java identity/log count differs')
        graph=json.loads((packet/label/'original.undo.json').read_bytes())
        need(graph['xid']==phase['xid'] and graph['branchId']==phase['branch_id'],'Undo payload identity differs')
        logs=graph['sqlUndoLogs'][1];need(len(logs)==1 and logs[0]['sqlType']=='UPDATE' and logs[0]['tableName']=='rm_host_records','Undo operation differs')
        for image,value in [('beforeImage',10),('afterImage',11)]:
            rows=logs[0][image]['rows'][1];need(len(rows)==1,'Undo image row count differs')
            fields=rows[0]['fields'][1]
            need([(field['name'],field['type'],field['keyType'],field['value']) for field in fields]==[('id',4,'PRIMARY_KEY',1),('v',4,'NULL',value)],'Original Java image fields differ')
    return dict(globals=len(observations),java_identity_and_images=True,columns=['id','v'],before=[1,10],after=[1,11])


def run(packet):
    verify(packet)
    privileges=json.loads((packet/'result.json').read_bytes()).get('least_privilege',False)
    access_health=json.loads((packet/'result.json').read_bytes()).get('access_health',False)
    if privileges:
        from validate_rm_host_privileges import verify as verify_privileges
        verify_privileges(packet)
    out=packet/'regression';out.mkdir(exist_ok=False)
    save(out/'java-image-checks.json',details(packet))
    frozen=json.loads((packet/'source-inputs.json').read_bytes())
    frozen[Path(__file__).relative_to(ROOT).as_posix()]=sha(Path(__file__))
    if privileges:
        controls=ROOT/'tools/formal-source-junit/rm_host_privilege_controls.py'
        frozen[controls.relative_to(ROOT).as_posix()]=sha(controls)
    save(out/'source-inputs.json',frozen)
    env=os.environ|dict(CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),TEMP='D:/Temp',TMP='D:/Temp',
        CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[];totals={}
    for version in ['1.99','1.85']:
        env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
        base=['cargo','+'+version+'.0']
        for name,argv in [
            ('workspace',base+['test','--offline','--locked','--workspace','--all-features']),
            ('client-clippy',base+['clippy','--offline','--locked','-p','seata-client','--all-targets','--all-features','--','-D','warnings']),
            ('host-clippy',base+['clippy','--offline','--locked','-p','seata-mysql-rm-host','--all-targets','--','-D','warnings']),
            ('tls-fixture-clippy',base+['clippy','--offline','--locked','-p','seata-transport','--features','tls','--test','tls_transport','--','-D','warnings']),
            ('plaintext-producer-clippy',base+['clippy','--offline','--locked','-p','seata-client','--features','experimental_changed_commit','--test','live_rm_host_recovery','--','-D','warnings']),
            ('normal-host-tree',base+['tree','--offline','--locked','-p','seata-mysql-rm-host','--edges','features'])]:
            label=version+'-'+name;print(label,flush=True)
            result=subprocess.run(argv,cwd=ROOT,env=env,capture_output=True,timeout=1200,creationflags=subprocess.CREATE_NO_WINDOW)
            (out/(label+'.stdout')).write_bytes(result.stdout);(out/(label+'.stderr')).write_bytes(result.stderr)
            commands.append(dict(label=label,argv=argv,exit_code=result.returncode));save(out/'commands.json',commands)
            need(result.returncode==0,label+': '+(result.stdout+result.stderr)[-3000:].decode(errors='replace'))
            if name=='workspace':
                rows=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored',result.stdout)
                total=[sum(int(row[i]) for row in rows) for i in range(3)]
                need(total==([916,0,429] if access_health else [912,0,428] if privileges else [904,0,425] if json.loads((packet/'result.json').read_bytes()).get('database_tls') else [895,0,424]),'Unexpected workspace counts');totals[version]=total
            if name=='normal-host-tree':need(b'experimental_changed_commit' not in result.stdout,'Normal host enabled business commit')
    if privileges:
        from rm_host_privilege_controls import run as control_run
        control_run(packet,out)
    need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Frozen recovery/runtime source drift')
    save(out/'source-end.json',frozen);save(out/'result.json',dict(status='passed',totals=totals,globals=4,least_privilege=privileges,evidence_controls=12 if privileges else 0))
    save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p)) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('HOST_RECOVERY_REGRESSION_PASS '+str(packet),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--evidence',type=Path,required=True);run(parser.parse_args().evidence.resolve())
