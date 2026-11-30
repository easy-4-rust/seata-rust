"""Join actual XA host/database identity policy, TLS sessions, refusals and cleanup."""
import argparse
from pathlib import Path
import ssl
from validate_linux_xa_original_tc import load, need, sha, verify
from validate_linux_xa_environment import environment, normalized
from validate_xa_binding_retirement import retirement


def database_tls(out):
    result=load(out/'result.json');work=Path(result['work'])
    need(result.get('database_tls') is True and result['normal_host'] and result['tls_refusal_containers']==10,'XA database TLS scope differs')
    source=load(out/'source-inputs.json')
    need(all(name in source for name in ['tools/formal-source-junit/linux_xa_database_tls.py','tools/formal-source-junit/validate_linux_xa_database_tls.py','docs/phase-4/mysql-rm-host-xa-database-tls-contract.md']),'XA TLS source inputs missing')
    need((out/'mysql-tls-policy.stdout').read_bytes().splitlines()==[b'1\tTLSv1.3',b'host_tls_one\tX509',b'host_tls_two\tX509'],'XA server TLS/account policy differs')
    db=load(out/'mysql-started.json');mount=next(row for row in db['Mounts'] if row['Destination']=='/seata-tls')
    need(not mount['RW'] and normalized(mount['Source'])==normalized(work/'runtime/mysql-tls'),'XA database certificate mount differs')
    need(all(option in db['Config']['Cmd'] for option in ['--require-secure-transport=ON','--tls-version=TLSv1.3','--ssl-ca=/seata-tls/ca.pem','--ssl-cert=/seata-tls/server.pem','--ssl-key=/seata-tls/server.key.pem']),'XA database TLS runtime options differ')
    for cert in (out/'mysql-certificates').iterdir():
        need('.key.' not in cert.name and cert.read_bytes()==(work/'runtime/mysql-tls'/cert.name).read_bytes(),'XA public certificate origin differs')
        pem=work/'runtime/mysql-tls'/cert.with_suffix('.pem').name
        need(ssl.PEM_cert_to_DER_cert(pem.read_text())==cert.read_bytes(),'XA mounted PEM differs from retained certificate')
    need(not any('.key.' in p.name or p.suffix=='.p12' for p in out.rglob('*') if p.is_file()),'XA evidence retained private material')
    config=(out/'application.yml').read_text()
    need('sslMode=VERIFY_IDENTITY' in config and 'file:/runtime/mysql-tls/trust.p12' in config and 'useSSL=false' not in config,'Original TC JDBC identity policy differs')
    for version in ['1.99','1.85']:
        for mode in ['normal','recover']:
            for direction in ['commit','rollback']:
                label=version+'-'+(mode+'-' if mode!='normal' else '')+direction;case=out/label
                rows=[row.split('\t') for row in (out/(label+'-host-tls-sessions.stdout')).read_text().splitlines()]
                users={'host_tls_one','host_tls_two'} if mode=='recover' else {'host_tls_one'}
                need(rows and {row[1] for row in rows}==users and len({row[0] for row in rows})==len(rows)
                     and all(len(row)==4 and int(row[0])>0 and row[2]=='TLSv1.3' and row[3] not in ['', 'NULL'] for row in rows),'Actual XA host TLS sessions differ')
                need((out/(label+'-host-tls-closed.stdout')).read_bytes()==b'','XA host TLS sessions leaked')
                for index in range(1,3 if mode=='recover' else 2):
                    settings=load(case/f'host-{index}-configuration.json');state=load(case/f'host-{index}-started.json')
                    need(settings['transaction_mode']=='xa' and settings['database']['user']==('host_tls_one' if index==1 else 'host_tls_two')
                         and settings['database']['tls']==dict(mode='verify_identity',ca_pem='/seata-tls/other-ca.pem' if result.get('database_certificates') and index==2 else '/seata-tls/ca.pem',client_certificate_pem='/seata-tls/client.pem',client_private_key_pem='/seata-tls/client.key.pem'),'Actual XA host database TLS configuration differs')
                    mount=next(row for row in state['Mounts'] if row['Destination']=='/seata-tls')
                    need(not mount['RW'] and normalized(mount['Source'])==normalized(work/'runtime/mysql-tls'),'XA host certificate mount differs')
                state=load(case/'client-started.json')
                need('SEATA_JAVA_MYSQL_TLS=/seata-tls' in state['Config']['Env'] and any(row['Destination']=='/seata-tls' and not row['RW'] for row in state['Mounts']),'XA producer TLS selection differs')
        for scenario in ['wrong_root','wrong_san','missing_client','wrong_client','wrong_password']:
            label=version+'-tls-'+scenario;folder=out/'tls-refusals'/label
            proof=load(folder/'result.json');state=load(folder/'host-ended.json');settings=load(folder/'host.json')
            need(proof['version']==version and proof['scenario']==scenario and proof['tc_contacted'] is False and proof['journal_exists'] is False,'XA TLS refusal side effects differ')
            need(settings['transaction_mode']=='xa' and settings['database']['tls']['mode']=='verify_identity','XA TLS refusal selected wrong resource mode')
            expected=dict(schema_version=1,event='error',stage='database_connect',exit_code=1,client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False)
            need(proof['error']==expected and load(out/(label+'-logs.stderr'))==expected and (out/(label+'-logs.stdout')).read_bytes()==b'','XA TLS refusal diagnostic differs')
            need(not state['State']['Running'] and state['State']['ExitCode']==1 and state['Config']['Labels']['seata.xa-linux.owner']==result['owner']
                 and state['Config']['Cmd'][0]=='/artifacts/host-'+version and state['Config']['User']=='65532:65532','Actual XA TLS refusal process differs')
            actual=work/'tls-refusals'/label
            need(not (actual/'journal/branches.log').exists() and all((actual/file).read_bytes()==(folder/file).read_bytes() for file in ['client.json','host.json']),'XA TLS refusal actual files differ')
            tls=settings['database']['tls']
            if scenario=='wrong_root':need(tls['ca_pem']=='/seata-tls/other-ca.pem','Wrong CA refusal input differs')
            if scenario=='missing_client':need('client_certificate_pem' not in tls and 'client_private_key_pem' not in tls,'Missing identity refusal input differs')
            if scenario=='wrong_client':need(tls['client_certificate_pem']=='/seata-tls/other-client.pem' and tls['client_private_key_pem']=='/seata-tls/other-client.key.pem','Wrong client refusal input differs')
            if scenario=='wrong_password':need('SEATA_HOST_PASSWORD=wrong-host-fixture-password' in state['Config']['Env'],'Wrong password refusal input differs')
            if scenario=='wrong_san':
                commands=load(out/'commands.json')
                for suffix,cert in [('install','wrong-san'),('restore','server')]:
                    need(any(row['label']==label+'-'+suffix and f"ssl_cert='/seata-tls/{cert}.pem'" in row['argv'][-1] and 'ALTER INSTANCE RELOAD TLS' in row['argv'][-1] for row in commands),'Wrong SAN runtime reload missing')
    return dict(status='verified',globals=8,refusals=10,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);args=parser.parse_args()
    verify(args.packet);environment(args.packet);retirement(args.packet);print(database_tls(args.packet))
