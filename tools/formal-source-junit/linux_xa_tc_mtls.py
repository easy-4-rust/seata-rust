"""Real loopback TLS termination for original TC XA; no protocol synthesis."""
import json
from linux_tc_mtls import LinuxTcMtls


class XaTcMtls(LinuxTcMtls):
    def __init__(self,root,work,out,command,prior,token,ubuntu,artifacts,save,create,inspect,wait,database_tls):
        super().__init__(root,work,out,lambda label,argv,**kwargs:command(label,argv,**kwargs).stdout,prior,token,ubuntu,artifacts['1.99'])
        self.run,self.artifacts,self.save,self.create,self.inspect,self.wait,self.database_tls=command,artifacts,save,create,inspect,wait,database_tls

    def mount(self):
        return ['--mount',f'type=bind,source={self.material},target=/seata-tc-tls,readonly']

    def settings(self,index):
        leaf='client' if index==1 else 'renewed-client'
        return dict(server_name='seata.example.test',roots_der=['/seata-tc-tls/root.der'],
                    certificate_chain_der=[f'/seata-tc-tls/{leaf}.der'],private_key_der=f'/seata-tc-tls/{leaf}.key.der')

    def client_options(self):
        return [*self.mount(),'-e','SEATA_TRANSPORT_TLS_MATERIAL=/seata-tc-tls']

    def session(self,case,evidence,version,db,mode):
        return XaTcMtlsSession(self,case,evidence,version,db,mode)


class XaTcMtlsSession:
    def __init__(self,owner,case,out,version,db,mode):
        self.owner,self.case,self.out,self.version,self.db,self.mode=owner,case,out,version,db,mode
        self.events_dir=case/'tc-tls';self.events_dir.mkdir()
        self.name='xa-tc-mtls-'+case.name.replace('.','-')+'-'+owner.token.lower()

    def events(self):
        path=self.events_dir/'native-events.jsonl'
        if not path.exists():return []
        raw=path.read_bytes();lines=raw.splitlines()
        if raw and not raw.endswith(b'\n'):lines=lines[:-1]
        return [json.loads(line) for line in lines]

    def isolated(self):
        return ['--network','container:'+self.db,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532',
                '--mount',f'type=bind,source={self.owner.work/"artifacts"},target=/artifacts,readonly',*self.owner.mount()]

    def start(self):
        owner=self.owner
        owner.create(self.name,owner.ubuntu,[*self.isolated(),'--mount',f'type=bind,source={self.events_dir},target=/tls-events',
            '-e','SEATA_TLS_MATERIAL=/seata-tc-tls','-e','SEATA_TLS_OUT=/tls-events','-e','SEATA_TLS_BACKEND=127.0.0.1:8091'],
            ['/artifacts/sidecar-'+self.version,'--exact','owned_tc_tls_sidecar','--ignored','--nocapture'])
        owner.wait(lambda:(self.events_dir/'ready.json').is_file(),self.name,20)
        ready=json.loads((self.events_dir/'ready.json').read_bytes());self.endpoint=ready['address']
        assert ready['pid']==1 and ready['backend']=='127.0.0.1:8091' and ready['client_auth_required']
        owner.save(self.out/'tc-tls-ready.json',ready);owner.save(self.out/'tc-tls-running.json',owner.inspect(self.name))
        if self.case.name==self.version+'-commit':self.refusals()

    def refusals(self):
        owner=self.owner
        for scenario in ['wrong_san','wrong_root','wrong_client','unapproved_client','anonymous']:
            label=self.case.name+'-tc-'+scenario;folder=self.case/'tc-refusals'/scenario;folder.mkdir(parents=True)
            target=self.out/'tc-refusals'/scenario;target.mkdir(parents=True)
            name='xa-tc-refusal-'+self.version.replace('.','-')+'-'+scenario.replace('_','-')+'-'+owner.token.lower()
            before=max([r['sequence'] for r in self.events()],default=0)
            if scenario=='anonymous':
                owner.create(name,owner.ubuntu,[*self.isolated(),'-e','SEATA_TLS_MATERIAL=/seata-tc-tls','-e','SEATA_TLS_ENDPOINT='+self.endpoint],
                    ['/artifacts/sidecar-'+self.version,'--exact','anonymous_tls_probe','--ignored','--nocapture'])
                expected=0
            else:
                client=json.loads((owner.root/'crates/seata_client/tests/data/client_config.json').read_bytes())
                client.update(roles='rm',transport='mutual_tls',startup_timeout_ms=1200);client['network']['endpoint']=self.endpoint
                host=dict(schema_version=1,transaction_mode='xa',database=dict(host='127.0.0.1',port=3306,user='host_tls_one',
                    password_env='SEATA_HOST_PASSWORD',database='admission',maximum_connections=2,acquire_timeout_ms=2000,
                    operation_timeout_ms=5000,no_auto_value_on_zero=False,tls=owner.database_tls.host_settings()),
                    journal=dict(path='/journal/branches.log',max_branches=32,max_file_bytes=1048576,max_record_bytes=65536,max_leases=32),
                    metrics=dict(address='127.0.0.1:0',token_env='SEATA_HOST_TOKEN'),tc_tls=owner.settings(1))
                if scenario=='wrong_san':host['tc_tls']['server_name']='wrong.example.test'
                if scenario=='wrong_root':host['tc_tls']['roots_der']=['/seata-tc-other/root.der']
                if scenario=='wrong_client':host['tc_tls'].update(certificate_chain_der=['/seata-tc-other/client.der'],private_key_der='/seata-tc-other/client.key.der')
                if scenario=='unapproved_client':host['tc_tls'].update(certificate_chain_der=['/seata-tc-tls/unapproved-client.der'],private_key_der='/seata-tc-tls/unapproved-client.key.der')
                for filename,value in [('client.json',client),('host.json',host)]:owner.save(folder/filename,value);owner.save(target/filename,value)
                journal=folder/'journal';journal.mkdir()
                owner.create(name,owner.ubuntu,[*self.isolated(),*owner.database_tls.mount(),
                    '--mount',f'type=bind,source={owner.other},target=/seata-tc-other,readonly',
                    '--mount',f'type=bind,source={folder},target=/runtime,readonly','--mount',f'type=bind,source={journal},target=/journal',
                    '-e','SEATA_HOST_PASSWORD='+owner.prior.PASSWORD,'-e','SEATA_HOST_TOKEN='+owner.prior.TOKEN],
                    ['/artifacts/host-'+self.version,'--client-config','/runtime/client.json','--host-config','/runtime/host.json'])
                expected=1
            owner.wait(lambda:not owner.inspect(name)['State']['Running'],self.name,20)
            state=owner.inspect(name);owner.save(target/'ended.json',state);logs=owner.run(label+'-logs',['docker','logs',name])
            assert state['State']['ExitCode']==expected
            if scenario!='anonymous':
                error=json.loads(logs.stderr)
                assert error==dict(schema_version=1,event='error',stage='client_start',exit_code=1,client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False) and logs.stdout==b''
                raw=(folder/'journal/branches.log').read_bytes();assert raw==b'SRMJNL01'
                (target/'journal.bin').write_bytes(raw)
            else:assert b'test result: ok. 1 passed;' in logs.stdout
            owner.wait(lambda:any(r['event'] in ['handshake_rejected','identity_rejected'] for r in self.events() if r['sequence']>before),self.name,6)
            events=[r for r in self.events() if r['sequence']>before]
            assert events and all(r['event'] in ['handshake_rejected','identity_rejected'] and r['native_bytes_forwarded']==0 for r in events)
            owner.save(target/'verified.json',dict(status='passed',scenario=scenario,before_sequence=before,events=events,native_bytes_forwarded=0))

    def close(self):
        owner=self.owner
        (self.events_dir/'stop').write_bytes(b'owned normal EOF and worker drain\n')
        owner.wait(lambda:not owner.inspect(self.name)['State']['Running'],self.db,40)
        state=owner.inspect(self.name);owner.save(self.out/'tc-tls-ended.json',state)
        assert state['State']['ExitCode']==0
        owner.run(self.case.name+'-tc-tls-logs',['docker','logs',self.name])
        (self.out/'tc-tls-native-events.jsonl').write_bytes((self.events_dir/'native-events.jsonl').read_bytes())
        events=self.events();assert events[-1]['event']=='stopped' and events[-1]['active_handlers']==0
        owner.save(self.out/'proxy-events.json',events)
        owner.save(self.out/'proxy-result.json',dict(connections=events[-1]['connections'],errors=[],field_translation=False,fault_injection=False,platform='Linux',backend='127.0.0.1:8091'))
