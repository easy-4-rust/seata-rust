"""Check actual least-role TCC DML sessions, TLS failures and immutable deployment assets."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile
from verify_linux_tcc_host import verify as generic,need

USERS=['tcc_tls_writer','tcc_rm_one','tcc_rm_two']
COMMON={'identity','context_lock','fence_lock','business_read','business_insert','business_update','business_delete','fence_insert'}
NAMES=COMMON|{'fence_status','fence_identity','fence_application','fence_delete','context_insert','context_update','context_delete','other_lock','permanent_create','temporary_create','alter','drop','account','system_accounts','global_setting','raw_fk_dictionary','routine_alter','observer_read','tc_read'}


def verify(out,full=True):
    result=json.loads((out/'result.json').read_bytes())
    if result.get('report_fault'):
        from verify_linux_tcc_report_loss_host import verify as faults
        totals=faults(out,full)
    else:totals=generic(out,full)
    load=lambda p:json.loads(p.read_bytes())
    result=load(out/'result.json');need(result['database_security'] is True and result['report_fault'] in [None,'report_lost','report_cancel','report_reject'],'Security runtime scope differs')
    policy=(out/'tcc-security-server-policy.stdout').read_text().splitlines()
    need(policy[0]=='1\tTLSv1.3','Actual server TLS policy differs')
    accounts={r.split('\t')[0]:r.split('\t')[1:] for r in policy[1:6]}
    need(accounts=={'tcc_metadata':['%','','Y'],'tcc_tc':['%','ANY','N'],**{user:['%','X509','N'] for user in USERS}},'Actual locked/X509 database accounts differ')
    credentials=load(out/'credential-bindings.json');hashes=set(credentials['identities'].values())
    need(credentials['evidence_redacted'] is True and set(credentials['identities'])==set(USERS+['tcc_tc']) and len(hashes)==4 and all(re.fullmatch('[a-f0-9]{64}',h) for h in hashes),'Separate role credential bindings missing')
    if result.get('credential_rotation'):
        for p in out.glob('*/credential-generations.json'):
            for row in load(p).values():hashes.add(row['new'])
    # 随机口令为 48 位十六进制；公开哈希支持不保留明文值的独立泄漏检查。
    def private_absent(raw):
        for candidate in re.findall(rb'(?<![a-fA-F0-9])[a-f0-9]{48}(?![a-fA-F0-9])',raw):
            need(hashlib.sha256(candidate).hexdigest() not in hashes,'Private role credential leaked into evidence')
    for file in out.rglob('*'):
        if file.is_file():
            private_absent(file.read_bytes())
            if file.suffix=='.zip':
                with zipfile.ZipFile(file) as archive:
                    for name in archive.namelist():private_absent(archive.read(name))
    commands=load(out/'commands.json');by_name={r['label']:r for r in commands}
    config=(out/'application.yml').read_text()
    need('      user: tcc_tc' in config and '      password: [tcc_tc-password]' in config and 'sslMode=VERIFY_IDENTITY' in config,'Original TC did not use its private TLS identity')
    if result.get('report_fault')=='report_reject':
        for version in result['versions']:
            for mode in result['modes']:
                args=by_name[version+'-rollback-'+mode+'-tc-write-denied']['argv']
                need('-utcc_tc' in args and '--ssl-mode=VERIFY_IDENTITY' in args and 'MYSQL_PWD=[tcc_tc-password]' in args,'Privilege fault did not target original TC TLS identity')
    for user in USERS:
        need(by_name['broad-context-update-'+user]['exit_code']==0,'Broad-credential RED boundary not demonstrated')
    permission_checks=denials=credential_denials=refusals=0
    for version in result['versions']:
        for user in USERS:
            tail=' TO `'+user+'`@`%`'
            expected={'GRANT USAGE ON *.*'+tail,'GRANT LOCK TABLES ON `admission`.*'+tail,'GRANT SELECT, INSERT, UPDATE, DELETE ON `admission`.`tcc_managed`'+tail,
                      'GRANT EXECUTE ON PROCEDURE `admission`.`host_tls_observe`'+tail,'GRANT EXECUTE ON PROCEDURE `admission`.`seata_rs_at_constraint_flags_v1`'+tail,
                      ('GRANT SELECT, INSERT ON `admission`.`seata_rs_tcc_context_v1`' if user==USERS[0] else 'GRANT SELECT ON `admission`.`seata_rs_tcc_context_v1`')+tail,
                      ('GRANT SELECT, INSERT ON `admission`.`seata_rs_tcc_fence_v1`' if user==USERS[0] else 'GRANT SELECT, INSERT, UPDATE (`status`) ON `admission`.`seata_rs_tcc_fence_v1`')+tail}
            need(set((out/(version+'-grants-'+user+'.stdout')).read_text().splitlines())==expected,'Runtime grant footprint exceeds TCC profile')
            probes=load(out/'privileges'/(version+'-'+user+'-probes.json'))
            need(len(probes)==27 and {r['name'] for r in probes}==NAMES,'Actual permission probe matrix missing')
            allowed=COMMON|({'context_insert'} if user==USERS[0] else {'fence_status'})
            for row in probes:
                permit=row['name'] in allowed
                need(row['allowed'] is permit and (row['exit_code']==0) is permit,'TCC role capability boundary changed')
                record=by_name['privilege-'+version+'-'+user+'-'+row['name']]
                need(record['exit_code']==row['exit_code'] and record['argv'][-1]==row['statement'] and '-u'+user in record['argv'] and '--ssl-mode=VERIFY_IDENTITY' in record['argv'] and 'MYSQL_PWD=['+user+'-password]' in record['argv'],'Permission probe did not use exact TLS principal')
                if not permit:need(re.search(r'ERROR (1044|1142|1143|1227|1370)\b',row['stderr']) is not None,'Privilege refusal not authoritative')
                else:
                    if row['name']=='identity':need(row['stdout'].splitlines()==[user+'@%','Ssl_version\tTLSv1.3'],'Probe principal/TLS differs')
                permission_checks+=1;denials+=not permit
        cross=load(out/'privileges'/(version+'-credential-isolation.json'))
        need(len(cross)==2 and {r['source'] for r in cross}=={'tcc_rm_one','tcc_rm_two'},'Cross-role credential controls missing')
        for row in cross:
            need(row['target']=='tcc_tls_writer' and row['exit_code']!=0 and 'ERROR 1045' in row['stderr'],'RM credential authenticated as writer')
            record=by_name['credential-cross-'+version+'-'+row['source']]
            need('MYSQL_PWD=['+row['source']+'-password]' in record['argv'] and '-utcc_tls_writer' in record['argv'],'Cross-role credential proof changed');credential_denials+=1
        for scenario in ['wrong_root','wrong_san','missing_client','wrong_client','wrong_password']:
            label=version+'-tls-'+scenario;path=out/'tls-refusals'/label;proof=load(path/'result.json')
            need(proof['version']==version and proof['scenario']==scenario and proof['tc_contacted'] is False and proof['journal_exists'] is False and proof['trap_positive_control'] is True,'TLS failure crossed TC/journal boundary')
            need(proof['error']==dict(schema_version=1,event='error',stage='database_connect',exit_code=1,client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False),'TLS refusal stage/cleanup differs')
            need(proof['stopped']['State']['ExitCode']==0 and not proof['stopped']['State']['Running'] and b'test result: ok. 1 passed;' in (out/(label+'-actor-result.stdout')).read_bytes(),'Actual TLS refusal test did not execute')
            need(by_name[label+'-trap-control']['exit_code']==0,'TC trap positive control not executed');refusals+=1
        for direction in result['directions']:
            for mode in result['modes']:
                label='-'.join([version,direction,mode]);case=out/label
                start=load(case/'role-session-start.json')['after_connection_id']
                sessions=[line.split('\t') for line in (out/(label+'-role-tls-sessions.stdout')).read_text().splitlines()]
                expected_users={'tcc_tls_writer','tcc_rm_one'}|({'tcc_rm_two'} if mode=='recover' else set())
                need({r[1] for r in sessions}==expected_users and all(int(r[0])>start and r[2]=='TLSv1.3' and r[3] not in ['','NULL'] for r in sessions),'Actual business-role TLS session matrix differs')
                owners={int(r[0]):r[1] for r in sessions}
                queries=[(int(t),k,bytes.fromhex(s)) for t,k,s in (line.split('\t') for line in (out/(label+'-queries.stdout')).read_text().splitlines())]
                abandoned=load(case/'abandoned-mysql-session.json')['connection_id'] if mode=='recover' else None
                for thread,kind,sql in queries:
                    if kind=='Execute' and sql.startswith((b'INSERT INTO tcc_managed',b'UPDATE tcc_managed',b'DELETE FROM tcc_managed')):
                        principal='tcc_tls_writer' if sql.startswith(b'INSERT') else 'tcc_rm_one' if thread==abandoned or mode=='normal' else 'tcc_rm_two'
                        need(owners.get(thread)==principal,'Business DML escaped exact narrow role/TLS session')
                need((out/(label+'-role-sessions-closed.stdout')).read_bytes()==b'','Narrow-role physical sessions leaked')
                tc=[line.split('\t') for line in (out/(label+'-tc-tls-sessions.stdout')).read_text().splitlines()]
                need(tc and all(r[1]=='tcc_tc' and r[2]=='TLSv1.3' and r[3] not in ['','NULL'] for r in tc),'Original TC database TLS not observed')
                for name,user in [('host-container-started.json','tcc_rm_one')]+([('recovered-container-started.json','tcc_rm_two')] if mode=='recover' else []):
                    state=load(case/name);env=state['Config']['Env']
                    need('SEATA_MYSQL_PASSWORD=['+user+('-rotated' if result.get('credential_rotation') and name=='recovered-container-started.json' else '')+'-password]' in env and not any(v.startswith('SEATA_TCC_WRITER_PASSWORD=') for v in env),'RM process received another role credential')
                    mount=next(m for m in state['Mounts'] if m['Destination']=='/seata-tls')
                    folder=Path(mount['Source']);need(not mount['RW'] and {p.name for p in folder.iterdir()}=={'ca.pem','client.pem','client.key.pem'},'Business process received server TLS private material')
    return dict(totals,permission_probes=permission_checks,permission_denials=denials,credential_refusals=credential_denials,tls_refusals=refusals,full_security_gate=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('evidence',type=Path);parser.add_argument('--partial',action='store_true');args=parser.parse_args()
    print(json.dumps(verify(args.evidence,not args.partial),sort_keys=True))
