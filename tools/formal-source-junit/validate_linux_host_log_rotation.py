"""Bind native rolling files to original segments, finite retention and final cumulative sync."""
import hashlib,json,re,sys
from pathlib import Path
import validate_linux_rm_host_privileges as privileges
import validate_linux_rm_host_recovery as base


def verify(out):
    result=privileges.verify(out)
    scope=base.load(out/'result.json');assert scope['log_rotation'] and scope['structured_logs']
    assert 'tools/formal-source-junit/linux_host_log_rotation.py' in base.load(out/'source-inputs.json')
    observations={}
    for direction in ['commit','rollback']:
        folder=out/direction;phase=base.load(folder/'phase-held.json')
        runtime=next(Path(m['Source']) for m in base.load(folder/'two-running.json')['Mounts'] if m['Destination']=='/journal')
        for generation in ['one','two']:
            settings=base.load(folder/(generation+'-host.json'))['structured_logs']
            assert settings==dict(path=f'/journal/{generation}-events',capacity=256,maximum_record_bytes=8192,
                maximum_file_bytes=2048,records_per_sync=16,sync_interval_ms=100,shutdown_timeout_ms=5000,rotation_files=3)
            archive=folder/(generation+'-rotation');manifest=base.load(archive/'manifest.json')
            source=runtime/(generation+'-events')
            assert Path(manifest['source'])==source
            expected=base.load(folder/'killed.json')['state'] if generation=='one' else base.load(folder/'stopped.json')
            assert manifest['terminal_native_identity']==expected and not expected['State']['Running']
            assert manifest['observer_started_before_native_create'] and manifest['terminal_capture_after_native_exit']
            assert manifest['samples']>=2 and manifest['finished_monotonic_ns']>manifest['started_monotonic_ns']
            names=sorted(manifest['segments']);assert names
            numbers=[int(re.fullmatch(r'segment-(\d{20})\.jsonl',n)[1]) for n in names]
            assert numbers==list(range(1,max(numbers)+1)),'original archive has a missing segment'
            assert {p.name for p in archive.iterdir()}==set(names)|{'manifest.json'}
            retained=sorted(p.name for p in source.iterdir());assert retained==manifest['retained']
            assert retained==names[-min(3,len(names)):] and len(retained)<=3
            permissions=(out/(direction+'-'+generation+'-rotation-permissions.stdout')).read_text().splitlines()
            observed={row.rsplit(' ',3)[0]:row.rsplit(' ',3)[1:] for row in permissions}
            directory=f'/runtime/{direction}/journal/{generation}-events'
            assert observed=={directory:['700','65532','65532'],**{directory+'/'+name:['600','65532','65532'] for name in retained}}
            records=[];byte_count=0
            for name in names:
                original=(archive/name).read_bytes();entry=manifest['segments'][name]
                assert base.sha(archive/name)==entry['sha256'] and len(original)==entry['bytes']<=2048
                assert manifest['started_monotonic_ns']<=entry['first_observed_monotonic_ns']<=manifest['finished_monotonic_ns']
                assert entry['phase'] in ['after_native_exit','closed_before_new_segment']
                if name in retained:assert original==(source/name).read_bytes()
                if generation=='two' or entry['phase']=='closed_before_new_segment':assert original.endswith(b'\n')
                for secret in [b'seata-mysql-fixture-only',b'rm-host-recovery-test-token',b'jdbc:mysql:',b'BEGIN PRIVATE KEY',b'rollback_info',b'UPDATE rm_host_records']:
                    assert secret not in original
                byte_count+=len(original)
                for line in original.splitlines(keepends=True):
                    if not line.endswith(b'\n'):
                        assert generation=='one' and name==names[-1];continue
                    record=json.loads(line)
                    assert set(record)=={'fields','level','target','timestamp_unix_millis'}
                    assert record['target'] in ['seata_rm::rpc','seata_rm::callback','seata_rm::callback_write','seata_db_mysql::control','seata_db_mysql::undo']
                    fields=record['fields']
                    assert record['level'] in ['INFO','WARN'] and isinstance(record['timestamp_unix_millis'],int)
                    if 'xid' in fields:assert fields['xid']==phase['xid']
                    if 'branch_id' in fields:assert int(fields['branch_id'])==phase['branch_id']
                    for key in ['resource_sha256','resource_digest']:
                        if key in fields:assert fields[key]==hashlib.sha256(phase['resource'].encode()).hexdigest()
                    records.append(record)
            if generation=='two':
                assert len(names)>3 and len(retained)==3,'native workload did not cross retention bound'
                fields=[r['fields'] for r in records]
                assert any(f['message']=='mysql_undo_checksum_rejected' for f in fields)
                assert any(f['message']=='mysql_control_outcome' and f['operation']==direction and f['outcome']=='before_commit_error' for f in fields)
                assert any(f['message']=='rm_callback_decision' and f['branch_status']==('PhaseTwoCommitted' if direction=='commit' else 'PhaseTwoRollbacked') for f in fields)
                stopped=json.loads((out/(direction+'-second-logs.stdout')).read_bytes().splitlines()[-1])
                report=stopped['structured_logs']
                assert set(report)=={'written_records','synchronized_records','written_bytes','sync_operations'}
                assert report['written_records']==report['synchronized_records']==len(records)
                assert report['written_bytes']==byte_count and report['sync_operations']>=len(names)
                retained_bytes=sum((source/name).stat().st_size for name in retained)
                assert retained_bytes<byte_count and retained_bytes<=6144
                previous=0
                for metric_file in ['rejected.metrics','completed.metrics']:
                    text=(folder/metric_file).read_text()
                    accepted,=re.findall(r'^seata_structured_logs_accepted_total (\d+)$',text,re.M)
                    received,=re.findall(r'^seata_structured_logs_received_total (\d+)$',text,re.M)
                    assert previous<=int(accepted)<=len(records) and int(received)<=int(accepted);previous=int(accepted)
                    for reason in ['full','closed','oversize','invalid']:
                        assert f'seata_structured_logs_dropped_total{{reason="{reason}"}} 0' in text
                observations[direction]=dict(original_segments=len(names),retained_segments=len(retained),records=len(records),
                    cumulative_bytes=byte_count,retained_bytes=retained_bytes,sync_operations=report['sync_operations'])
    result.update(log_rotation='verified',actual_rotation=observations,production_capacity_certified=False,whole_plan_complete=False)
    return result


if __name__=='__main__':print(json.dumps(verify(Path(sys.argv[1]).resolve()),indent=2))
