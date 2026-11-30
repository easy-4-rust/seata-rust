"""Verify server trust rollover, original-driver peer DER and original TCC recovery."""
import argparse
import base64
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import ssl
from tcc_binding_runtime import ROOT
from verify_tcc_credentials import verify as credentials
from verify_linux_tcc_host import need,UBUNTU
from linux_tcc_certificates import JRE,USERS


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def pem_sha(p):return hashlib.sha256(ssl.PEM_cert_to_DER_cert(p.read_text())).hexdigest()


def material(out,work,commands):
    load=lambda p:json.loads(p.read_bytes());a=load(out/'certificate-jdbc-artifact.json')
    source,binary,driver=(Path(a[n]) for n in ['source','path','driver'])
    need(source.resolve()==(ROOT/'tools/formal-source-junit/XaCertificateJdbcProbe.java').resolve() and sha(source)==a['source_sha256'] and binary.resolve()==(work/'runtime/certificate-probe/XaCertificateJdbcProbe.class').resolve() and {p.name for p in binary.parent.iterdir()}=={'XaCertificateJdbcProbe.class'} and sha(binary)==a['sha256'] and binary.read_bytes()[:4]==b'\xca\xfe\xba\xbe' and int.from_bytes(binary.read_bytes()[6:8],'big')==a['java_class_major']==52,'TCC JDBC observer source/class differs')
    row=load(out/'java-dependencies.json')[1]
    need(str(driver)==row['path'] and driver.name=='mysql-connector-java-8.0.27.jar' and sha(driver)==a['driver_sha256']==row['sha256']==load(out/'original-java.json')['driver_sha256'],'TCC JDBC observer changed original driver')
    command=commands['certificate-jdbc-compile']
    need(command['exit_code']==0 and command['argv'][1:]==['-encoding','UTF-8','--release','8','-cp',str(driver),'-d',str(binary.parent),str(source)],'TCC JDBC observer compile missing')
    for field,name in [('root_a_sha256','ca.der'),('root_b_sha256','other-ca.der'),('server_a_sha256','server.der'),('server_b_sha256','other-server.der')]:need(sha(out/'mysql-certificates'/name)==a[field],'TCC certificate public identity differs')
    need(a['root_a_sha256']!=a['root_b_sha256'] and a['server_a_sha256']!=a['server_b_sha256'],'TCC rollover identities not distinct')
    for name,roots in [('trust.p12',{a['root_a_sha256'],a['root_b_sha256']}),('trust-old.p12',{a['root_a_sha256']})]:
        raw=(out/('certificate-trust-list-'+name+'.stdout')).read_bytes();blocks=re.findall(rb'-----BEGIN CERTIFICATE-----\s*(.*?)\s*-----END CERTIFICATE-----',raw,re.S)
        need(len(blocks)==len(roots) and {hashlib.sha256(base64.b64decode(re.sub(rb'\s+',b'',b))).hexdigest() for b in blocks}==roots,'TCC JDBC old/overlap trust roots differ')
        need(sha(work/'runtime/mysql-tls'/name)==sha(work/'mysql-server-tls'/name),'TCC JDBC mounted trust differs')
    issuer=ssl._ssl._test_decode_cert(str(work/'mysql-server-tls/client.pem'))['issuer']
    need(len(issuer)==len(issuer[0])==1 and issuer[0][0][0]=='commonName' and a['client_issuer']=='/CN='+issuer[0][0][1],'TCC original client issuer differs')
    need((work/'mysql-server-tls/ca-bundle.pem').read_bytes()==(work/'mysql-server-tls/ca.pem').read_bytes()+(work/'mysql-server-tls/other-ca.pem').read_bytes(),'TCC server CA overlap differs')
    return a


def client_material(state,folder,root_sha,work):
    mounts={m['Destination']:m for m in state['Mounts']};need('/seata-tls' in mounts,'TCC database client material missing')
    mount=mounts['/seata-tls'];actual=Path(mount['Source'])
    need(not mount['RW'] and actual.resolve()==folder.resolve() and {p.name for p in actual.iterdir()}=={'ca.pem','client.pem','client.key.pem'},'TCC database client material boundary differs')
    need(pem_sha(actual/'ca.pem')==root_sha and sha(actual/'client.pem')==sha(work/'tcc-client-tls/client.pem') and sha(actual/'client.key.pem')==sha(work/'tcc-client-tls/client.key.pem'),'TCC database client trust generation differs')


def jdbc(out,case,artifact,trust,identity,work,commands,owner):
    load=lambda p:json.loads(p.read_bytes());proof=load(case/('certificate-jdbc-'+trust+'.json'));state=proof['ended'];started=proof['started'];row=proof['result']
    url,=re.findall(r'^\s*url:\s*(jdbc:mysql:[^\r\n]+)',(out/'application.yml').read_text(),re.M)
    expected=url if trust=='overlap' else url.replace('/trust.p12','/trust-old.p12')
    need('sslMode=VERIFY_IDENTITY' in expected and state['Image']==started['Image']==JRE and state['Id']==started['Id'] and state['Config']==started['Config'] and state['Mounts']==started['Mounts'] and state['Config']['Labels']['seata.tcc.linux.owner']==owner and not state['State']['Running'] and state['State']['ExitCode']==(0 if trust=='overlap' else 2) and state['Config']['User']=='65532:65532' and state['HostConfig']['ReadonlyRootfs'] is True and state['HostConfig']['CapDrop']==['ALL'] and 'no-new-privileges' in state['HostConfig']['SecurityOpt'] and state['State']['StartedAt']==started['State']['StartedAt'] and not state['State']['StartedAt'].startswith('0001-') and datetime.fromisoformat(state['State']['StartedAt'])<datetime.fromisoformat(state['State']['FinishedAt']) and state['Config']['Entrypoint']==['java'] and state['Config']['Cmd']==['-cp','/probe:/mysql-driver.jar','XaCertificateJdbcProbe',expected,'root','seata-mysql-fixture-only'],'TCC fresh JDBC process differs')
    mounts={m['Destination']:m for m in state['Mounts']};need(set(mounts)=={'/probe','/mysql-driver.jar','/runtime/mysql-tls'} and all(not m['RW'] for m in mounts.values()) and Path(mounts['/probe']['Source']).resolve()==Path(artifact['path']).parent.resolve() and Path(mounts['/mysql-driver.jar']['Source']).resolve()==Path(artifact['driver']).resolve() and Path(mounts['/runtime/mysql-tls']['Source']).resolve()==(work/'runtime/mysql-tls').resolve() and {p.name for p in (work/'runtime/mysql-tls').iterdir()}=={'ca.pem','trust.p12','trust-old.p12'},'TCC JDBC observer received unexpected artifacts/private material')
    label=case.name+'-certificate-jdbc-logs-'+trust
    need(load(out/(label+'.stdout'))==row and (out/(label+'.stderr')).read_bytes()==b'' and commands[case.name+'-certificate-jdbc-wait-'+trust]['exit_code']==0,'TCC JDBC raw observation differs')
    if trust=='overlap':need(row['status']=='accepted' and row['server_sha256']==artifact['server_b_sha256'] and row['tls']=='TLSv1.3' and row['cipher'] in {'TLS_AES_128_GCM_SHA256','TLS_AES_256_GCM_SHA384','TLS_CHACHA20_POLY1305_SHA256'} and row['server_uuid']==identity and row['database']=='admission' and row['account'].startswith('root@') and '8.0.27' in row['driver'],'TCC JDBC did not observe actual B server identity')
    else:need(row['status']=='refused' and row['tls_error'] is True and row['sqlstate'].startswith('08'),'TCC old JDBC trust not refused by TLS')


def refused(out,case,version,work,commands,artifact):
    load=lambda p:json.loads(p.read_bytes());proof=load(case/'certificate-refusal.json');started=proof['started'];ended=proof['ended']
    need(proof['error']==dict(schema_version=1,event='error',stage='database_connect',exit_code=1,client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False) and proof['tc_contacted'] is False,'Old-trust TCC host crossed database startup boundary')
    name=started['Name'].lstrip('/');start=commands['start-'+name]
    need(started['Image']==ended['Image']==UBUNTU and started['Id']==ended['Id'] and started['Config']==ended['Config'] and started['Mounts']==ended['Mounts'] and not ended['State']['Running'] and ended['State']['ExitCode']==0 and started['State']['StartedAt']==ended['State']['StartedAt'] and not ended['State']['StartedAt'].startswith('0001-') and datetime.fromisoformat(ended['State']['StartedAt'])<datetime.fromisoformat(ended['State']['FinishedAt']) and start['exit_code']==0 and start['argv']==['docker','start',name],'Actual old-trust TCC startup test did not execute')
    need(started['Config']['Cmd']==['/artifacts/actor-'+version,'--ignored','--exact','tcc_database_tls_refusal_precedes_tc_and_journal','--nocapture'] and 'SEATA_MYSQL_PASSWORD=[tcc_rm_two-rotated-password]' in started['Config']['Env'] and b'test result: ok. 1 passed;' in (out/(case.name+'-certificate-refusal-actor-result.stdout')).read_bytes(),'Old-trust TCC proof used another actor or credential')
    mounts={m['Destination']:m for m in started['Mounts']};need(set(mounts)=={'/artifacts','/seata-owned-runtime','/seata-pending/host.log','/seata-tls','/seata-tc-tls'} and not mounts['/seata-pending/host.log']['RW'] and Path(mounts['/seata-pending/host.log']['Source']).resolve()==(work/case.name/'host.log').resolve(),'Old-trust TCC host replaced original Pending or mounted private material')
    client_material(started,work/'tcc-client-tls',artifact['root_a_sha256'],work)
    host=load(case/'host.json');host['journal']['path']='/seata-pending/host.log'
    need(load(case/'certificate-refusal-host.json')==host and load(case/'certificate-refusal-client.json')==load(case/'client.json'),'Old-trust TCC host changed original recovery configuration')
    pending=(case/'pending-journal.bin').read_bytes();need(pending==(case/'certificate-pending-after-refusal.bin').read_bytes() and hashlib.sha256(pending).hexdigest()==proof['pending_sha256'],'Old-trust TCC attempt changed original Pending')
    for kind in ['business','fence','context','tc']:
        prefix=case.name+'-credential-certificate-';before=out/(prefix+'before-refusal-'+kind+'.stdout');after=out/(prefix+'after-refusal-'+kind+'.stdout')
        need(before.read_bytes()==after.read_bytes() and sha(before)==proof['physical_sha256'][kind],'Old-trust TCC attempt changed original physical state')
    before=load(case/'certificate-tc-before.json');after=load(case/'certificate-tc-after.json');all_events=load(case/'proxy-events.json')
    need(before==after[:len(before)] and after==all_events[:len(after)] and {r['connection'] for r in before if 'connection' in r}=={r['connection'] for r in after if 'connection' in r},'Old-trust TCC attempt contacted TC')


def verify(out,full=True):
    totals=credentials(out,full);load=lambda p:json.loads(p.read_bytes());result=load(out/'result.json')
    need(result.get('certificate_rotation') is True,'TCC server certificate rotation scope differs')
    work=Path(load(out/'artifacts.json')['actor-'+result['versions'][0]]['path']).parent.parent
    commands={r['label']:r for r in load(out/'commands.json')};a=material(out,work,commands);database=load(out/'mysql-started.json');db=database['Name'].lstrip('/');owner=database['Config']['Labels']['seata.tcc.linux.owner']
    need(re.fullmatch(r'\d{8}_\d{6}_[a-f0-9]{8}',owner) is not None and work.name=='linux-tcc-dynamic-'+owner and db=='tcc-linux-db-'+owner.replace('_','-'),'TCC certificate original owner/workspace differs')
    root_argv=['docker','exec','-e','MYSQL_PWD=seata-mysql-fixture-only',db,'mysql','-h127.0.0.1','-uroot','-r','-N','-B','admission','-e']
    matrix={('failed-reload','ca.pem'):True,('failed-reload','other-ca.pem'):False,('switched','ca.pem'):False,('switched','other-ca.pem'):True,('switched','ca-bundle.pem'):True,('switched-client-b','other-ca.pem'):False,('restored','ca.pem'):True,('restored','other-ca.pem'):False}
    takeovers=probes=refusals=0
    for version in result['versions']:
        for direction in result['directions']:
            for mode in result['modes']:
                case=out/('-'.join([version,direction,mode]));label=case.name
                for filename in ['producer-started.json','host-container-started.json']:client_material(load(case/filename),work/'tcc-client-tls',a['root_a_sha256'],work)
                if mode!='recover':
                    need(not list(case.glob('certificate-*')),'Normal regression unexpectedly changed server identity');continue
                client_material(load(case/'recovered-container-started.json'),work/'tcc-client-tls-b',a['root_b_sha256'],work)
                identity={bytes.fromhex(line.split('\t')[4]).decode() for line in (out/(label+'-credential-certificate-before-refusal-fence.stdout')).read_text().splitlines()};need(len(identity)==1,'TCC certificate physical identity differs');identity=next(iter(identity))
                rows=load(case/'certificate-auth-probes.json');need(len(rows)==8 and len({(r['stage'],r['ca']) for r in rows})==8 and {(r['stage'],r['ca']) for r in rows}==set(matrix),'TCC fresh certificate matrix differs')
                for row in rows:
                    accepted=matrix[row['stage'],row['ca']];client='other-client' if row['stage']=='switched-client-b' else 'client';name=label+'-certificate-'+row['stage']+'-'+row['ca'].removesuffix('.pem');record=commands[name]
                    expected=['docker','exec','-e','MYSQL_PWD=[tcc_rm_two-rotated-password]',db,'mysql','--ssl-mode=VERIFY_IDENTITY','--ssl-ca=/seata-tls/'+row['ca'],'--ssl-cert=/seata-tls/'+client+'.pem','--ssl-key=/seata-tls/'+client+'.key.pem','-h127.0.0.1','-utcc_rm_two','-r','-N','-B','admission','-e',"SELECT CURRENT_USER(),@@server_uuid,DATABASE(); SHOW SESSION STATUS LIKE 'Ssl_version'"]
                    need(row['label']==name and row['accepted'] is accepted and row['client']==client and row['exit_code']==record['exit_code'] and record['argv']==expected,'TCC certificate fresh connection input differs')
                    stdout=(out/(name+'.stdout')).read_bytes();stderr=(out/(name+'.stderr')).read_bytes()
                    if accepted:need(row['exit_code']==0 and not stderr and stdout.decode().splitlines()==['tcc_rm_two@%\t'+identity+'\tadmission','Ssl_version\tTLSv1.3'],'TCC fresh server trust identity differs')
                    else:need(row['exit_code']!=0 and not stdout and re.search(rb'ERROR 1045\b' if client=='other-client' else rb'ERROR 2026\b',stderr) is not None,'TCC unapproved client issuer admitted' if client=='other-client' else 'TCC untrusted server identity admitted')
                    probes+=1;refusals+=not accepted
                failed=load(case/'certificate-failed-reload.json');record=commands[label+'-certificate-failed-reload']
                bad="SET GLOBAL ssl_ca='/seata-tls/ca-bundle.pem'; SET GLOBAL ssl_cert='/seata-tls/other-server.pem'; SET GLOBAL ssl_key='/seata-tls/server.key.pem'; ALTER INSTANCE RELOAD TLS"
                need(failed==dict(exit_code=record['exit_code'],statement=bad) and record['argv']==root_argv+[bad] and record['exit_code']!=0 and b'ERROR 3888 (HY000)' in (out/(label+'-certificate-failed-reload.stderr')).read_bytes() and b'Unable to get private key' in (out/(label+'-certificate-failed-reload.stderr')).read_bytes(),'TCC bad-key reload rollback not proved')
                for suffix,ca,cert,key in [('reload-b','ca-bundle.pem','other-server.pem','other-server.key.pem'),('restore-a','ca.pem','server.pem','server.key.pem')]:
                    record=commands[label+'-certificate-'+suffix];need(record['exit_code']==0 and record['argv']==root_argv+["SET GLOBAL ssl_ca='/seata-tls/"+ca+"'; SET GLOBAL ssl_cert='/seata-tls/"+cert+"'; SET GLOBAL ssl_key='/seata-tls/"+key+"'; ALTER INSTANCE RELOAD TLS"],'TCC server reload/restore statement differs')
                for user in USERS:
                    for prefix,requirement in [('pin-issuer-',"ISSUER '"+a['client_issuer']+"'"),('unpin-issuer-','X509')]:
                        record=commands[label+'-certificate-'+prefix+user];need(record['exit_code']==0 and record['argv']==root_argv+["ALTER USER '"+user+"'@'%' REQUIRE "+requirement],'TCC original client authorization changed')
                policy=(out/(label+'-certificate-client-policy.stdout')).read_text().splitlines();need(policy==[user+'\tSPECIFIED\t'+a['client_issuer'] for user in sorted(USERS)],'TCC old client issuer not pinned')
                for trust in ['old','overlap']:jdbc(out,case,a,trust,identity,work,commands,owner)
                refused(out,case,version,work,commands,a)
                need(load(case/'certificate-restored.json')==dict(server_a_restored=True,original_account_requirements_restored=True,client_issuer_enforced=True,tls_required=True) and (out/(label+'-certificate-tls-policy.stdout')).read_bytes().strip()==b'1\tTLSv1.3\t/seata-tls/ca.pem','TCC original server TLS context not restored')
                takeovers+=1
    return dict(totals,server_root_takeovers=takeovers,failed_reload_rollbacks=takeovers,certificate_auth_probes=probes,certificate_auth_refusals=refusals,new_client_issuer_refusals=takeovers,original_jdbc_probes=takeovers*2,jdbc_tls_refusals=takeovers,old_trust_host_refusals=takeovers)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('evidence',type=Path);parser.add_argument('--partial',action='store_true');args=parser.parse_args();print(json.dumps(verify(args.evidence,not args.partial),sort_keys=True))
