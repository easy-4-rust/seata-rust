"""Owned XA host database TLS processes and independent MySQL session witnesses."""
import json
import socket
import time
from linux_rm_host_mysql_tls import LinuxMySqlTls


class XaDatabaseTls(LinuxMySqlTls):
    def __init__(self,root,work,out,command,prior,token,ubuntu,save,create,inspect,wait):
        super().__init__(root,work,out,lambda label,argv,**kwargs:command(label,argv,**kwargs).stdout,prior,token,ubuntu)
        self.run,self.save,self.create,self.inspect,self.wait=command,save,create,inspect,wait

    def host_settings(self):
        return dict(mode='verify_identity',ca_pem='/seata-tls/ca.pem',
                    client_certificate_pem='/seata-tls/client.pem',client_private_key_pem='/seata-tls/client.key.pem')

    def client_options(self):
        return [*self.mount(),'-e','SEATA_JAVA_MYSQL_TLS=/seata-tls']

    def configure(self,sql):
        super().configure(sql)
        sql('xa-host-recover-authorization',"GRANT XA_RECOVER_ADMIN ON *.* TO 'host_tls_one'@'%', 'host_tls_two'@'%'")

    def sessions(self,sql,label):
        rows=sql(label+'-host-tls-sessions',"SELECT id,account,tls,cipher FROM admission.host_tls_sessions WHERE account IN ('host_tls_one','host_tls_two') ORDER BY id").decode().splitlines()
        users={row.split('\t')[1] for row in rows}
        assert users==({'host_tls_one','host_tls_two'} if '-recover-' in label else {'host_tls_one'})
        for row in rows:
            fields=row.split('\t');assert len(fields)==4 and int(fields[0])>0 and fields[2]=='TLSv1.3' and fields[3] not in ['', 'NULL']
        query="SELECT PROCESSLIST_ID,PROCESSLIST_USER FROM performance_schema.threads WHERE PROCESSLIST_USER IN ('host_tls_one','host_tls_two') ORDER BY PROCESSLIST_ID"
        deadline=time.monotonic()+10;attempt=0
        while sql(label+'-host-tls-active-'+str(attempt),query):
            assert time.monotonic()<deadline,'Owned XA TLS sessions did not close';attempt+=1;time.sleep(.1)
        assert sql(label+'-host-tls-closed',query)==b''

    def refusals(self,version,db,sql,host_ip):
        for scenario in ['wrong_root','wrong_san','missing_client','wrong_client','wrong_password']:
            label=version+'-tls-'+scenario;folder=self.work/'tls-refusals'/label;folder.mkdir(parents=True)
            evidence=self.out/'tls-refusals'/label;evidence.mkdir(parents=True)
            name='xa-tls-refusal-'+label.replace('.','-').replace('_','-')+'-'+self.token.lower()
            client=json.loads((self.root/'crates/seata_client/tests/data/client_config.json').read_bytes())
            client.update(roles='rm',startup_timeout_ms=5000)
            settings=dict(schema_version=1,transaction_mode='xa',database=dict(host='127.0.0.1',port=3306,user='host_tls_one',
                password_env='SEATA_HOST_PASSWORD',database='admission',maximum_connections=2,acquire_timeout_ms=2000,
                operation_timeout_ms=5000,no_auto_value_on_zero=False,tls=self.host_settings()),
                journal=dict(path='/journal/branches.log',max_branches=32,max_file_bytes=1048576,max_record_bytes=65536,max_leases=32),
                metrics=dict(address='127.0.0.1:0',token_env='SEATA_HOST_TOKEN'))
            tls=settings['database']['tls']
            if scenario=='wrong_root':tls['ca_pem']='/seata-tls/other-ca.pem'
            if scenario=='missing_client':tls.pop('client_certificate_pem');tls.pop('client_private_key_pem')
            if scenario=='wrong_client':tls.update(client_certificate_pem='/seata-tls/other-client.pem',client_private_key_pem='/seata-tls/other-client.key.pem')
            if scenario=='wrong_san':sql(label+'-install',"SET GLOBAL ssl_cert='/seata-tls/wrong-san.pem'; SET GLOBAL ssl_key='/seata-tls/wrong-san.key.pem'; ALTER INSTANCE RELOAD TLS")
            try:
                with socket.socket() as trap:
                    trap.bind(('127.0.0.1',0));trap.listen(8);trap.settimeout(.2)
                    client['network']['endpoint']=f'{host_ip}:{trap.getsockname()[1]}'
                    for file,value in [('client.json',client),('host.json',settings)]:
                        self.save(folder/file,value);self.save(evidence/file,value)
                    journal=folder/'journal';journal.mkdir()
                    self.create(name,self.ubuntu,['--network','container:'+db,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532',
                        '--mount',f'type=bind,source={self.work/"artifacts"},target=/artifacts,readonly',
                        '--mount',f'type=bind,source={folder},target=/runtime,readonly',
                        '--mount',f'type=bind,source={journal},target=/journal',*self.mount(),
                        '-e','SEATA_HOST_TOKEN='+self.prior.TOKEN,'-e','SEATA_HOST_PASSWORD='+('wrong-host-fixture-password' if scenario=='wrong_password' else self.prior.PASSWORD)],
                        ['/artifacts/host-'+version,'--client-config','/runtime/client.json','--host-config','/runtime/host.json'])
                    self.wait(lambda:not self.inspect(name)['State']['Running'],db,20)
                    state=self.inspect(name);self.save(evidence/'host-ended.json',state)
                    result=self.run(label+'-logs',['docker','logs',name])
                    error=json.loads(result.stderr)
                    assert state['State']['ExitCode']==1 and result.stdout==b'' and error==dict(schema_version=1,event='error',stage='database_connect',exit_code=1,
                        client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False)
                    accepted=False
                    try:
                        connection,_=trap.accept();connection.close();accepted=True
                    except socket.timeout:pass
                    self.save(evidence/'result.json',dict(scenario=scenario,version=version,tc_contacted=accepted,journal_exists=(journal/'branches.log').exists(),error=error))
                    assert not accepted and not (journal/'branches.log').exists()
            finally:
                if scenario=='wrong_san':sql(label+'-restore',"SET GLOBAL ssl_cert='/seata-tls/server.pem'; SET GLOBAL ssl_key='/seata-tls/server.key.pem'; ALTER INSTANCE RELOAD TLS")
