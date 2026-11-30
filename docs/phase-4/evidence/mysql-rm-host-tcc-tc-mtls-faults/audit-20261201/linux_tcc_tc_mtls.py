"""TCC client-only material, original-TC loopback TLS listener and actual refusals."""
import json
import shutil
import time
from linux_tc_mtls import LinuxTcMtls


def ready_json(path,still_running,timeout=20):
    deadline=time.monotonic()+timeout
    while True:
        try:return json.loads(path.read_bytes())
        except (FileNotFoundError,json.JSONDecodeError) as error:
            if time.monotonic()>=deadline or not still_running():raise RuntimeError('TC TLS readiness document incomplete') from error
            time.sleep(.025)


class TccTcMtls(LinuxTcMtls):
    def __init__(self,root,work,out,command,prior,token,ubuntu,save,create,inspect,stop,actor,wait_file):
        super().__init__(root,work,out,lambda label,argv,**kw:command(label,argv,**kw).stdout,prior,token,ubuntu,dict(path=work/'artifacts/sidecar-199'))
        self.run,self.save,self.create,self.inspect,self.stop,self.actor,self.wait_file=command,save,create,inspect,stop,actor,wait_file
        self.material=work/'tc-private';self.other=work/'tc-other-private'
        self.listener=work/'tc-listener-material'
        self.clients={name:work/('tc-client-'+name) for name in ['one','two','unapproved','other']}

    def prepare(self):
        super().prepare()
        self.listener.mkdir()
        for name in ['root.der','server.der','server.key.der','client.der','renewed-client.der']:shutil.copyfile(self.material/name,self.listener/name)
        for generation,leaf in [('one','client'),('two','renewed-client'),('unapproved','unapproved-client'),('other','client')]:
            source=self.other if generation=='other' else self.material;target=self.clients[generation];target.mkdir()
            for name,origin in [('root.der','root.der'),('client.der',leaf+'.der'),('client.key.der',leaf+'.key.der')]:shutil.copyfile(source/origin,target/name)

    @staticmethod
    def settings():
        return dict(server_name='seata.example.test',roots_der=['/seata-tc-tls/root.der'],certificate_chain_der=['/seata-tc-tls/client.der'],private_key_der='/seata-tc-tls/client.key.der')

    def client_options(self,extra):
        if not extra.get('SEATA_TCC_TC_MTLS'):return []
        generation='two' if extra.get('SEATA_TCC_HOST_ROLE')=='host-recovered' else 'unapproved' if extra.get('SEATA_TCC_TC_REFUSAL')=='unapproved_client' else 'one'
        options=['--mount',f'type=bind,source={self.clients[generation]},target=/seata-tc-tls,readonly']
        if extra.get('SEATA_TCC_TC_REFUSAL') in ['wrong_root','wrong_client']:
            options += ['--mount',f'type=bind,source={self.clients["other"]},target=/seata-tc-other,readonly']
        return options

    def session(self,case,out,version,db,fault=None):return TccTcMtlsSession(self,case,out,version,db,fault)


class TccTcMtlsSession:
    def __init__(self,owner,case,out,version,db,fault=None):
        self.owner,self.case,self.out,self.version,self.db,self.fault=owner,case,out,version,db,fault
        self.events_dir=case/'tc-tls';self.events_dir.mkdir();self.name='tcc-tc-mtls-'+case.name+'-'+owner.token[-8:]

    def events(self):
        p=self.events_dir/'native-events.jsonl'
        if not p.exists():return []
        raw=p.read_bytes();lines=raw.splitlines()
        if raw and not raw.endswith(b'\n'):lines=lines[:-1]
        return [json.loads(line) for line in lines]

    def start(self):
        o=self.owner
        fault_options=[]
        if self.fault:fault_options=['--mount',f'type=bind,source={self.case},target=/seata-owned-runtime','-e','SEATA_TCC_REPORT_FAULT='+self.fault,'-e','SEATA_TCC_REPORT_CONTROL_DIR=/seata-owned-runtime']
        state=o.create(self.name,o.ubuntu,[*fault_options,'--network','container:'+self.db,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532','--mount',f'type=bind,source={o.work/"artifacts"},target=/artifacts,readonly','--mount',f'type=bind,source={o.listener},target=/seata-tc-tls,readonly','--mount',f'type=bind,source={self.events_dir},target=/tls-events','-e','SEATA_TLS_MATERIAL=/seata-tc-tls','-e','SEATA_TLS_OUT=/tls-events','-e','SEATA_TLS_BACKEND=127.0.0.1:8091'],['/artifacts/sidecar-'+self.version,'--exact','owned_tc_tls_sidecar','--ignored','--nocapture'])
        ready=ready_json(self.events_dir/'ready.json',lambda:o.inspect(self.name)['State']['Running'],20)
        assert ready['client_auth_required'] and ready['backend']=='127.0.0.1:8091'
        self.endpoint=ready['address'];o.save(self.out/'tc-tls-ready.json',ready);o.save(self.out/'tc-tls-running.json',state)

    def refusals(self,security):
        o=self.owner
        for scenario in ['wrong_san','wrong_root','wrong_client','unapproved_client','anonymous']:
            label=self.case.name+'-tc-'+scenario;folder=self.case/'tc-refusals'/scenario;folder.mkdir(parents=True);out=self.out/'tc-refusals'/scenario;out.mkdir(parents=True)
            before=max([r['sequence'] for r in self.events()],default=0)
            extra=dict(SEATA_TCC_TC_MTLS='1',SEATA_TCC_TC_REFUSAL=scenario)
            if scenario=='anonymous':
                extra.update(SEATA_TLS_MATERIAL='/seata-tc-tls',SEATA_TLS_ENDPOINT=self.endpoint)
                binary,test='sidecar-'+self.version,'anonymous_tls_probe'
            else:
                client=json.loads((o.root/'crates/seata_client/tests/data/client_config.json').read_bytes());client.update(roles='rm',transport='mutual_tls',startup_timeout_ms=1200);client['network']['endpoint']=self.endpoint
                host=dict(schema_version=1,transaction_mode='tcc',database=dict(host='127.0.0.1',port=3306,user='tcc_rm_one',password_env='SEATA_MYSQL_PASSWORD',database='admission',maximum_connections=4,acquire_timeout_ms=2000,operation_timeout_ms=5000,no_auto_value_on_zero=False,tls=security.host_settings()),journal=dict(path='/seata-owned-runtime/host.log',max_branches=16,max_file_bytes=1048576,max_record_bytes=65536,max_leases=16),metrics=dict(address='127.0.0.1:0',token_env='SEATA_TCC_HOST_TOKEN'),tc_tls=o.settings())
                if scenario=='wrong_san':host['tc_tls']['server_name']='wrong.example.test'
                if scenario=='wrong_root':host['tc_tls']['roots_der']=['/seata-tc-other/root.der']
                if scenario=='wrong_client':host['tc_tls'].update(certificate_chain_der=['/seata-tc-other/client.der'],private_key_der='/seata-tc-other/client.key.der')
                for file,value in [('client.json',client),('host.json',host)]:o.save(folder/file,value);o.save(out/file,value)
                extra.update(SEATA_TCC_HOST_OUT='/seata-owned-runtime',SEATA_MYSQL_PASSWORD=security.passwords['tcc_rm_one'],SEATA_TCC_HOST_TOKEN='normal-tcc-host-token-12345678901234567890')
                binary,test='actor-'+self.version,'tcc_tc_tls_refusal_precedes_registration_and_branch_state'
            name='tcc-tc-refusal-'+scenario.replace('_','-')+'-'+self.version+'-'+o.token[-8:]
            started=o.actor(name,binary,folder,extra,test);ended=o.stop(name);logs=o.run(label+'-logs',['docker','logs',name]);assert b'test result: ok. 1 passed;' in logs.stdout
            deadline=time.monotonic()+6
            while not any(r['event'] in ['handshake_rejected','identity_rejected'] for r in self.events() if r['sequence']>before):
                assert time.monotonic()<deadline;time.sleep(.05)
            events=[r for r in self.events() if r['sequence']>before];assert events and all(r['event'] in ['handshake_rejected','identity_rejected'] and r['native_bytes_forwarded']==0 for r in events)
            proof=dict(scenario=scenario,before_sequence=before,events=events,native_bytes_forwarded=0,started=started,ended=ended)
            if scenario!='anonymous':
                proof['error']=json.loads((folder/'tc-tls-refusal.json').read_bytes());assert proof['error']['stage']=='client_start'
                raw=(folder/'host.log').read_bytes();assert raw==b'SRMJNL01';(out/'journal.bin').write_bytes(raw)
            o.save(out/'verified.json',proof)

    def close(self):
        o=self.owner;(self.events_dir/'stop').write_bytes(b'owned TLS shutdown and worker drain\n');ended=o.stop(self.name);o.save(self.out/'tc-tls-ended.json',ended)
        events=self.events();assert events[-1]['event']=='stopped' and events[-1]['active_handlers']==0
        o.save(self.out/'proxy-events.json',events)
        result=dict(connections=events[-1]['connections'],errors=[],field_translation=False,fault_injection=False,platform='Linux',backend='127.0.0.1:8091')
        if self.fault:
            stats=json.loads((self.events_dir/'fault-result.json').read_bytes());assert stats['fault']==self.fault
            o.save(self.out/'tc-report-fault-statistics.json',stats)
            result.update(stats,fault_injection=self.fault in ['report_lost','report_cancel'],synthetic_responses=0,request_gating=self.fault=='report_reject')
        o.save(self.out/'proxy-result.json',result)
