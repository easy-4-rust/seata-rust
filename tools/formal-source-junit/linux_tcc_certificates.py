"""Change only owned database server identity while preserving original TCC Pending."""
import hashlib
import json
from pathlib import Path
import re
import shutil
from linux_xa_certificate_material import prepare as prepare_material

JRE='sha256:541b08fc7f494edf14e436ff6bfb55767e4a115c87bfc547b8c5de957b58737f'
USERS=['tcc_rm_one','tcc_rm_two','tcc_tls_writer']


def prepare(root,work,out,security,driver,jar,command,prior,save):
    save(out/'java-dependencies.json',[dict(path=str(jar),sha256=hashlib.sha256(jar.read_bytes()).hexdigest()),driver])
    prepare_material(root,work,out,security,command,prior,save)
    for name in ['trust.p12','trust-old.p12']:shutil.copyfile(security.material/name,work/'runtime/mysql-tls'/name)
    folder=security.renewed_client_material;folder.mkdir()
    for target,source in [('ca.pem','other-ca.pem'),('client.pem','client.pem'),('client.key.pem','client.key.pem')]:shutil.copyfile(security.material/source,folder/target)


def jdbc_url(document,trust):
    if trust not in ['old','overlap']:raise ValueError('Unknown JDBC trust profile')
    matches=re.findall(r'^\s*url:\s*(jdbc:mysql:[^\r\n]+)',document,re.M)
    if len(matches)!=1 or 'sslMode=VERIFY_IDENTITY' not in matches[0] or matches[0].count('/trust.p12')!=1:
        raise ValueError('Ambiguous or non-verifying JDBC URL')
    return matches[0] if trust=='overlap' else matches[0].replace('/trust.p12','/trust-old.p12')


class TccCertificates:
    def __init__(self,credentials):
        self.c=credentials;self.security=credentials.security;self.probes=[]
        self.artifact=json.loads((self.security.out/'certificate-jdbc-artifact.json').read_bytes())

    def sql(self,suffix,statement):return self.security.sql(self.c.label+'-certificate-'+suffix,statement)

    def probe(self,stage,ca,accepted,client='client'):
        c=self.c;argv=self.security.probe_argv('tcc_rm_two')
        argv[argv.index('-e')+1]='MYSQL_PWD='+self.security.active_passwords['tcc_rm_two']
        for prefix,value in [('--ssl-ca=',ca),('--ssl-cert=',client+'.pem'),('--ssl-key=',client+'.key.pem')]:
            index=next(i for i,arg in enumerate(argv) if arg.startswith(prefix));argv[index]=prefix+'/seata-tls/'+value
        label=c.label+'-certificate-'+stage+'-'+ca.removesuffix('.pem')
        result=c.run(label,argv+["SELECT CURRENT_USER(),@@server_uuid,DATABASE(); SHOW SESSION STATUS LIKE 'Ssl_version'"],expected=None)
        if accepted:
            rows=result.stdout.decode().splitlines();assert result.returncode==0 and not result.stderr and len(rows)==2
            assert rows[0].split('\t')[0]=='tcc_rm_two@%' and rows[0].split('\t')[2]=='admission' and rows[1]=='Ssl_version\tTLSv1.3'
        else:assert result.returncode!=0 and not result.stdout and re.search(rb'ERROR 1045\b' if client=='other-client' else rb'ERROR 2026\b',result.stderr)
        self.probes.append(dict(stage=stage,ca=ca,client=client,accepted=accepted,label=label,exit_code=result.returncode))
        c.save(c.out/'certificate-auth-probes.json',self.probes)

    def rotate(self):
        c=self.c
        bad="SET GLOBAL ssl_ca='/seata-tls/ca-bundle.pem'; SET GLOBAL ssl_cert='/seata-tls/other-server.pem'; SET GLOBAL ssl_key='/seata-tls/server.key.pem'; ALTER INSTANCE RELOAD TLS"
        argv=['docker','exec','-e','MYSQL_PWD='+self.security.prior.PASSWORD,self.security.db,'mysql','-h127.0.0.1','-uroot','-r','-N','-B','admission','-e',bad]
        failed=c.run(c.label+'-certificate-failed-reload',argv,expected=None)
        assert failed.returncode!=0 and b'ERROR ' in failed.stderr
        c.save(c.out/'certificate-failed-reload.json',dict(exit_code=failed.returncode,statement=bad))
        self.probe('failed-reload','ca.pem',True);self.probe('failed-reload','other-ca.pem',False)
        for user in USERS:self.sql('pin-issuer-'+user,"ALTER USER '"+user+"'@'%' REQUIRE ISSUER '"+self.artifact['client_issuer']+"'")
        self.sql('client-policy',"SELECT User,ssl_type,CAST(x509_issuer AS CHAR) FROM mysql.user WHERE User IN ('tcc_rm_one','tcc_rm_two','tcc_tls_writer') ORDER BY User")
        self.sql('reload-b',"SET GLOBAL ssl_ca='/seata-tls/ca-bundle.pem'; SET GLOBAL ssl_cert='/seata-tls/other-server.pem'; SET GLOBAL ssl_key='/seata-tls/other-server.key.pem'; ALTER INSTANCE RELOAD TLS")
        self.probe('switched','ca.pem',False);self.probe('switched','other-ca.pem',True);self.probe('switched','ca-bundle.pem',True)
        self.probe('switched-client-b','other-ca.pem',False,'other-client')
        self.jdbc('old',False);self.jdbc('overlap',True)
        self.refused_host()

    def jdbc(self,trust,accepted):
        c=self.c;o=c.tls.owner;a=self.artifact
        url=jdbc_url((self.security.out/'application.yml').read_text(),trust)
        name='tcc-certificate-jdbc-'+c.label+'-'+trust+'-'+self.security.token[-8:]
        started=o.create(name,JRE,['--network','container:'+self.security.db,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532','--tmpfs','/tmp:rw,noexec,nosuid,size=16m',
            '--mount',f'type=bind,source={Path(a["path"]).parent},target=/probe,readonly','--mount',f'type=bind,source={a["driver"]},target=/mysql-driver.jar,readonly',
            '--mount',f'type=bind,source={self.security.work/"runtime/mysql-tls"},target=/runtime/mysql-tls,readonly','--entrypoint','java'],
            ['-cp','/probe:/mysql-driver.jar','XaCertificateJdbcProbe',url,'root',self.security.prior.PASSWORD])
        waited=c.run(c.label+'-certificate-jdbc-wait-'+trust,['docker','wait',name],timeout=25)
        assert waited.stdout.strip()==(b'0' if accepted else b'2')
        ended=o.inspect(name);logs=c.run(c.label+'-certificate-jdbc-logs-'+trust,['docker','logs',name]);assert not logs.stderr
        proof=json.loads(logs.stdout)
        if accepted:
            assert proof['status']=='accepted' and proof['tls']=='TLSv1.3' and proof['server_sha256']==a['server_b_sha256'] and proof['database']=='admission' and proof['account'].startswith('root@') and '8.0.27' in proof['driver']
        else:assert proof['status']=='refused' and proof['tls_error'] and proof['sqlstate'].startswith('08')
        c.save(c.out/('certificate-jdbc-'+trust+'.json'),dict(started=started,ended=ended,result=proof))

    def refused_host(self):
        c=self.c;before=c.physical('certificate-before-refusal');events=c.tls.events();c.save(c.out/'certificate-tc-before.json',events)
        folder=c.case/'certificate-refusal';folder.mkdir()
        host=json.loads((c.case/'host.json').read_bytes());host['database']['user']='tcc_rm_two';host['journal']['path']='/seata-pending/host.log'
        for name,value in [('host.json',host),('client.json',json.loads((c.case/'client.json').read_bytes()))]:c.save(folder/name,value);c.save(c.out/('certificate-refusal-'+name),value)
        extra=dict(SEATA_TCC_HOST_OUT='/seata-owned-runtime',SEATA_MYSQL_PASSWORD=self.security.active_passwords['tcc_rm_two'],SEATA_TCC_HOST_TOKEN='normal-tcc-host-token-12345678901234567890',SEATA_TCC_TC_MTLS='1',SEATA_TCC_CERTIFICATE_REFUSAL='1')
        name='tcc-certificate-refusal-'+c.label+'-'+self.security.token[-8:]
        started=c.actor(name,'actor-'+c.version,folder,extra,'tcc_database_tls_refusal_precedes_tc_and_journal');ended=c.stop(name)
        logs=c.run(c.label+'-certificate-refusal-actor-result',['docker','logs',name]);assert b'test result: ok. 1 passed;' in logs.stdout
        error=json.loads((folder/'tls-refusal.json').read_bytes());assert error==dict(schema_version=1,event='error',stage='database_connect',exit_code=1,client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False)
        after_events=c.tls.events();c.save(c.out/'certificate-tc-after.json',after_events)
        assert {r['connection'] for r in events if r['event']=='connected'}=={r['connection'] for r in after_events if r['event']=='connected'}
        assert before==c.physical('certificate-after-refusal') and (c.case/'host.log').read_bytes()==c.before
        (c.out/'certificate-pending-after-refusal.bin').write_bytes(c.before)
        c.save(c.out/'certificate-refusal.json',dict(started=started,ended=ended,error=error,tc_contacted=False,pending_sha256=hashlib.sha256(c.before).hexdigest(),physical_sha256={key:hashlib.sha256(raw).hexdigest() for key,raw in before.items()}))

    def restore(self):
        self.sql('restore-a',"SET GLOBAL ssl_ca='/seata-tls/ca.pem'; SET GLOBAL ssl_cert='/seata-tls/server.pem'; SET GLOBAL ssl_key='/seata-tls/server.key.pem'; ALTER INSTANCE RELOAD TLS")
        for user in USERS:self.sql('unpin-issuer-'+user,"ALTER USER '"+user+"'@'%' REQUIRE X509")
        self.probe('restored','ca.pem',True);self.probe('restored','other-ca.pem',False)
        assert self.sql('tls-policy','SELECT @@require_secure_transport,@@tls_version,@@ssl_ca').strip()==b'1\tTLSv1.3\t/seata-tls/ca.pem'
        self.c.save(self.c.out/'certificate-restored.json',dict(server_a_restored=True,original_account_requirements_restored=True,client_issuer_enforced=True,tls_required=True))
