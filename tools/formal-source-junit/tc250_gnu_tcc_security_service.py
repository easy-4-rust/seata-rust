"""Original TC 2.5 GNU TCC with real split credentials and database TLS."""
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from tc250_owned_service import ROOT,save
from tc250_runtime import MYSQL,JRE,PASSWORD
from tc250_gnu_service import UBUNTU
from tc250_gnu_tcc_service import GnuTccService
from tc250_gnu_recovery_service import GnuActor
from linux_tcc_security import LinuxTccSecurity


class GnuTccSecurityService(GnuTccService):
    def __init__(self,out,work,token):
        super().__init__(out,work,token)
        prior=SimpleNamespace(PASSWORD=PASSWORD,reg=SimpleNamespace(JAVA=Path('D:/Java/jdk-17.0.12/bin/java.exe')))
        self.security=LinuxTccSecurity(ROOT,self.work,self.out,self.security_command,prior,token,UBUNTU,save)

    def security_command(self,label,argv,data=None,expected=0,timeout=300,extra_env=None):
        return self.command(label,argv,data=data,expected=expected,timeout=timeout,extra=extra_env)

    def command(self,label,argv,data=None,expected=0,timeout=300,extra=None):
        label=label+'-'+str(len(self.commands));argv=list(map(str,argv));result=subprocess.run(argv,cwd=ROOT,env=self.env|(extra or {}),input=data,capture_output=True,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
        (self.out/(label+'.stdout')).write_bytes(self.security.redact_bytes(result.stdout));(self.out/(label+'.stderr')).write_bytes(self.security.redact_bytes(result.stderr))
        self.commands.append(dict(label=label,argv=[self.security.redact(v) for v in argv],exit_code=result.returncode));save(self.out/'commands.json',self.commands)
        if expected is not None and result.returncode!=expected:raise RuntimeError(label+': '+self.security.redact((result.stdout+result.stderr)[-2200:].decode(errors='replace')))
        return result

    def public(self,value):return json.loads(self.security.redact(json.dumps(value)))

    def inspect(self,name):return self.public(super().inspect(name))

    def create(self,name,image,options,args):
        if image==MYSQL:options=[*options,*self.security.mount()];args=[*args,*self.security.server_options()]
        if image==JRE:
            self.security.configure_global(self.sql,self.database)
            path=self.work/'runtime/application.yml';text=path.read_text(encoding='utf-8');assert text.count('      user: root')==text.count('      password: '+PASSWORD)==text.count('useSSL=false')==1
            text=text.replace('      user: root','      user: tcc_tc').replace('      password: '+PASSWORD,'      password: '+self.security.passwords['tcc_tc']).replace('useSSL=false','useSSL=true&sslMode=VERIFY_IDENTITY&trustCertificateKeyStoreType=PKCS12&trustCertificateKeyStoreUrl=file:/runtime/mysql-tls/trust.p12&trustCertificateKeyStorePassword='+PASSWORD)
            path.write_text(text,encoding='utf-8');(self.out/'application.yml').write_text(self.security.redact(text),encoding='utf-8')
        return super().create(name,image,options,args)

    def launch_tcc(self,name,version,case,extra,test):
        extra=dict(extra)
        if test=='serve_normal_tcc_host':
            user='tcc_rm_two' if extra['SEATA_TCC_HOST_ROLE']=='host-recovered' else 'tcc_rm_one';extra={k:v for k,v in extra.items() if k not in ['SEATA_TCC_WRITER_USER','SEATA_TCC_WRITER_PASSWORD']};extra['SEATA_MYSQL_PASSWORD']=self.security.passwords[user]
        binary=self.artifacts[version+'-live_tcc_host'];argv=['/artifacts/'+Path(binary['path']).name,test,'--ignored','--exact','--nocapture']
        options=['--network','container:'+self.database,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532','--pids-limit','128','--memory','512m','--mount',f'type=bind,source={self.work/"artifacts"},target=/artifacts,readonly','--mount',f'type=bind,source={case},target=/seata-owned-runtime',*self.security.client_options(refusal='SEATA_TCC_TLS_REFUSAL' in extra)]
        for key,value in sorted(extra.items()):options+=['-e',key+'='+value]
        started=self.create(name,UBUNTU,options,argv);return GnuActor(self,name),started,self.public(dict(argv=argv,sha256=binary['sha256'],environment=extra))

    def refusals(self,version):
        def actor(name,binary,case,extra,test):
            assert binary=='actor-'+version
            return self.launch_tcc(name,version,case,extra,test)[1]
        def stop(name):
            assert self.command('refusal-wait',['docker','wait',name],timeout=30).stdout.strip()==b'0'
            return self.inspect(name)
        self.security.refusals(version,self.host_ip,actor,stop)
