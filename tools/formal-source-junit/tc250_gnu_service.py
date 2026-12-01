"""Owned GNU build/execution backend for the unchanged original 2.5 service."""
import json
from pathlib import Path
import shutil
from tc250_owned_service import ROOT,Tc250OwnedService,save,sha
from tc250_runtime import MYSQL
from tc250_gnu_artifact import verify_artifact

TARGET='x86_64-unknown-linux-gnu'
UBUNTU='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


class GnuMatrixService(Tc250OwnedService):
    def create(self,name,image,options,args):
        if image==MYSQL:args=[*args,'--auto-increment-increment=7','--auto-increment-offset=3']
        return super().create(name,image,options,args)

    def build_clients(self,version):
        alias='stable' if version=='1.99' else '1.85.0';parent=ROOT.parent
        flags=dict(CARGO_TARGET_DIR=str(parent/('.seata-linux-runtime-target' if version=='1.99' else '.seata-linux-runtime-target-185')),CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER='D:/Temp/seata-linux-cc.cmd',CC_x86_64_unknown_linux_gnu='D:/Temp/seata-linux-cc.cmd',AR_x86_64_unknown_linux_gnu=str(parent/'.seata-node-linux/zig-ar.cmd'),ZIG_GLOBAL_CACHE_DIR=str(parent/'.seata-node-linux/zig-global'),ZIG_LOCAL_CACHE_DIR=str(parent/'.seata-node-linux/zig-local'))
        if version=='1.85':flags['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS']='--sysroot='+(parent/'.seata-linux-185-sysroot').as_posix()
        compiler=self.command('rustc-'+version,['rustc','+'+alias,'-Vv']);assert ('release: '+version+'.0').encode() in compiler.stdout
        self.command('compiler-sysroot-'+version,['rustc','+'+alias,'--print','sysroot'])
        for package,features,tests in [('seata-db-mysql','tcc,xa',['live_tcc_java','live_xa_java']),('seata-client','experimental_changed_commit',['live_client_mysql_java'])]:
            argv=['cargo','+'+alias,'test','--offline','--locked','--target',TARGET,'-p',package,'--features',features]
            for test in tests:argv+=['--test',test]
            build=self.command('build-'+version+'-'+package,[*argv,'--no-run','--message-format=json'],extra=flags,timeout=900)
            rows=[json.loads(line) for line in build.stdout.splitlines() if line.startswith(b'{')]
            for test in tests:
                row,=[r for r in rows if r.get('executable') and r['target']['name']==test];source=Path(row['executable']);verify_artifact(source.read_bytes(),version)
                target=self.work/'artifacts'/(version+'-'+test);shutil.copyfile(source,target)
                self.artifacts[version+'-'+test]=dict(path=str(target),sha256=sha(target),compiler_artifact=row,build_label=self.commands[-1]['label'],environment=flags,toolchain_alias=alias,target=TARGET)
            save(self.out/'artifacts.json',self.artifacts)
        artifact=self.artifacts[version+'-live_tcc_java'];name='tc250-gnu-path-units-'+version.replace('.','-')+'-'+self.token.replace('_','-')
        args=['/test','fixture::tests::owned_output_directory_','--nocapture']
        started=self.create(name,UBUNTU,['--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532','--mount',f'type=bind,source={artifact["path"]},target=/test,readonly'],args)
        self.command('gnu-path-units-wait-'+version,['docker','wait',name]);logs=self.command('gnu-path-units-logs-'+version,['docker','logs',name]);ended=self.inspect(name)
        assert ended['State']['ExitCode']==0 and b'test result: ok. 2 passed;' in logs.stdout
        save(self.out/('gnu-path-units-'+version+'.json'),dict(started=started,ended=ended,argv=args,sha256=artifact['sha256']))
        return flags

    def start(self):
        super().start()
        resource=b'jdbc:mysql://127.0.0.1:3306/admission'
        self.sql('gnu-resource-binding',"UPDATE seata_rs_at_resource_binding SET resource_id=X'"+resource.hex()+"' WHERE slot=1")
        resolver='tc250-gnu-resolver-'+self.token.replace('_','-');self.create(resolver,UBUNTU,[],['getent','ahostsv4','host.docker.internal'])
        self.command('resolver-wait',['docker','wait',resolver]);result=self.command('gnu-host-address',['docker','logs',resolver]);self.host_ip=result.stdout.decode().split()[0]
        save(self.out/'resolver-ended.json',self.inspect(resolver))
