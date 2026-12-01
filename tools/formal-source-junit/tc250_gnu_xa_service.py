"""GNU XA host and original Prepared producer build provenance."""
import json
from pathlib import Path
import shutil
from tc250_owned_service import ROOT,save,sha
from tc250_gnu_service import TARGET
from tc250_gnu_artifact import verify_artifact
from tc250_gnu_recovery_service import GnuRecoveryService


class GnuXaService(GnuRecoveryService):
    def build_xa(self,version):
        alias='stable' if version=='1.99' else '1.85.0';parent=ROOT.parent
        flags=dict(CARGO_TARGET_DIR=str(parent/('.seata-linux-runtime-target' if version=='1.99' else '.seata-linux-runtime-target-185')),CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER='D:/Temp/seata-linux-cc.cmd',CC_x86_64_unknown_linux_gnu='D:/Temp/seata-linux-cc.cmd',AR_x86_64_unknown_linux_gnu=str(parent/'.seata-node-linux/zig-ar.cmd'),ZIG_GLOBAL_CACHE_DIR=str(parent/'.seata-node-linux/zig-global'),ZIG_LOCAL_CACHE_DIR=str(parent/'.seata-node-linux/zig-local'))
        if version=='1.85':flags['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS']='--sysroot='+(parent/'.seata-linux-185-sysroot').as_posix()
        compiler=self.command('rustc-'+version,['rustc','+'+alias,'-Vv']);assert ('release: '+version+'.0').encode() in compiler.stdout
        self.command('compiler-sysroot-'+version,['rustc','+'+alias,'--print','sysroot'])
        for package,target,features,binary in [('seata-mysql-rm-host','seata-mysql-rm-host','xa',True),('seata-db-mysql','live_xa_host_producer','xa',False)]:
            args=['cargo','+'+alias,'build' if binary else 'test','--offline','--locked','--target',TARGET,'-p',package]
            if features:args+=['--features',features]
            if not binary:args+=['--test',target,'--no-run']
            build=self.command('build-'+version+'-'+target,[*args,'--message-format=json'],extra=flags,timeout=900)
            rows=[json.loads(line) for line in build.stdout.splitlines() if line.startswith(b'{')];row,=[r for r in rows if r.get('executable') and r['target']['name']==target]
            source=Path(row['executable']);verify_artifact(source.read_bytes(),version)
            if binary:
                db,=[r for r in rows if r.get('reason')=='compiler-artifact' and r['target']['name']=='seata_db_mysql'];assert 'experimental_changed_commit' not in db['features'] and row['features']==['xa']
            path=self.work/'artifacts'/(version+'-'+target);shutil.copyfile(source,path)
            self.artifacts[version+'-'+target]=dict(path=str(path),sha256=sha(path),compiler_artifact=row,build_label=self.commands[-1]['label'],environment=flags,toolchain_alias=alias,target=TARGET)
            save(self.out/'artifacts.json',self.artifacts)
