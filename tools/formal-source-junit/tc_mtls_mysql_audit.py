"""Audit TC mTLS rejection, formal TM/RM callbacks and actual MySQL state."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib
import zipfile

ROOT=Path(__file__).resolve().parents[2]
BASE='8e41017db28b6c2087c7d822267f2ab317753a3b'


def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(packet,name):return (packet/name).read_text(encoding='utf-8')
def rows(packet,name):return [line.split('\t') for line in read(packet,name).splitlines()]
def decode(value):return bytes.fromhex(value).decode('utf-8')
def original(path):return subprocess.check_output(['git','show',BASE+':'+path],cwd=ROOT)


def verify(packet):
    result=json.loads(read(packet,'result.json'));assert len(result['runs'])==18 and all(row['passed'] for row in result['runs'])
    assert result['whole_plan_complete'] is False and result['standalone_tc_complete'] is False
    assert json.loads(read(packet,'cleanup.json'))['removed'] is True
    sources=json.loads(read(packet,'source-inputs.json'))
    with zipfile.ZipFile(packet/'source-inputs.zip') as archive:
        assert set(archive.namelist())=={row['path'] for row in sources}
        for row in sources:assert sha(archive.read(row['path']))==row['sha256']==sha((ROOT/row['path']).read_bytes())
    commands=json.loads(read(packet,'commands.json'));outcomes=[]
    for version in ['1.99','1.85']:
        assert ('rustc '+version+'.') in read(packet,'rustc-'+version+'.stdout')
        for case in ['mysql_transaction_store','mysql_commit_unknown','mysql_global_locks','mysql_lock_commit_unknown','mysql_recovery_engine','mysql_retry_scheduler','mysql_native_rm_channels','mysql_tc_request_service','mysql_tc_tls_service']:
            label=version+'-'+case
            assert next(row for row in commands if row['label']==label)['exit_code']==0
            assert next(row for row in commands if row['label']==label+'-reset')['exit_code']==0
            assert 'test result: ok. 1 passed;' in read(packet,label+'.stdout')
        assert 'TC_INBOUND_FORMAL_RM_REPORT_COMMIT_ROLLBACK_JOURNAL_IDEMPOTENCE_ROUTE_RETRY_VERIFIED' in read(packet,version+'-mysql_native_rm_channels.stdout')
        physical=rows(packet,version+'-physical.stdout');globals_=[row for row in physical if len(row)==6];versions=[row for row in physical if len(row)==3];receipts=[row for row in physical if len(row)==4]
        assert len(globals_)==len(versions)==2 and len(receipts)==12 and physical[-1]==['0']
        log=read(packet,version+'-mysql_tc_tls_service.stdout')
        assert 'TC_MTLS_CERT_REJECTION_BEFORE_IDS_FORMAL_TM_RM_CALLBACK_SHUTDOWN_VERIFIED' in log
        manifest=json.loads(re.search(r'TC_MTLS_MANIFEST (.*)',log).group(1))
        assert manifest['resource_actions']==2 and manifest['before_id']==1 and manifest['rejected_peer_ids']==0
        global_ids=[int(xid.rsplit(':',1)[1]) for xid in manifest['globals']]
        assert len(set(global_ids))==2
        expected=dict(zip(global_ids,[(9,6),(11,6)]));actual={}
        for row in globals_:
            raw=bytes.fromhex(row[4]);value=json.loads(raw)
            assert sha(raw)==row[5].lower() and value['transaction_id']==int(row[0]) and value['status']==int(row[1]) and value['xid']==decode(row[3])
            assert value['application_id']=='tls-tm' and value['transaction_service_group']=='tls-group'
            assert value['application_data'] is None and 'secret' not in raw.decode('utf-8')
            assert value['xid'] in manifest['globals']
            actual[int(row[0])]=(int(row[1]),int(row[2]))
        assert actual==expected and {int(row[1]):int(row[2]) for row in versions}=={id_:value[1] for id_,value in expected.items()}
        assert len({row[0] for row in receipts})==12 and all(len(bytes.fromhex(row[2]))==32 for row in receipts)
        assert not rows(packet,version+'-branches.stdout') and not rows(packet,version+'-locks.stdout') and not rows(packet,version+'-claims.stdout')
        tasks=rows(packet,version+'-schedule.stdout');assert len(tasks)==2
        for row in tasks:
            id_=int(decode(row[0]).rsplit(':',1)[1]);assert tuple(map(int,row[1:]))==(1,2,0,0,expected[id_][1])
        ids=rows(packet,version+'-ids.stdout');assert len(ids)==5
        assert int(ids[0][0])==8
        id_receipts={decode(row[0]):(row[1],int(row[2])) for row in ids[1:]}
        assert len(id_receipts)==4 and all(len(bytes.fromhex(row[0]))==32 for row in id_receipts.values())
        allocated=[row[1] for row in id_receipts.values()]
        assert sorted(allocated)==[4,5,6,7] and set(global_ids)<=set(allocated)
        assert max(allocated)<int(ids[0][0])
        journal=(packet/(version+'-rm.journal')).read_bytes();assert journal and len(journal)==388
        outcomes.append(dict(version=version,globals=2,receipts=12,id_receipts=4,finished_tasks=2,remaining_branches=0,remaining_locks=0,journal_bytes=len(journal),journal_sha256=sha(journal)))
    changed=subprocess.check_output(['git','diff','--name-only',BASE,'--','crates','third_party'],cwd=ROOT).decode().splitlines()
    assert not changed
    old=tomllib.loads(original('Cargo.lock').decode());new=tomllib.loads((ROOT/'Cargo.lock').read_text(encoding='utf-8'))
    package=next(package for package in new['package'] if package['name']=='seata-server');package['dependencies'].remove('tokio-rustls');package['dependencies'].remove('rcgen');assert new==old
    return dict(status='TC_MTLS_MYSQL_AUDITED',runtime_cases=18,verified_source_files=len(sources),physical=outcomes,other_client_rm_sources_unchanged=True,only_existing_tls_and_test_dependencies_added=True,owned_container_removed=True,whole_plan_complete=False,standalone_tc_complete=False)


def main():
    packet=ROOT/sys.argv[1];report=verify(packet);regression={}
    for version in ['199','185']:
        regression[version]={}
        for kind in ['clippy','clippy-default','workspace','tls']:
            path=Path('D:/codex-builds')/('tc-mtls-'+kind+'-'+version+'.log');raw=path.read_bytes();text=raw.decode('utf-8',errors='replace')
            assert 'error:' not in text and 'FAILED' not in text
            if kind.startswith('clippy'):assert 'Finished `dev` profile' in text
            else:
                counts=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',text);assert counts and 'Doc-tests seata_' in text
                regression[version][kind]=dict(passed=sum(int(row[0]) for row in counts),ignored=sum(int(row[2]) for row in counts))
                assert 'both_directions_keep_simultaneous_identical_wire_ids_separate ... ok' in text
                if kind=='tls':assert 'server_tls_configuration_requires_trust_identity_and_matching_key ... ok' in text and 'tls_advertised_identity_rejects_unspecified_and_multicast_addresses ... ok' in text
                if kind=='workspace':assert 'inflight_old_generation_and_late_reply_cannot_complete_replacement_call ... ok' in text
            (packet/('verification-'+path.name)).write_bytes(raw)
    report['regression']=regression
    (packet/'audit.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    catalog=[dict(path=p.relative_to(packet).as_posix(),sha256=sha(p.read_bytes())) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']
    (packet/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n',encoding='utf-8');print(json.dumps(report))


if __name__=='__main__':main()
