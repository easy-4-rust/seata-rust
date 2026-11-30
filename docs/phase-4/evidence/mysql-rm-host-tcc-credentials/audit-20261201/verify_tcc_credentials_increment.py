"""Verify both complete TCC credential profiles, unchanged production and retained controls."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import subprocess
from tcc_binding_runtime import ROOT
from verify_tcc_credentials import verify

BASELINE='48cd60d5623f9d4557f0404e1f090c2d6be716b0'
POST=['verify_tcc_credentials.py','tcc_credentials_controls.py','tcc_credentials_matrix.py','verify_tcc_credentials_increment.py','verify_tcc_tc_mtls_runtime.py']


def need(ok,reason):
    if not ok:raise ValueError(reason)


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def validate(audit,controls=False):
    load=lambda p:json.loads(p.read_bytes());catalog=load(audit/'catalog.json')
    need(len(catalog)==len({r['path'] for r in catalog}) and {r['path'] for r in catalog}=={p.relative_to(audit).as_posix() for p in audit.rglob('*') if p.is_file() and p.name!='catalog.json'},'Credential audit coverage differs')
    for row in catalog:
        p=(audit/row['path']).resolve();need(p.is_relative_to(audit.resolve()) and sha(p)==row['sha256'],'Credential audit digest differs')
    post=load(audit/'post-runtime-sources.json');need({r['path'] for r in post}=={'tools/formal-source-junit/'+p for p in POST} and len(post)==len(POST),'Credential checker source coverage differs')
    for row in post:need(sha(ROOT/row['path'])==row['sha256']==sha(audit/Path(row['path']).name),'Credential checker source differs')
    config=load(audit/'increment.json');need(config['specification']=='docs/phase-4/mysql-rm-host-tcc-credentials-contract.md' and config['whole_plan_complete'] is False and config['full_host_gate'] is False and config['full_security_gate'] is False,'Credential scope overstated')
    totals=collections.Counter();seen=set()
    for name in config['packets']:
        packet=(ROOT/name).resolve();need(packet.is_relative_to((ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-credentials').resolve()),'Credential packet escaped scope')
        result=load(packet/'result.json');need(result['context_report'] not in seen,'Credential profile duplicated');seen.add(result['context_report'])
        positive=verify(packet);need(positive==load(packet/'independent-validation.json'),'Credential stored verdict differs')
        totals.update({k:v for k,v in positive.items() if type(v) is int})
        negative=load(packet/'validation-controls.json');need(negative['baseline']==positive and negative['rejected']==14 and len(negative['controls'])==14 and len({r['name'] for r in negative['controls']})==14,'Credential controls missing')
        control_root=Path(negative['retained_work']).resolve();need(control_root.is_relative_to(Path('D:/codex-builds').resolve()),'Credential controls escaped scope')
        for row in negative['controls']:
            need(row['rejected'] is True and row['catalog_recomputed'] is True,'Credential control did not reject')
            if controls:
                target=(control_root/row['name']).resolve();need(target.is_relative_to(control_root),'Credential control escaped root')
                try:verify(target)
                except ValueError as error:need(str(error)==row['reason'],'Credential control rejected for another reason')
                else:raise ValueError('Corrupt credential evidence accepted')
        totals['controls']+=14
        commands={r['label']:r for r in load(packet/'commands.json')}
        for label,test in [('generate-mysql-pki','export_mysql_host_tls_material'),('generate-tc-renewal','export_renewal_tls_material'),('generate-tc-other','export_java_tls_material')]:
            row=commands[label];need(row['exit_code']==0 and row['argv'][:3]==['cargo','+1.99.0','test'] and test in row['argv'] and b'test result: ok. 1 passed;' in (packet/(label+'.stdout')).read_bytes(),'Windows PKI export did not execute')
            totals['windows_pki_export_tests']+=1
        for version in result['versions']:
            units=load(packet/(version+'-report-fault-components.json'))
            need(len(units)==3 and len({r['test'] for r in units})==3,'GNU frame regression coverage missing')
            for row in units:
                need(row['stopped']['State']['ExitCode']==0 and not row['stopped']['State']['Running'] and b'test result: ok. 1 passed;' in (packet/('logs-'+row['name']+'.stdout')).read_bytes(),'GNU frame regression did not execute')
                totals['frame_fault_unit_components']+=1
    need(seen=={'delayed','immediate'},'Dual report-policy credential matrix missing')
    accepted=totals.pop('tc_tls_accepted');rejected=totals.pop('tc_tls_rejected');tm=totals.pop('tm_tls_reconnections')
    need(accepted==56+tm and tm>=0 and rejected>=20,'Credential TC TLS registrations unexplained')
    need(dict(totals)==dict(globals=16,branches=32,context_reports=24,takeovers=8,components=20,health_transitions=64,probe_sessions=124,permission_probes=324,permission_denials=216,credential_refusals=8,tls_refusals=20,tc_tls_refusals=20,renewed_host_registrations=8,rotation_auth_probes=96,rotation_auth_refusals=32,retired_host_refusals=8,rotated_accounts=16,controls=28,frame_fault_unit_components=12,windows_pki_export_tests=6),'Credential runtime totals differ')
    equality=load(audit/'production-source-equality.json');rows=equality['files'];need(equality['basis']==BASELINE,'Credential production baseline differs')
    tracked=subprocess.check_output(['git','ls-tree','-r','--name-only',BASELINE],cwd=ROOT).decode().splitlines()
    paths={p for p in tracked if (p in ['Cargo.toml','Cargo.lock'] or p.startswith(('crates/','examples/','third_party/'))) and (p=='Cargo.lock' or Path(p).name=='Cargo.toml' or ('/src/' in p and p.endswith('.rs')))}
    need(len(rows)==897 and {r['path'] for r in rows}==paths and len({r['path'] for r in rows})==897,'Credential production inventory differs')
    raw=subprocess.check_output(['git','cat-file','--batch'],cwd=ROOT,input=''.join(BASELINE+':'+r['path']+'\n' for r in rows).encode());cursor=0
    for row in rows:
        end=raw.index(b'\n',cursor);size=int(raw[cursor:end].split()[2]);cursor=end+1;blob=raw[cursor:cursor+size];cursor+=size+1
        need(hashlib.sha256(blob).hexdigest()==row['sha256']==sha(ROOT/row['path']),'Credential production source changed')
    unit=load(audit/'redaction-tests.json');need(unit['exit_code']==0 and unit['passed']==3 and sha(audit/'tcc-credential-redaction-green.log')==unit['sha256'],'Credential redaction test evidence differs')
    log=(audit/'tcc-credential-redaction-green.log').read_text();need('Ran 3 tests' in log and '\nOK\n' in log and 'FAILED' not in log,'Credential redaction tests did not pass')
    cleanup=load(audit/'independent-cleanup.json');need({r['packet'] for r in cleanup['checked']}=={Path(p).name for p in config['packets']},'Credential cleanup coverage differs')
    total_removed=0
    for row in cleanup['checked']:
        need(row['label']=='seata.tcc.linux.owner='+row['packet'] and row['remaining']==[],'Credential cleanup owner label differs')
        removed=load(ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-credentials'/row['packet']/'cleanup.json');need(len(removed)==row['tracked_removed'] and all(r['removed'] is True for r in removed),'Credential cleanup tracked population differs');total_removed+=len(removed)
    return dict(status='verified',**totals,tc_tls_accepted=accepted,tc_tls_rejected=rejected,tm_tls_reconnections=tm,production_files_unchanged=897,qualified_containers_removed=total_removed,whole_plan_complete=False,full_host_gate=False,full_security_gate=False,full_workspace_rerun=False,windows_host_tests_rerun=False,at_xa_rerun=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('audit',type=Path);parser.add_argument('--controls',action='store_true');args=parser.parse_args();print(json.dumps(validate(args.audit,args.controls),sort_keys=True))
