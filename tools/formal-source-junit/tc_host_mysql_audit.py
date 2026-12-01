"""Audit independent TC host processes, initialization, timeout recovery and reopen."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib
import zipfile

ROOT=Path(__file__).resolve().parents[2]
BASE='4203f7dff0362f4f407c63738dbc9ddd6f84516b'


def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(packet,name):return (packet/name).read_text(encoding='utf-8')
def rows(packet,name):return [line.split('\t') for line in read(packet,name).splitlines()]
def decode(value):return bytes.fromhex(value).decode('utf-8')
def original(path):return subprocess.check_output(['git','show',BASE+':'+path],cwd=ROOT)


def verify(packet):
    result=json.loads(read(packet,'result.json'));assert len(result['runs'])==20 and all(row['passed'] for row in result['runs'])
    assert result['whole_plan_complete'] is False and result['standalone_tc_complete'] is False
    assert json.loads(read(packet,'cleanup.json'))['removed'] is True
    sources=json.loads(read(packet,'source-inputs.json'))
    with zipfile.ZipFile(packet/'source-inputs.zip') as archive:
        assert set(archive.namelist())=={row['path'] for row in sources}
        for row in sources:assert sha(archive.read(row['path']))==row['sha256']==sha((ROOT/row['path']).read_bytes())
    commands=json.loads(read(packet,'commands.json'));outcomes=[]
    for version in ['1.99','1.85']:
        assert ('rustc '+version+'.') in read(packet,'rustc-'+version+'.stdout')
        for case in ['mysql_transaction_store','mysql_commit_unknown','mysql_global_locks','mysql_lock_commit_unknown','mysql_recovery_engine','mysql_retry_scheduler','mysql_native_rm_channels','mysql_tc_request_service','mysql_tc_tls_service','mysql_tc_host']:
            label=version+'-'+case
            assert next(row for row in commands if row['label']==label)['exit_code']==0
            assert next(row for row in commands if row['label']==label+'-reset')['exit_code']==0
            assert 'test result: ok. 1 passed;' in read(packet,label+'.stdout')
        assert 'TC_INBOUND_FORMAL_RM_REPORT_COMMIT_ROLLBACK_JOURNAL_IDEMPOTENCE_ROUTE_RETRY_VERIFIED' in read(packet,version+'-mysql_native_rm_channels.stdout')
        physical=rows(packet,version+'-physical.stdout');globals_=[row for row in physical if len(row)==6];versions=[row for row in physical if len(row)==3];receipts=[row for row in physical if len(row)==4]
        assert len(globals_)==len(versions)==3 and len(receipts)==15 and physical[-1]==['0']
        log=read(packet,version+'-mysql_tc_host.stdout')
        assert 'TC_HOST_REAL_PROCESS_MIGRATION_FORMAL_TLS_TM_RM_TIMEOUT_STOP_REOPEN_VERIFIED' in log
        manifest=json.loads(re.search(r'TC_HOST_MANIFEST (.*)',log).group(1))
        assert manifest['background_failure_rejected'] is True and manifest['resource_actions']==2 and manifest['before_reopen_id']==7 and len(bytes.fromhex(manifest['binary_sha256']))==32
        global_ids=[int(xid.rsplit(':',1)[1]) for xid in manifest['globals']]
        assert len(set(global_ids))==3
        expected=dict(zip(global_ids,[(9,6),(13,6),(9,3)]));actual={}
        for row in globals_:
            raw=bytes.fromhex(row[4]);value=json.loads(raw)
            assert sha(raw)==row[5].lower() and value['transaction_id']==int(row[0]) and value['status']==int(row[1]) and value['xid']==decode(row[3])
            assert value['application_id']=='host-tm' and value['transaction_service_group']=='host-group'
            assert value['application_data'] is None and 'secret' not in raw.decode('utf-8')
            assert value['xid'] in manifest['globals']
            actual[int(row[0])]=(int(row[1]),int(row[2]))
        assert actual==expected and {int(row[1]):int(row[2]) for row in versions}=={id_:value[1] for id_,value in expected.items()}
        assert len({row[0] for row in receipts})==15 and all(len(bytes.fromhex(row[2]))==32 for row in receipts)
        assert not rows(packet,version+'-branches.stdout') and not rows(packet,version+'-locks.stdout') and not rows(packet,version+'-claims.stdout')
        tasks=rows(packet,version+'-schedule.stdout');assert len(tasks)==3
        for row in tasks:
            id_=int(decode(row[0]).rsplit(':',1)[1]);kind,state,attempts,due,revision=map(int,row[1:]);assert (kind,state,revision)==(1,2,expected[id_][1])
            if id_==global_ids[1]:assert attempts==1 and due>0
            else:assert attempts==0 and due==0
        ids=rows(packet,version+'-ids.stdout');assert len(ids)==6
        assert int(ids[0][0])==9
        id_receipts={decode(row[0]):(row[1],int(row[2])) for row in ids[1:]}
        assert len(id_receipts)==5 and all(len(bytes.fromhex(row[0]))==32 for row in id_receipts.values())
        allocated=[row[1] for row in id_receipts.values()]
        assert sorted(allocated)==[3,4,5,6,8] and set(global_ids)<=set(allocated)
        assert max(allocated)<int(ids[0][0])
        schema=rows(packet,version+'-host-schema.stdout');assert len(schema)==2 and schema[0][0]=='1' and schema[1]==['10']
        migration=hashlib.sha256(b'seata-rust.tc-host-schema.v1')
        for name in ['001_session_store.sql','002_global_locks.sql','003_retry_schedule.sql','004_tc_ids.sql']:
            raw=(ROOT/'server/seata_server/migrations'/name).read_bytes();migration.update(len(raw).to_bytes(8,'big'));migration.update(raw)
        assert schema[0][1].lower()==migration.hexdigest()
        journal=(packet/(version+'-rm.journal')).read_bytes();assert journal and len(journal)==392
        outcomes.append(dict(version=version,globals=3,receipts=15,id_receipts=5,finished_tasks=3,remaining_branches=0,remaining_locks=0,journal_bytes=len(journal),journal_sha256=sha(journal)))
    changed=subprocess.check_output(['git','diff','--name-only',BASE,'--','crates','third_party'],cwd=ROOT).decode().splitlines()
    assert not changed
    old=tomllib.loads(original('Cargo.lock').decode());new=tomllib.loads((ROOT/'Cargo.lock').read_text(encoding='utf-8'))
    assert new==old
    return dict(status='TC_HOST_MYSQL_AUDITED',runtime_cases=20,verified_source_files=len(sources),physical=outcomes,other_client_rm_sources_unchanged=True,dependency_versions_and_edges_unchanged=True,owned_container_removed=True,whole_plan_complete=False,standalone_tc_complete=False)


def main():
    packet=ROOT/sys.argv[1];report=verify(packet);regression={}
    for version in ['199','185']:
        regression[version]={}
        for kind in ['clippy','clippy-default','workspace','tls']:
            path=Path('D:/codex-builds')/('tc-host-'+kind+'-'+version+'.log');raw=path.read_bytes();text=raw.decode('utf-8',errors='replace')
            assert 'error:' not in text and 'FAILED' not in text
            if kind.startswith('clippy'):assert 'Finished `dev` profile' in text
            else:
                counts=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',text);assert counts and 'Doc-tests seata_' in text
                regression[version][kind]=dict(passed=sum(int(row[0]) for row in counts),ignored=sum(int(row[2]) for row in counts))
                assert 'both_directions_keep_simultaneous_identical_wire_ids_separate ... ok' in text
                if kind=='tls':assert 'false_watch_updates_do_not_stop_the_host ... ok' in text and 'host_configuration_is_strict_bounded_and_redacted ... ok' in text and 'server_tls_configuration_requires_trust_identity_and_matching_key ... ok' in text and 'tls_advertised_identity_rejects_unspecified_and_multicast_addresses ... ok' in text
                if kind=='workspace':assert 'inflight_old_generation_and_late_reply_cannot_complete_replacement_call ... ok' in text
            (packet/('verification-'+path.name)).write_bytes(raw)
    report['regression']=regression
    (packet/'audit.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    catalog=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p.read_bytes())) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']
    (packet/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n',encoding='utf-8');print(json.dumps(report))


if __name__=='__main__':main()
