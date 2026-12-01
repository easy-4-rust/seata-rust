"""GNU TCC actors: original production host API and formal journal replay."""
import json
from pathlib import Path
import shutil
from tc250_owned_service import ROOT,save,sha
from tc250_gnu_recovery_service import GnuRecoveryService,GnuActor
from tc250_gnu_service import TARGET,UBUNTU
from tc250_gnu_artifact import verify_artifact
from verify_tcc_host import journal


class GnuTccService(GnuRecoveryService):
    def build_tcc(self,version):
        alias='stable' if version=='1.99' else '1.85.0';parent=ROOT.parent
        flags=dict(CARGO_TARGET_DIR=str(parent/('.seata-linux-runtime-target' if version=='1.99' else '.seata-linux-runtime-target-185')),CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER='D:/Temp/seata-linux-cc.cmd',CC_x86_64_unknown_linux_gnu='D:/Temp/seata-linux-cc.cmd',AR_x86_64_unknown_linux_gnu=str(parent/'.seata-node-linux/zig-ar.cmd'),ZIG_GLOBAL_CACHE_DIR=str(parent/'.seata-node-linux/zig-global'),ZIG_LOCAL_CACHE_DIR=str(parent/'.seata-node-linux/zig-local'))
        if version=='1.85':flags['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS']='--sysroot='+(parent/'.seata-linux-185-sysroot').as_posix()
        compiler=self.command('rustc-'+version,['rustc','+'+alias,'-Vv']);assert ('release: '+version+'.0').encode() in compiler.stdout
        self.command('compiler-sysroot-'+version,['rustc','+'+alias,'--print','sysroot'])
        for target in ['live_tcc_host','live_tcc_journal_replay']:
            args=['cargo','+'+alias,'test','--offline','--locked','--target',TARGET,'-p','seata-mysql-rm-host','--features','tcc','--test',target,'--no-run','--message-format=json']
            build=self.command('build-'+version+'-'+target,args,extra=flags,timeout=900)
            rows=[json.loads(line) for line in build.stdout.splitlines() if line.startswith(b'{')];row,=[r for r in rows if r.get('executable') and r['target']['name']==target]
            db,=[r for r in rows if r.get('reason')=='compiler-artifact' and r['target']['name']=='seata_db_mysql'];assert row['features']==['tcc'] and 'experimental_changed_commit' not in db['features']
            source=Path(row['executable']);verify_artifact(source.read_bytes(),version);path=self.work/'artifacts'/(version+'-'+target);shutil.copyfile(source,path)
            self.artifacts[version+'-'+target]=dict(path=str(path),sha256=sha(path),compiler_artifact=row,build_label=self.commands[-1]['label'],environment=flags,toolchain_alias=alias,target=TARGET);save(self.out/'artifacts.json',self.artifacts)
        binary=self.artifacts[version+'-live_tcc_journal_replay'];name='tc250-gnu-tcc-replay-units-'+version.replace('.','-')+'-'+self.token.replace('_','-')
        self.create(name,UBUNTU,['--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532','--mount',f'type=bind,source={binary["path"]},target=/test,readonly'],['/test','--nocapture'])
        assert self.command('replay-units-wait-'+version,['docker','wait',name]).stdout.strip()==b'0'
        result=self.command('replay-units-'+version,['docker','logs',name]);assert b'test result: ok. 2 passed; 0 failed; 1 ignored;' in result.stdout

    def reopen_tcc(self,case,folder,version,state,direction):
        source=case/'host.log';records=journal(source.read_bytes());latest={}
        for row in records:latest[(row['xid'],row['branch_id'])]=row
        assert latest and len(latest)<=2 and all(r['state']==(1 if state=='Pending' else 3) and r['branch_type']==1 and r['kind']==(3 if direction=='commit' else 5) and r['data'] is not None for r in latest.values())
        replay=case/('replay-'+state.lower());replay.mkdir();shutil.copyfile(source,replay/'journal.bin')
        ledger=[dict(xid=r['xid'],branch_id=r['branch_id'],resource=r['resource'],application_data=r['data']) for r in latest.values()];save(replay/'identities.json',ledger)
        binary=self.artifacts[version+'-live_tcc_journal_replay'];name='tc250-gnu-tcc-replay-'+folder.name.replace('.','-')+'-'+state.lower()+'-'+self.token.replace('_','-')
        argv=['/test','formal_store_reopens_original_tcc_identities_without_writes','--ignored','--exact','--nocapture']
        env=dict(SEATA_TCC_REPLAY_OUT='/seata-owned-runtime',SEATA_TCC_REPLAY_STATE=state,SEATA_TCC_REPLAY_PHASE='Commit' if direction=='commit' else 'Rollback')
        options=['--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65532:65532','--mount',f'type=bind,source={binary["path"]},target=/test,readonly','--mount',f'type=bind,source={replay},target=/seata-owned-runtime']
        for key,value in sorted(env.items()):options+=['-e',key+'='+value]
        started=self.create(name,UBUNTU,options,argv);assert self.command(folder.name+'-formal-'+state.lower()+'-wait',['docker','wait',name]).stdout.strip()==b'0'
        result=self.command(folder.name+'-formal-'+state.lower(),['docker','logs',name]);assert b'test result: ok. 1 passed;' in result.stdout and sha(source)==sha(replay/'journal.bin')
        proof=json.loads((replay/'reopened.json').read_bytes());assert proof['state']==state and proof['branches']==len(ledger) and proof['bytes_unchanged'] is True
        save(folder/('formal-'+state.lower()+'.json'),dict(argv=argv,sha256=binary['sha256'],journal_sha256=sha(source),identities=ledger,result=proof,started=started,ended=self.inspect(name),environment=env,exit_code=0))
