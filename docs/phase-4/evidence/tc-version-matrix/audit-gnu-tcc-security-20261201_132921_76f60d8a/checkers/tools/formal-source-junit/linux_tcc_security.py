"""Actual TCC database identities, narrowed grants and TLS startup refusals."""
import json
import hashlib
import secrets
import re
import shutil
import socket
import time
from linux_rm_host_mysql_tls import LinuxMySqlTls
from tcc_security_grants import TccSecurityGrants


class LinuxTccSecurity(LinuxMySqlTls):
    def __init__(self,root,work,out,command,prior,token,ubuntu,save):
        super().__init__(root,work,out,lambda label,argv,**kw:command(label,argv,**kw).stdout,prior,token,ubuntu)
        self.run,self.save=command,save
        # 服务端密钥在 TC runtime 与业务进程的挂载范围之外。
        self.material=work/'mysql-server-tls'
        self.client_material=work/'tcc-client-tls';self.renewed_client_material=work/'tcc-client-tls-b';self.refusal_material=work/'tcc-refusal-tls'
        self.passwords={user:secrets.token_hex(24) for user in [*TccSecurityGrants.USERS,'tcc_tc']}
        self.active_passwords=self.passwords.copy();self.rotated_secrets={}
        self.save(out/'credential-bindings.json',dict(identities={user:hashlib.sha256(value.encode()).hexdigest() for user,value in self.passwords.items()},evidence_redacted=True))

    def remember_rotated_password(self,user,password):
        if user not in ['tcc_rm_one','tcc_rm_two'] or not re.fullmatch('[a-f0-9]{48}',password) or password in self.passwords.values() or password in self.rotated_secrets:
            raise ValueError('Invalid or reused rotated role credential')
        self.rotated_secrets[password]='['+user+'-rotated-password]'

    def redact(self,text):
        for user,password in self.passwords.items():text=text.replace(password,'['+user+'-password]')
        for password,label in self.rotated_secrets.items():text=text.replace(password,label)
        return text

    def redact_bytes(self,raw):
        for user,password in self.passwords.items():raw=raw.replace(password.encode(),('['+user+'-password]').encode())
        for password,label in self.rotated_secrets.items():raw=raw.replace(password.encode(),label.encode())
        return raw

    def prepare(self):
        super().prepare()
        for folder,names in [(self.client_material,['ca.pem','client.pem','client.key.pem']),
                             (self.refusal_material,['ca.pem','client.pem','client.key.pem','other-ca.pem','other-client.pem','other-client.key.pem'])]:
            folder.mkdir()
            for name in names:shutil.copyfile(self.material/name,folder/name)
        trust=self.work/'runtime/mysql-tls';trust.mkdir()
        for name in ['ca.pem','trust.p12']:shutil.copyfile(self.material/name,trust/name)

    def client_options(self,refusal=False,renewed=False):
        if refusal and renewed:raise ValueError('Renewed trust cannot receive refusal credentials')
        folder=self.refusal_material if refusal else self.renewed_client_material if renewed else self.client_material
        return ['--mount',f'type=bind,source={folder},target=/seata-tls,readonly','-e','SEATA_JAVA_MYSQL_TLS=/seata-tls']

    def host_settings(self):
        return dict(mode='verify_identity',ca_pem='/seata-tls/ca.pem',client_certificate_pem='/seata-tls/client.pem',client_private_key_pem='/seata-tls/client.key.pem')

    def configure_global(self,sql,db):
        self.sql,self.db=sql,db
        parts=["CREATE TABLE host_tls_sessions(id BIGINT UNSIGNED PRIMARY KEY,account VARCHAR(64),tls VARCHAR(32),cipher VARCHAR(128)) ENGINE=InnoDB",
               "CREATE PROCEDURE host_tls_observe() SQL SECURITY DEFINER INSERT INTO host_tls_sessions SELECT CONNECTION_ID(),SUBSTRING_INDEX(USER(),'@',1),(SELECT VARIABLE_VALUE FROM performance_schema.session_status WHERE VARIABLE_NAME='Ssl_version'),(SELECT VARIABLE_VALUE FROM performance_schema.session_status WHERE VARIABLE_NAME='Ssl_cipher')",
               "CREATE TABLE tcc_security_hidden(id INT) ENGINE=InnoDB",
               "CREATE USER 'tcc_metadata'@'%' IDENTIFIED BY '"+self.prior.PASSWORD+"' ACCOUNT LOCK",
               "CREATE USER 'tcc_tc'@'%' IDENTIFIED BY '"+self.passwords['tcc_tc']+"' REQUIRE SSL"]
        for user in TccSecurityGrants.USERS:parts.append("CREATE USER '"+user+"'@'%' IDENTIFIED BY '"+self.passwords[user]+"' REQUIRE X509")
        for table in ['global_table','branch_table','lock_table','distributed_lock','vgroup_table']:parts.append("GRANT SELECT,INSERT,UPDATE,DELETE ON admission."+table+" TO 'tcc_tc'@'%'")
        parts += ["GRANT EXECUTE ON PROCEDURE admission.host_tls_observe TO 'tcc_tc'@'%'","SET GLOBAL init_connect='CALL admission.host_tls_observe()'"]
        sql('tcc-security-accounts',';'.join(parts))
        sql('tcc-security-server-policy',"SELECT @@require_secure_transport,@@tls_version; SELECT User,Host,ssl_type,account_locked FROM mysql.user WHERE User IN ('tcc_tc','tcc_metadata','tcc_tls_writer','tcc_rm_one','tcc_rm_two') ORDER BY User; SHOW CREATE PROCEDURE host_tls_observe")
        self.grants=TccSecurityGrants(self.root,self.out,sql,self.run,self.probe_argv,self.prior.PASSWORD,self.save,db)

    def probe_argv(self,user):
        return ['docker','exec','-e','MYSQL_PWD='+self.passwords.get(user,self.prior.PASSWORD),self.db,'mysql','--ssl-mode=VERIFY_IDENTITY','--ssl-ca=/seata-tls/ca.pem','--ssl-cert=/seata-tls/client.pem','--ssl-key=/seata-tls/client.key.pem','-h127.0.0.1','-u'+user,'-r','-N','-B','admission','-e']

    def configure_case(self,version,label,evidence):
        self.grants.configure(version)
        high=int(self.sql(label+'-role-session-start','SELECT COALESCE(MAX(id),0) FROM host_tls_sessions').decode().strip())
        self.save(evidence/'role-session-start.json',dict(after_connection_id=high))

    def sessions(self,label,evidence,recovered):
        start=json.loads((evidence/'role-session-start.json').read_bytes())['after_connection_id']
        raw=self.sql(label+'-role-tls-sessions',"SELECT id,account,tls,cipher FROM host_tls_sessions WHERE id>"+str(start)+" AND account IN ('tcc_tls_writer','tcc_rm_one','tcc_rm_two') ORDER BY id")
        rows=[line.split('\t') for line in raw.decode().splitlines()]
        expected={'tcc_tls_writer','tcc_rm_one'}|({'tcc_rm_two'} if recovered else set())
        if {row[1] for row in rows}!=expected or not all(int(row[0])>start and row[2]=='TLSv1.3' and row[3] not in ['', 'NULL'] for row in rows):raise ValueError('Actual TCC principal/TLS observations differ')
        query="SELECT PROCESSLIST_ID,PROCESSLIST_USER FROM performance_schema.threads WHERE PROCESSLIST_USER IN ('tcc_tls_writer','tcc_rm_one','tcc_rm_two') ORDER BY PROCESSLIST_ID"
        deadline=time.monotonic()+10
        while self.sql(label+'-role-active-'+str(time.monotonic_ns()),query):
            if time.monotonic()>deadline:raise RuntimeError('Owned TCC TLS sessions remain')
            time.sleep(.1)
        self.sql(label+'-role-sessions-closed',query)
        self.sql(label+'-tc-tls-sessions',"SELECT id,account,tls,cipher FROM host_tls_sessions WHERE account='tcc_tc' ORDER BY id")

    def refusals(self,version,host_ip,actor,stop_result):
        for scenario in ['wrong_root','wrong_san','missing_client','wrong_client','wrong_password']:
            label=version+'-tls-'+scenario
            folder=self.work/'tls-refusals'/label;folder.mkdir(parents=True)
            evidence=self.out/'tls-refusals'/label;evidence.mkdir(parents=True)
            client=json.loads((self.root/'crates/seata_client/tests/data/client_config.json').read_bytes());client.update(roles='rm',startup_timeout_ms=3000)
            settings=dict(schema_version=1,transaction_mode='tcc',database=dict(host='127.0.0.1',port=3306,user='tcc_rm_one',password_env='SEATA_MYSQL_PASSWORD',database='admission',maximum_connections=4,acquire_timeout_ms=2000,operation_timeout_ms=5000,no_auto_value_on_zero=False,tls=self.host_settings()),journal=dict(path='/seata-owned-runtime/host.log',max_branches=16,max_file_bytes=1048576,max_record_bytes=65536,max_leases=16),metrics=dict(address='127.0.0.1:0',token_env='SEATA_TCC_HOST_TOKEN'))
            tls=settings['database']['tls']
            if scenario=='wrong_root':tls['ca_pem']='/seata-tls/other-ca.pem'
            if scenario=='missing_client':tls.pop('client_certificate_pem');tls.pop('client_private_key_pem')
            if scenario=='wrong_client':tls.update(client_certificate_pem='/seata-tls/other-client.pem',client_private_key_pem='/seata-tls/other-client.key.pem')
            if scenario=='wrong_san':self.sql(label+'-install',"SET GLOBAL ssl_cert='/seata-tls/wrong-san.pem'; SET GLOBAL ssl_key='/seata-tls/wrong-san.key.pem'; ALTER INSTANCE RELOAD TLS")
            try:
                with socket.socket() as trap:
                    trap.bind(('127.0.0.1',0));trap.listen(8);trap.settimeout(2)
                    number=trap.getsockname()[1];client['network']['endpoint']=f'{host_ip}:{number}'
                    # 先实测同一容器网络确实可达观察端口，避免不可达地址伪装零 TC 联系。
                    self.run(label+'-trap-control',['docker','exec',self.db,'bash','-c',f"exec 3<>/dev/tcp/{host_ip}/{number}; printf TCC_TLS_TRAP_CONTROL >&3"])
                    connection,_=trap.accept()
                    with connection:
                        if connection.recv(64)!=b'TCC_TLS_TRAP_CONTROL':raise ValueError('TLS refusal trap control failed')
                    trap.settimeout(.2)
                    for file,value in [('host.json',settings),('client.json',client)]:self.save(folder/file,value);self.save(evidence/file,value)
                    extra=dict(SEATA_TCC_HOST_OUT='/seata-owned-runtime',SEATA_TCC_TLS_REFUSAL='1',SEATA_MYSQL_PASSWORD='wrong-password' if scenario=='wrong_password' else self.passwords['tcc_rm_one'],SEATA_TCC_HOST_TOKEN='normal-tcc-host-token-12345678901234567890')
                    name='tcc-tls-refusal-'+label.replace('_','-')+'-'+self.token[-8:]
                    started=actor(name,'actor-'+version,folder,extra,'tcc_database_tls_refusal_precedes_tc_and_journal');stopped=stop_result(name)
                    proof=json.loads((folder/'tls-refusal.json').read_bytes())
                    contacted=False
                    try:connection,_=trap.accept();connection.close();contacted=True
                    except socket.timeout:pass
                    if contacted or (folder/'host.log').exists():raise ValueError('TLS refusal contacted TC or opened journal')
                    logs=self.run(label+'-actor-result',['docker','logs',name])
                    if b'test result: ok. 1 passed;' not in logs.stdout:raise ValueError('TCC TLS refusal test not executed')
                    self.save(evidence/'result.json',dict(scenario=scenario,version=version,error=proof,tc_contacted=False,journal_exists=False,trap_positive_control=True,started=started,stopped=stopped))
            finally:
                if scenario=='wrong_san':self.sql(label+'-restore',"SET GLOBAL ssl_cert='/seata-tls/server.pem'; SET GLOBAL ssl_key='/seata-tls/server.key.pem'; ALTER INSTANCE RELOAD TLS")
