"""Independently audit real EFBIG before the original TM reply is forwarded."""
import hashlib,json,re,sys
from pathlib import Path
import validate_linux_rm_host_recovery as base


def verify(out):
    result=base.verify(out)
    profile=base.load(out/'result.json')
    assert profile['startup_io_probe'] and not profile['expect_startup_io_red']
    commands=base.load(out/'commands.json')
    for direction in ['commit','rollback']:
        folder=out/direction
        running=base.load(folder/'io-running.json');stopped=base.load(folder/'io-stopped.json')
        assert running['State']['Running'] and running['State']['Pid']>0
        assert running['Id']==stopped['Id']
        assert stopped['State']['ExitCode']==1 and not stopped['State']['OOMKilled']
        assert not stopped['State']['Running']
        assert running['Config']['User']=='65532:65532'
        config=running['HostConfig']
        assert config['ReadonlyRootfs'] and config['CapDrop']==['ALL']
        assert 'no-new-privileges:true' in config['SecurityOpt']
        assert dict((x['Name'],(x['Soft'],x['Hard'])) for x in config['Ulimits'])['fsize']==(0,0)
        mounts={m['Destination']:m for m in running['Mounts']}
        assert not mounts['/runtime']['RW'] and not mounts['/b']['RW']
        assert mounts['/journal/branches.log']['RW'] and mounts['/log-out']['RW']
        kernel=(out/(direction+'-io-kernel.stdout')).read_text()
        assert re.search(r'Max file size\s+0\s+0\s+bytes',kernel)
        assert re.search(r'Uid:\s+65532\s+65532\s+65532\s+65532',kernel)
        assert re.search(r'CapEff:\s+0+\b',kernel) and re.search(r'NoNewPrivs:\s+1',kernel)
        assert int(re.search(r'SigIgn:\s+([0-9a-f]+)',kernel)[1],16)&(1<<24)
        events=base.load(folder/'proxy-events.json')
        held,=[e for e in events if e['event']=='tm_reply_held']
        released,=[e for e in events if e['event']=='tm_reply_released']
        forwarded,=[e for e in events if e['event']=='tm_reply_forwarded']
        assert held['sequence']<released['sequence']<forwarded['sequence']
        frame=bytes.fromhex(held['frame_hex'])
        assert hashlib.sha256(frame).hexdigest()==held['sha256']==released['sha256']==forwarded['sha256']
        head=int.from_bytes(frame[7:9],'big');assert int.from_bytes(frame[head:head+2],'big')==102
        assert held['connection']==released['connection']==forwarded['connection']
        tm=[e for e in events if e['event']=='wire' and e['connection']==held['connection']]
        assert [e['payload_type'] for e in tm if e['sequence']<released['sequence']]==[101,102]
        assert [e['payload_type'] for e in tm if e['direction']=='sdk-to-tc']==[101]
        # 原 TC 可向同应用的新 TM 通道投递前代的 End 响应；保留原消息且不允许探针发起新事务。
        assert all(e['payload_type'] in [101,102,8,10] for e in tm)
        registrations=[e for e in events if e.get('payload_type')==104]
        assert len(registrations)==4
        probe=registrations[2]['connection']
        assert probe!=held['connection']
        callbacks=[e for e in events if e.get('payload_type') in [4,6] and e['connection']==probe]
        assert callbacks and all(held['sequence']<e['sequence']<released['sequence'] for e in callbacks)
        error=json.loads((out/(direction+'-io-logs.stderr')).read_bytes())
        assert error['event']=='error' and error['stage']=='structured_log_worker' and error['exit_code']==1
        assert error['structured_logs_cleanup_failed']
        assert not any(error[k] for k in ['client_cleanup_failed','database_cleanup_failed','metrics_cleanup_failed'])
        io=error['structured_log_io']
        assert set(io)=={'stage','kind','os_error','observed_unix_millis','received_records','written_records',
                         'synchronized_records','written_bytes','current_record_may_be_partial'}
        assert io['stage'] in ['write','flush'] and io['os_error']==27
        assert io['received_records']>0 and io['current_record_may_be_partial']
        assert io['written_records']==io['synchronized_records']==io['written_bytes']==0
        clock=int((out/(direction+'-io-release-clock.stdout')).read_bytes())
        assert 0<io['observed_unix_millis']<clock==released['linux_unix_millis']
        for label in ['before-logs','held-logs','logs']:
            assert (out/(direction+'-io-'+label+'.stdout')).read_bytes()==b''
        assert (folder/'io-events.jsonl').read_bytes()==b''
        assert (folder/'io-pending-journal.bin').read_bytes()==(folder/'pending-journal.bin').read_bytes()
        assert (out/(direction+'-io-file-mode.stdout')).read_bytes().strip()==b'600 65532 65532'
        io_result=base.load(folder/'io-result.json')
        assert io_result['status']=='passed' and io_result['pid']==running['State']['Pid']
        assert io_result['control'][1:]==['0','0','1',base.load(folder/'phase-held.json')['checksum'].upper()]
        name=running['Name'].lstrip('/')
        assert not any(c['argv'][:3] in [['docker','kill',name],['docker','stop',name]] for c in commands)
        assert not any(c['argv'][:2]==['docker','kill'] and name in c['argv'] for c in commands)
        settings=base.load(Path(mounts['/runtime']['Source'])/direction/'io-host.json')
        assert settings['structured_logs']['maximum_file_bytes']==8388608
        assert settings['database']['user']=='startup_io_host'
        closed=[c for c in commands if c['label'].startswith(direction+'-io-closed-')]
        assert closed and (out/(closed[-1]['label']+'.stdout')).read_bytes().strip()==b'0'
    result.update(real_efbig_before_ready=2,original_tm_replies_held=2)
    return result


if __name__=='__main__':
    print(json.dumps(verify(Path(sys.argv[1]).resolve()),indent=2))
