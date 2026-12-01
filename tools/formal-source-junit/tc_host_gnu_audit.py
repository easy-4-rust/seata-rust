"""Independently audit GNU artifacts, runtime cases, PID-1 signals and physical TC state."""
import hashlib,json,re,subprocess,sys,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
BASE='50adee549d73525fb22e9db130d76e3515660ac9'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(p,n):return (p/n).read_text(encoding='utf-8')
def rows(p,n):return [line.split('\t') for line in read(p,n).splitlines()]
def decode(value):return bytes.fromhex(value).decode()
def source(p):
    entries=json.loads(read(p,'source-inputs.json'))
    with zipfile.ZipFile(p/'source-inputs.zip') as z:
        assert set(z.namelist())=={e['path'] for e in entries}
        for entry in entries:assert sha(z.read(entry['path']))==entry['sha256']==sha((ROOT/entry['path']).read_bytes())
    return len(entries)
def migration(p,version,suffix):
    values=rows(p,version+'-'+suffix+'.stdout');assert values[0][0]=='1' and values[1]==['10']
    digest=hashlib.sha256(b'seata-rust.tc-host-schema.v1')
    for name in ['001_session_store.sql','002_global_locks.sql','003_retry_schedule.sql','004_tc_ids.sql']:
        raw=(ROOT/'server/seata_server/migrations'/name).read_bytes();digest.update(len(raw).to_bytes(8,'big'));digest.update(raw)
    assert values[0][1].lower()==digest.hexdigest()
def verify(gnu,windows):
    count=source(gnu);windows_count=source(windows);result=json.loads(read(gnu,'result.json'));assert len(result['runs'])==22 and all(r['passed'] for r in result['runs']);assert result['whole_plan_complete'] is False and result['standalone_tc_complete'] is False
    assert len(result['signals'])==4 and {(r['version'],r['signal']) for r in result['signals']}=={(v,s) for v in ['1.99','1.85'] for s in ['SIGINT','SIGTERM']}
    cleanup=json.loads(read(gnu,'cleanup.json'));assert cleanup['all_removed'] and cleanup['created']==cleanup['removed']==59
    commands=json.loads(read(gnu,'commands.json'));bylabel={r['label']:r for r in commands};artifacts=json.loads(read(gnu,'artifacts.json'));outcomes=[];suite_counts={}
    for row in commands:
        if row['label'].startswith('absence-'):assert row['exit_code']!=0 and 'no such object' in read(gnu,row['label']+'.stderr').lower()
    component=json.loads(read(gnu,'gnu-185-stdlib.json'));assert component['component_sha256']=='285e105d25ebdf501341238d4c0594ecdda50ec9078f45095f793a736b1f1ac2'
    for relative,digest in component['files'].items():assert sha((Path(component['sysroot'])/relative).read_bytes())==digest
    for version in ['1.99','1.85']:
        assert ('release: '+version+'.0') in read(gnu,version+'-rustc.stdout');assert bylabel[version+'-clippy']['exit_code']==bylabel[version+'-build']['exit_code']==0
        for artifact in artifacts[version].values():
            raw=Path(artifact['path']).read_bytes();assert sha(raw)==artifact['sha256'] and raw[:6]==b'\x7fELF\x02\x01' and raw[18:20]==b'\x3e\x00';assert artifact['compiler_marker'].startswith('rustc version '+version+'.0 ')
        suites=[s for s in result['suites'] if s['version']==version];assert len(suites)==sum(a['test'] for a in artifacts[version].values());counts=[]
        for suite in suites:
            log=read(gnu,suite['label']+'.stdout')+read(gnu,suite['label']+'.stderr');match=re.search(r'test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;',log);assert match;counts.append(tuple(map(int,match.groups())))
        suite_counts[version]=dict(passed=sum(r[0] for r in counts),ignored=sum(r[1] for r in counts),executables=len(suites))
        for case in [r for r in result['runs'] if r['version']==version]:
            label=case['label'];assert bylabel[label+'-wait']['exit_code']==0 and read(gnu,label+'-wait.stdout').strip()=='0';assert 'test result: ok. 1 passed;' in read(gnu,label+'.stdout')+read(gnu,label+'.stderr');assert bylabel[version+'-'+case['test']+'-reset']['exit_code']==0
        log=read(gnu,version+'-mysql_tc_linux_crash-live.stdout');assert 'TC_GNU_SIGKILL_ORIGINAL_DECISION_UNKNOWN_TM_SAME_RM_JOURNAL_RECOVERY_VERIFIED' in log;manifest=json.loads(re.search(r'TC_LINUX_CRASH_MANIFEST (.*)',log).group(1));assert manifest['tm_unknown_outcome'] is True and manifest['signal']==9 and manifest['pending_revision']==3 and manifest['resource_actions']==1 and manifest['binary_sha256']==artifacts[version]['host']['sha256']
        physical=rows(gnu,version+'-physical.stdout');globals_=[r for r in physical if len(r)==6];revisions=[r for r in physical if len(r)==3];receipts=[r for r in physical if len(r)==4];assert len(globals_)==len(revisions)==1 and physical[-1]==['0'];row=globals_[0];payload=bytes.fromhex(row[4]);value=json.loads(payload);revision=int(row[2]);assert decode(row[3])==value['xid']==manifest['xid'];assert int(row[0])==value['transaction_id']==3 and int(row[1])==value['status']==9;assert sha(payload)==row[5].lower();assert value['application_id']=='host-tm' and value['transaction_service_group']=='host-group' and value['application_data'] is None
        assert revisions==[[row[3],row[0],row[2]]] and len(receipts)==revision and sorted(int(r[3]) for r in receipts)==list(range(1,revision+1));assert len({r[0] for r in receipts})==revision and all(len(bytes.fromhex(r[2]))==32 and decode(r[1])==manifest['xid'] for r in receipts)
        assert all(not rows(gnu,version+'-'+name+'.stdout') for name in ['branches','locks','claims'])
        task,=rows(gnu,version+'-schedule.stdout');kind,state,attempts,due,last_revision=map(int,task[1:]);assert decode(task[0])==manifest['xid'] and (kind,state,last_revision)==(1,2,revision) and attempts>=1 and due>0;assert (revision,attempts)==({'1.99':(8,2),'1.85':(6,1)}[version])
        ids=rows(gnu,version+'-ids.stdout');assert len(ids)==3 and int(ids[0][0])>4;assert [int(r[2]) for r in ids[1:]]==[3,manifest['branch_id']]==[3,4] and all(len(bytes.fromhex(r[1]))==32 for r in ids[1:]);migration(gnu,version,'schema')
        journal=(gnu/(version+'-rm.journal')).read_bytes();assert len(journal)==202
        for signal in ['SIGINT','SIGTERM']:
            record=next(r for r in result['signals'] if r['version']==version and r['signal']==signal);assert record['pid']==1 and record['exit_code']==0 and [e['event'] for e in record['events']]==['ready','stopped'];assert record['events'][0]['pid']==1
            delivery=bylabel[version+'-'+signal+'-deliver'];assert delivery['argv'][:4]==['docker','kill','--signal',signal] and delivery['exit_code']==0;assert read(gnu,version+'-'+signal+'-wait.stdout').strip()=='0'
            name=delivery['argv'][4];seen=[json.loads(read(gnu,r['label']+'.stdout'))[0] for r in commands if r['argv']==['docker','inspect',name] and r['exit_code']==0];assert seen and all(s['Config']['Labels']['seata.tc-host.gnu']==cleanup['owner'] and s['Image'].startswith('sha256:562111b88caa') and s['Path']=='/b/seata-server' for s in seen);assert any(s['State']['Running'] and s['State']['Pid']>0 for s in seen)
        outcomes.append(dict(version=version,globals=1,status=9,revision=revision,receipts=len(receipts),retry_attempts=attempts,id_receipts=2,remaining_branches=0,remaining_locks=0,journal_bytes=len(journal),journal_sha256=sha(journal)))
    win=json.loads(read(windows,'result.json'));assert len(win['runs'])==2 and all(r['passed'] for r in win['runs']);assert json.loads(read(windows,'cleanup.json'))['removed'] is True
    for version in ['1.99','1.85']:
        physical=rows(windows,version+'-physical.stdout');globals_=[r for r in physical if len(r)==6];receipts=[r for r in physical if len(r)==4];assert len(globals_)==3 and len(receipts)==15 and [(int(r[1]),int(r[2])) for r in globals_]==[(9,6),(13,6),(9,3)]
        for row in globals_:assert sha(bytes.fromhex(row[4]))==row[5].lower()
        assert all(not rows(windows,version+'-'+name+'.stdout') for name in ['branches','locks','claims']);assert rows(windows,version+'-ids.stdout')[0]==['9'];migration(windows,version,'host-schema')
    assert not subprocess.check_output(['git','diff','--name-only',BASE,'--','server/seata_server/src','crates','third_party','Cargo.toml','Cargo.lock'],cwd=ROOT).strip()
    return dict(status='TC_GNU_HOST_AUDITED',gnu_runtime_cases=22,windows_host_cases=2,pid1_signals=4,actual_sigkill_cases=2,verified_source_files=count,windows_source_files=windows_count,gnu_default=suite_counts,physical=outcomes,owned_containers_removed=cleanup['removed'],production_sources_and_dependencies_unchanged=True,whole_plan_complete=False,standalone_tc_complete=False)
def main():
    gnu=ROOT/sys.argv[1];windows=ROOT/sys.argv[2];report=verify(gnu,windows);regression={}
    for version in ['199','185']:
        regression[version]={}
        for kind in ['clippy','default','tls']:
            path=Path('D:/codex-builds')/('tc-host-gnu-windows-'+kind+'-'+version+'.log');raw=path.read_bytes();text=raw.decode(errors='replace');assert 'error:' not in text and 'FAILED' not in text
            if kind=='clippy':assert 'Finished `dev` profile' in text
            else:
                counts=re.findall(r'test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;',text);assert counts and 'Doc-tests seata_' in text;regression[version][kind]=dict(passed=sum(int(r[0]) for r in counts),ignored=sum(int(r[1]) for r in counts))
            (gnu/('verification-'+path.name)).write_bytes(raw)
    report['windows_regression']=regression
    tools=json.loads(read(gnu,'1.99-link-tools.json'));wrapper=next(r['text'] for r in tools if r['path'].endswith('.py'));zig=Path(re.search(r"zig='([^']+)'",wrapper).group(1));report['linker']=dict(path=str(zig),sha256=sha(zig.read_bytes()),version=subprocess.check_output([str(zig),'version'],env=__import__('os').environ|dict(ZIG_GLOBAL_CACHE_DIR=str(ROOT.parent/'.seata-node-linux/zig-global'),ZIG_LOCAL_CACHE_DIR=str(ROOT.parent/'.seata-node-linux/zig-local'))).decode().strip())
    save=lambda name,value:(gnu/name).write_bytes((json.dumps(value,indent=2)+'\n').encode());save('audit.json',report);save('catalog.json',[dict(path=p.relative_to(gnu).as_posix(),sha256=sha(p.read_bytes())) for p in sorted(gnu.rglob('*')) if p.is_file() and p.name!='catalog.json']);print(json.dumps(report))
if __name__=='__main__':main()
