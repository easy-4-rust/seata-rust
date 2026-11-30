"""Own real normal XA host processes; never replace their callback implementation."""
import json
import subprocess
import time
import zlib

TOKEN='xa-normal-host-probe-token-1234567890'


class NormalXaHost:
    def __init__(self,root,out,case,version,mode,db,image,namespace,host_ip,relay_port,owner,command,inspect,create,wait,sql,save,env,password,database_tls=None,tc_mtls=None,xa_access=False,database_credentials=False,database_certificates=False):
        self.out,self.case,self.version,self.mode=out,case,version,mode
        self.db,self.image,self.namespace,self.owner=db,image,namespace,owner
        self.command,self.inspect,self.create,self.wait,self.sql,self.save=command,inspect,create,wait,sql,save
        self.database_certificates=database_certificates;self.certificates=None;self.database_ca='/seata-tls/ca.pem'
        self.database_credentials=database_credentials;self.credentials=None;self.database_password=password
        self.xa_access=xa_access
        self.tc_mtls=tc_mtls
        self.database_tls=database_tls
        self.hosts=[];self.blocker=None;self.env=env;self.password=password;self.probes=[]
        config=case/'host-config';config.mkdir();(case/'host-journal').mkdir()
        document=json.loads((root/'crates/seata_client/tests/data/client_config.json').read_bytes())
        document.update(roles='rm',startup_timeout_ms=10000)
        document['identity'].update(application_id='phase0-auth',transaction_service_group='default_tx_group')
        document['network']['endpoint']=f'{host_ip}:{relay_port}'
        document['network']['idle']=dict(writer_idle_ms=3000,reader_idle_ms=60000)
        document['callbacks']['timeout_ms']=5000
        save(config/'client.json',document)
        save(config/'host.json',dict(schema_version=1,transaction_mode='xa',
            database=dict(host='127.0.0.1',port=3306,user='root',password_env='SEATA_HOST_PASSWORD',database='admission',
                maximum_connections=4,acquire_timeout_ms=2000,operation_timeout_ms=5000,no_auto_value_on_zero=False,tls=dict(mode='insecure_loopback')),
            journal=dict(path='/journal/branches.log',max_branches=32,max_file_bytes=1048576,max_record_bytes=65536,max_leases=32),
            metrics=dict(address='127.0.0.1:0',token_env='SEATA_HOST_TOKEN')))
        if self.xa_access:
            value=json.loads((config/'host.json').read_bytes());value['xa_permissions']={'check_timeout_ms':2000};save(config/'host.json',value)
        self.config=config
        if self.database_tls:
            document=json.loads((config/'host.json').read_bytes())
            document['database'].update(user='host_tls_one',tls=self.database_tls.host_settings())
            save(config/'host.json',document)

        if self.tc_mtls:
            document=json.loads((config/'client.json').read_bytes());document['transport']='mutual_tls';document['network']['endpoint']=self.tc_mtls.endpoint
            save(config/'client.json',document)

    def start(self):
        index=len(self.hosts)+1;name=f'xa-normal-host-{self.case.name.replace(".","-")}-{index}-{self.owner.lower()}'
        if self.database_tls:
            document=json.loads((self.config/'host.json').read_bytes());document['database']['user']='host_tls_one' if index==1 else 'host_tls_two';document['database']['tls']['ca_pem']=self.database_ca
            self.save(self.config/'host.json',document)
        if self.tc_mtls:
            document=json.loads((self.config/'host.json').read_bytes());document['tc_tls']=self.tc_mtls.owner.settings(index)
            self.save(self.config/'host.json',document)
        self.save(self.out/f'host-{index}-configuration.json',json.loads((self.config/'host.json').read_bytes()))
        self.create(name,self.image,['--network','container:'+self.namespace,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532',
            '--mount',f'type=bind,source={self.case.parent/"artifacts"},target=/artifacts,readonly',
            '--mount',f'type=bind,source={self.config},target=/runtime,readonly',
            *(self.database_tls.mount() if self.database_tls else []),
            *(self.tc_mtls.owner.mount() if self.tc_mtls else []),
            '--mount',f'type=bind,source={self.case/"host-journal"},target=/journal',
            '-e','SEATA_HOST_PASSWORD='+self.database_password,'-e','SEATA_HOST_TOKEN='+TOKEN],
            ['/artifacts/host-'+self.version,'--client-config','/runtime/client.json','--host-config','/runtime/host.json'])
        self.hosts.append(name)
        self.save(self.out/f'host-{index}-started.json',self.inspect(name))
        def started():
            logs=self.command(self.case.name+f'-host-{index}-startup',['docker','logs',name]).stdout
            rows=[json.loads(row) for row in logs.splitlines() if row.startswith(b'{')]
            events=[row for row in rows if row.get('event')=='started']
            if not events:return False
            self.address=events[0]['address'];self.save(self.out/f'host-{index}-started-event.json',events[0]);return True
        self.wait(started,name)
        return name

    def fetch(self,label,expected,path='/readyz'):
        port=int(self.address.rsplit(':',1)[1])
        script=f"exec 3<>/dev/tcp/127.0.0.1/{port}; printf 'GET {path} HTTP/1.1\\r\\nHost: localhost\\r\\nAuthorization: Bearer {TOKEN}\\r\\nConnection: close\\r\\n\\r\\n' >&3; cat <&3"
        unique=label+'-'+str(len(self.probes))
        raw=self.command(self.case.name+'-'+unique,['docker','exec',self.hosts[-1],'/bin/bash','-c',script]).stdout
        self.probes.append(dict(label=unique,path=path,expected=expected,status_line=raw.split(b'\r\n',1)[0].decode()))
        self.save(self.out/'probe-requests.json',self.probes)
        return raw.startswith(f'HTTP/1.1 {expected} '.encode())

    def prepare(self,checkpoint):
        name=self.start();self.wait(lambda:self.fetch('initial-ready',200),name,20)
        self.sql(self.case.name+'-health-alter','ALTER TABLE seata_rs_xa_branch_v1 ADD COLUMN unexpected_host_binding_column INT NULL')
        self.wait(lambda:self.fetch('damaged-ready',503),name,20)
        self.save(self.out/'host-damaged.json',self.inspect(name))
        self.sql(self.case.name+'-health-restore','ALTER TABLE seata_rs_xa_branch_v1 DROP COLUMN unexpected_host_binding_column')
        self.wait(lambda:self.fetch('restored-ready',200),name,20)
        self.save(self.out/'host-restored.json',self.inspect(name))
        if self.mode=='recover':
            sql=['docker','exec','-i','-e','MYSQL_PWD='+self.password,self.db,'mysql','--unbuffered','-uroot','-N','-B','admission']
            self.block_out=(self.out/'blocker.stdout').open('wb');self.block_err=(self.out/'blocker.stderr').open('wb')
            self.blocker=subprocess.Popen(sql,env=self.env,stdin=subprocess.PIPE,stdout=self.block_out,stderr=self.block_err,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self.save(self.out/'blocker-started.json',dict(pid=self.blocker.pid,args=sql))
            statement=f"START TRANSACTION; SELECT 'ORIGINAL_XA_GATE_HELD' FROM seata_rs_xa_branch_v1 WHERE xid=X'{checkpoint['xid'].encode().hex()}' AND branch_id={int(checkpoint['branch_id'])} FOR UPDATE;\n"
            self.blocker.stdin.write(statement.encode());self.blocker.stdin.flush()
            self.wait(lambda:b'ORIGINAL_XA_GATE_HELD' in (self.out/'blocker.stdout').read_bytes(),name,10)

    def recover(self):
        if self.mode!='recover':return
        journal=self.case/'host-journal/branches.log'
        def pending():
            if self.blocker.poll() is not None:raise RuntimeError('Owned row gate exited before host Pending')
            raw=journal.read_bytes()
            if len(raw)<25:return False
            size=int.from_bytes(raw[8:12],'big');record=raw[12:12+size]
            return len(record)==size and record[8]==1 and zlib.crc32(record[:-4])==int.from_bytes(record[-4:],'big')
        self.wait(pending,self.hosts[0],20)
        self.out.joinpath('pending-before-kill.bin').write_bytes(journal.read_bytes())
        state=self.inspect(self.hosts[0]);self.save(self.out/'host-before-kill.json',state)
        assert state['Config']['Labels']['seata.xa-linux.owner']==self.owner and state['Image']==self.image
        self.command(self.case.name+'-kill-host',['docker','kill','--signal','KILL',state['Id']])
        ended=self.inspect(self.hosts[0]);assert not ended['State']['Running'] and ended['State']['ExitCode']==137
        self.save(self.out/'host-killed.json',ended)
        if self.database_credentials:
            from linux_xa_credentials import XaCredentials
            self.credentials=XaCredentials(self);self.credentials.rotate()
        if self.database_certificates:
            from linux_xa_certificates import XaCertificates
            self.certificates=XaCertificates(self);self.certificates.rotate()
        self.start()
        fault=None
        if self.xa_access:
            from linux_xa_access_fault import XaAccessFault
            fault=XaAccessFault(self);fault.revoke()
        self.release()
        if fault:fault.verify_and_restore()

    def release(self):
        if self.blocker is not None:
            self.blocker.stdin.write(b"ROLLBACK; SELECT 'ORIGINAL_XA_GATE_RELEASED';\n");self.blocker.stdin.close()
            self.blocker.wait(timeout=15);self.block_out.close();self.block_err.close()
            self.save(self.out/'blocker-ended.json',dict(pid=self.blocker.pid,exit_code=self.blocker.returncode))
            assert self.blocker.returncode==0
            self.blocker=None

    def finish(self):
        name=self.hosts[-1];self.wait(lambda:self.fetch('final-ready',200),name,20)
        assert self.fetch('final-metrics',200,'/metrics')
        state=self.inspect(name);self.command(self.case.name+'-stop-host',['docker','stop','--time','10',state['Id']])
        ended=self.inspect(name);self.save(self.out/'host-final.json',ended)
        assert ended['State']['ExitCode']==0 and not ended['State']['Running']
        self.command(self.case.name+'-host-final-logs',['docker','logs',name])
        if self.certificates:self.certificates.restore()
        if self.credentials:self.credentials.restore()
