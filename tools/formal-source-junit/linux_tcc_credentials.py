"""Rotate two owned TCC RM accounts while the original durable branch is Pending."""
import hashlib
import json
import secrets


class TccCredentials:
    USERS=('tcc_rm_one','tcc_rm_two')

    def __init__(self,security,case,out,label,version,tls_session,actor,stop,run,save):
        self.security,self.case,self.out,self.label,self.version=security,case,out,label,version
        self.tls,self.actor,self.stop,self.run,self.save=tls_session,actor,stop,run,save
        self.old={user:security.passwords[user] for user in self.USERS}
        self.new={user:secrets.token_hex(24) for user in self.USERS}
        for user,password in self.new.items():security.remember_rotated_password(user,password)
        self.before=(case/'host.log').read_bytes();self.probes=[];self.policies=[]
        self.policy('before')
        save(out/'credential-generations.json',{user:dict(old=hashlib.sha256(self.old[user].encode()).hexdigest(),new=hashlib.sha256(self.new[user].encode()).hexdigest()) for user in self.USERS})

    def sql(self,suffix,statement):return self.security.sql(self.label+'-credential-'+suffix,statement)

    def policy(self,stage):
        statement="SELECT User,Host,ssl_type,account_locked,plugin FROM mysql.user WHERE User IN ('tcc_rm_one','tcc_rm_two') ORDER BY User"
        raw=self.sql('account-policy-'+stage,statement)
        assert raw==b'tcc_rm_one\t%\tX509\tN\tcaching_sha2_password\ntcc_rm_two\t%\tX509\tN\tcaching_sha2_password\n'
        self.policies.append(dict(stage=stage,sha256=hashlib.sha256(raw).hexdigest()))
        self.save(self.out/'credential-account-policy.json',self.policies)

    def probe(self,stage,user,generation,accepted):
        password=(self.old if generation=='old' else self.new)[user]
        argv=self.security.probe_argv(user)
        argv[argv.index('-e')+1]='MYSQL_PWD='+password
        label=self.label+'-credential-'+stage+'-'+user+'-'+generation
        result=self.run(label,argv+["SELECT CURRENT_USER(),@@server_uuid,DATABASE(); SHOW SESSION STATUS LIKE 'Ssl_version'"],expected=None)
        if accepted:
            assert result.returncode==0 and result.stderr==b''
            rows=result.stdout.decode().splitlines();assert len(rows)==2
            identity=rows[0].split('\t');assert identity[0]==user+'@%' and identity[2]=='admission' and rows[1]=='Ssl_version\tTLSv1.3'
        else:assert result.returncode!=0 and result.stdout==b'' and b'ERROR 1045 ' in result.stderr
        self.probes.append(dict(stage=stage,user=user,generation=generation,accepted=accepted,label=label,exit_code=result.returncode))
        self.save(self.out/'credential-auth-probes.json',self.probes)

    def physical(self,stage):
        statements={
            'business':'SELECT id,v FROM tcc_managed ORDER BY id',
            'fence':'SELECT HEX(xid),branch_id,HEX(resource_id),HEX(application_data),HEX(server_uuid),schema_version,status FROM seata_rs_tcc_fence_v1 ORDER BY resource_id',
            'context':'SELECT HEX(xid),branch_id,revision,HEX(resource_id),HEX(registration_data),HEX(application_data),HEX(server_uuid),schema_version,HEX(checksum) FROM seata_rs_tcc_context_v1 ORDER BY branch_id,revision',
            'tc':'SELECT HEX(xid),branch_id,branch_type,status,HEX(resource_id),HEX(application_data) FROM branch_table ORDER BY branch_id',
        }
        return {name:self.sql(stage+'-'+name,statement) for name,statement in statements.items()}

    def rotate(self):
        self.grants={user:self.sql('before-grants-'+user,"SHOW GRANTS FOR '"+user+"'@'%'") for user in self.USERS}
        for user in self.USERS:
            self.sql('retain-'+user,"ALTER USER '"+user+"'@'%' IDENTIFIED BY '"+self.new[user]+"' RETAIN CURRENT PASSWORD")
            for generation in ['old','new']:self.probe('overlap',user,generation,True)
        self.policy('overlap')
        for user in self.USERS:
            self.sql('discard-'+user,"ALTER USER '"+user+"'@'%' DISCARD OLD PASSWORD")
            self.probe('retired',user,'old',False);self.probe('retired',user,'new',True)
        self.policy('retired')
        self.refused_host()
        self.security.active_passwords.update(self.new)

    def refused_host(self):
        before=self.physical('before-refusal');events=self.tls.events()
        self.save(self.out/'credential-tc-before.json',events)
        folder=self.case/'credential-refusal';folder.mkdir()
        host=json.loads((self.case/'host.json').read_bytes());host['database']['user']='tcc_rm_two';host['journal']['path']='/seata-pending/host.log'
        for name,value in [('host.json',host),('client.json',json.loads((self.case/'client.json').read_bytes()))]:
            self.save(folder/name,value);self.save(self.out/('credential-refusal-'+name),value)
        extra=dict(SEATA_TCC_HOST_OUT='/seata-owned-runtime',SEATA_MYSQL_PASSWORD=self.old['tcc_rm_two'],SEATA_TCC_HOST_TOKEN='normal-tcc-host-token-12345678901234567890',SEATA_TCC_TC_MTLS='1',SEATA_TCC_CREDENTIAL_REFUSAL='1')
        name='tcc-credential-refusal-'+self.label+'-'+self.security.token[-8:]
        started=self.actor(name,'actor-'+self.version,folder,extra,'tcc_database_tls_refusal_precedes_tc_and_journal')
        ended=self.stop(name);logs=self.run(self.label+'-credential-refusal-actor-result',['docker','logs',name])
        assert b'test result: ok. 1 passed;' in logs.stdout
        error=json.loads((folder/'tls-refusal.json').read_bytes())
        assert error==dict(schema_version=1,event='error',stage='database_connect',exit_code=1,client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False)
        after_events=self.tls.events();self.save(self.out/'credential-tc-after.json',after_events)
        assert {r['connection'] for r in events if r['event']=='connected'}=={r['connection'] for r in after_events if r['event']=='connected'}
        after=self.physical('after-refusal');assert before==after
        pending=(self.case/'host.log').read_bytes();assert pending==self.before
        (self.out/'credential-pending-after-refusal.bin').write_bytes(pending)
        self.save(self.out/'credential-refusal.json',dict(started=started,ended=ended,error=error,tc_contacted=False,pending_sha256=hashlib.sha256(pending).hexdigest(),physical_sha256={k:hashlib.sha256(v).hexdigest() for k,v in before.items()}))

    def restore(self):
        for user in self.USERS:
            assert self.sql('final-grants-'+user,"SHOW GRANTS FOR '"+user+"'@'%'")==self.grants[user]
            self.sql('reset-'+user,"ALTER USER '"+user+"'@'%' IDENTIFIED BY '"+self.old[user]+"'; ALTER USER '"+user+"'@'%' DISCARD OLD PASSWORD")
            self.probe('restored',user,'old',True);self.probe('restored',user,'new',False)
            self.security.active_passwords[user]=self.old[user]
        self.policy('restored')
        self.save(self.out/'credential-restored.json',dict(grants_unchanged=True,fixture_accounts_restored=True))
