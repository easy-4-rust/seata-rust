"""Independently verify explicit XA grants, actual denials and hidden-constraint checks."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from java_writer_jdbc_profile_tc import ROOT, reg
from validate_linux_xa_original_tc import load, need, sha, verify
from validate_linux_xa_environment import environment
from validate_xa_binding_retirement import retirement


TABLES=['branch','commit_witness','prepare_evidence','guard_enrollment','session_guard']


def parts(value):
    text=re.sub(r'[`\s]','',value.upper())
    return {(name,tuple(sorted(columns.split(','))) if columns else ()) for name,columns in re.findall(r'([A-Z_]+)(?:\(([^)]*)\))?',text)}


def grants(text,user):
    host=user!='xa_tls_writer';actual={}
    for line in text.splitlines():
        need(line.startswith('GRANT ') and ' ON ' in line and ' TO ' in line,'Runtime XA inherited role or unsupported grant form')
        privileges,rest=line[6:].split(' ON ',1);scope=rest.split(' TO ',1)[0]
        actual.setdefault(scope,set()).update(parts(privileges))
    expected={'*.*':{('USAGE',())}|({('XA_RECOVER_ADMIN',())} if host else set())}
    expected['`admission`.*']={('LOCKTABLES',())}
    for table in TABLES:
        values={('SELECT',())}
        if not host or table in ['branch','session_guard']:values.add(('INSERT',()))
        if host and table=='branch':values.add(('UPDATE',('COMPLETED','PHASE')))
        if host and table=='prepare_evidence':values.add(('UPDATE',('PHASE',)))
        expected[f'`admission`.`seata_rs_xa_{table}_v1`']=values
    if not host:expected['`admission`.`xa_managed`']={(name,()) for name in ['SELECT','INSERT','UPDATE','DELETE']}
    for routine in ['seata_rs_at_constraint_flags_v1','host_tls_observe']:
        expected[f'PROCEDURE `admission`.`{routine}`']={('EXECUTE',())}
    need(actual==expected,'Actual runtime XA grants differ from separate role profile: '+user)


def privileges(out):
    result=load(out/'result.json');need(result.get('least_privilege') is True and result['permission_containers']==2 and result['tc_mtls'] and result['database_tls'],'XA least privilege scope differs')
    inputs=load(out/'source-inputs.json')
    paths=['deploy/mysql/xa_writer_grants.sql.in','deploy/mysql/xa_rm_grants.sql.in','deploy/mysql/at_metadata_grants.sql.in','deploy/mysql/README_XA.md','tools/formal-source-junit/linux_xa_privileges.py','tools/formal-source-junit/validate_linux_xa_privileges.py','docs/phase-4/mysql-rm-host-xa-privileges-contract.md']
    need(all(path in inputs for path in paths),'XA grant source scope differs')
    values=dict(SCHEMA='admission',BUSINESS_TABLE='xa_managed',WRITER_USER='xa_tls_writer',METADATA_USER='xa_metadata',ACCOUNT_HOST='%')
    for name,extra in [('at_metadata_grants.sql.in',{}),('xa_writer_grants.sql.in',{}),('xa_rm_grants.sql.in',dict(RM_USER='host_tls_one')),('xa_rm_grants.sql.in',dict(RM_USER='host_tls_two'))]:
        text=re.sub(r'\{\{([A-Z_]+)\}\}',lambda m:(values|extra)[m[1]],(ROOT/'deploy/mysql'/name).read_text(encoding='utf-8'))
        label=name.removesuffix('.sql.in')+('-'+extra['RM_USER'] if extra else '')
        need((out/'privileges'/(label+'.sql')).read_text(encoding='utf-8')==text,'Rendered XA deployment template differs')
    body=(ROOT/'crates/seata_db_mysql/migrations/012_seata_rs_at_constraint_flags.sql').read_text(encoding='utf-8').replace('CREATE PROCEDURE seata_rs_at_constraint_flags_v1',"CREATE DEFINER='xa_metadata'@'%' PROCEDURE seata_rs_at_constraint_flags_v1")
    need((out/'privileges/metadata-procedure.sql').read_text(encoding='utf-8')==body,'XA locked-definer source body differs')
    facts=(out/'least-xa-definer-facts.stdout').read_bytes().splitlines()
    need(facts[:4]==[b'host_tls_one\t%\tX509\tN',b'host_tls_two\t%\tX509\tN',b'xa_metadata\t%\t\tY',b'xa_tls_writer\t%\tX509\tN'],'XA account lock/X509 facts differ')
    need((out/'least-xa-procedure-contract.stdout').read_bytes().strip()==b'xa_metadata@%\tDEFINER\tREADS SQL DATA','XA actual definer routine contract differs')
    codec=subprocess.check_output(['git','-C',str(reg.ORACLE),'show',reg.PIN+':serializer/seata-serializer-seata/src/main/java/org/apache/seata/serializer/seata/protocol/transaction/UndoLogDeleteRequestCodec.java'])
    need((out/'original-undo-cleanup-codec-source.stdout').read_bytes()==codec,'Original Java Undo cleanup codec source differs')
    total_denials=0
    for version in ['1.99','1.85']:
        for user in ['xa_tls_writer','host_tls_one','host_tls_two']:
            grants((out/('least-xa-'+version+'-grants-'+user+'.stdout')).read_text(),user)
            probes=load(out/'privileges'/(version+'-'+user+'-probes.json'))
            need(len(probes)==(25 if user=='xa_tls_writer' else 30) and len({row['name'] for row in probes})==len(probes),'XA real privilege refusal coverage differs')
            for row in probes:
                need(row['argv'][:2]==['docker','exec'] and '-u'+user in row['argv'] and '--ssl-mode=VERIFY_IDENTITY' in row['argv'],'XA privilege probe used a different account/TLS policy')
                allowed=row['name'] in ['identity','locking_read'] or (row['name']=='xa_recover' and user!='xa_tls_writer')
                need(row['expected_allowed']==allowed,'XA privilege probe expected policy differs')
                if allowed:
                    need(row['exit_code']==0,'Allowed XA account identity/recovery probe failed')
                    if row['name']=='identity':need(row['stdout'].splitlines()==[user+'@%','Ssl_version\tTLSv1.3'],'Actual XA runtime account TLS identity differs')
                else:
                    error=re.search(r'ERROR 1401 \(XAE03\).*XAER_RMERR',row['stderr']) if user=='xa_tls_writer' and row['name']=='xa_recover' else re.search(r'ERROR (1044|1142|1143|1227|1370)\b',row['stderr'])
                    need(row['exit_code']!=0 and error,'Forbidden XA operation was not actually refused')
                    total_denials+=1
        control=load(out/'privileges'/(version+'-recover-permission-control.json'))
        need(control['granted_exit_code']==0 and control['granted_stdout']=='' and control['after_exit_code']!=0
             and re.search(r'ERROR 1401 \(XAE03\).*XAER_RMERR',control['after_stderr']),'Writer XA recovery error lacks grant/revoke causal control')
        grants((out/('least-xa-'+version+'-writer-grants-after-control.stdout')).read_text(),'xa_tls_writer')
        commands=load(out/'commands.json')
        grant=next(row for row in commands if row['label']=='least-xa-'+version+'-recover-control-grant')
        revoke=next(row for row in commands if row['label']=='least-xa-'+version+'-recover-control-revoke')
        need(grant['argv'][-1]=="GRANT XA_RECOVER_ADMIN ON *.* TO 'xa_tls_writer'@'%'" and revoke['argv'][-1]=="REVOKE XA_RECOVER_ADMIN ON *.* FROM 'xa_tls_writer'@'%'",'Writer XA recovery causal privilege change differs')
        artifact=load(out/'permission-artifacts.json')[version]
        need(Path(artifact['path']).read_bytes()[:4]==b'\x7fELF' and sha(Path(artifact['path']))==artifact['sha256'],'XA restricted component executable differs')
        started=load(out/('permissions-'+version+'-started.json'));ended=load(out/('permissions-'+version+'-ended.json'))
        need(started['State']['Running'] and started['State']['Pid']>0 and ended['Id']==started['Id'] and not ended['State']['Running'] and ended['State']['ExitCode']==0
             and 'SEATA_XA_WRITER_USER=xa_tls_writer' in started['Config']['Env'],'Actual XA restricted component process differs')
        proof=load(out/('permissions-'+version+'-observations/proof/restricted-xa-roles.json'))
        need({key:proof[key] for key in ['roles','crud_operations','hidden_protocol_rejections','hidden_business_rejections','routine_revoke_rejections','business_rows']}==dict(roles=3,crud_operations=3,hidden_protocol_rejections=6,hidden_business_rejections=2,routine_revoke_rejections=1,business_rows=0),'Hidden XA constraint/CRUD/revoke matrix differs')
        need(b'test result: ok. 1 passed;' in (out/('permissions-'+version+'-logs.stdout')).read_bytes(),'Actual restricted component test did not pass')
        records=[]
        for row in (out/('permissions-'+version+'-commands.stdout')).read_bytes().splitlines():
            connection,command,argument=row.split(b'\t',2);records.append((int(connection),command.decode(),bytes.fromhex(argument.decode()).decode(errors='replace')))
        for user in ['xa_tls_writer','host_tls_one','host_tls_two']:
            ids={connection for connection,command,argument in records if command=='Connect' and argument.startswith(user+'@')}
            need(ids and any(connection in ids and 'CALL `admission`.`seata_rs_at_constraint_flags_v1`' in argument for connection,command,argument in records),'Restricted XA actor did not use fixed metadata routine: '+user)
        for mode in ['normal','recover']:
            for direction in ['commit','rollback']:
                label=version+'-'+(mode+'-' if mode!='normal' else '')+direction;state=load(out/label/'client-started.json')
                need('SEATA_XA_WRITER_USER=xa_tls_writer' in state['Config']['Env'],'Actual XA branch producer used broad credentials')
                commands=(out/(label+'-host-role-commands.stdout')).read_bytes().splitlines()
                need(commands,'Actual XA host SQL transcript missing')
                for command in commands:
                    sql=bytes.fromhex(command.split(b'\t',2)[2].decode()).decode(errors='replace').lower().replace('seata_rs_at_constraint_flags_v1','')
                    need(not re.search(r'\b(?:undo_log|seata_rs_at_\w+)\b',sql),'XA-only host attempted AT/Undo SQL')
    need(total_denials==154,'XA runtime denial cardinality differs')
    return dict(status='verified',globals=8,named_permission_denials=total_denials,causal_repeat_denials=2,actual_permission_denials=total_denials+2,hidden_and_revoke_rejections=18,crud_operations=6,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);args=parser.parse_args()
    verify(args.packet);environment(args.packet);retirement(args.packet);print(privileges(args.packet))
