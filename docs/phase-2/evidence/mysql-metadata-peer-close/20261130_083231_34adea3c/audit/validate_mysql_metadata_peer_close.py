"""Audit original QUIT ownership, real session lifetime and selected failure modes."""
import hashlib,json,subprocess,sys,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
BASE='1dffb0978c6a7356002bc5f9059ccd5edca0b2d3'
def load(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def verify(out):
    members={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'}
    assert load(out/'catalog.json')==members
    frozen=load(out/'source-inputs.json')
    required=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','--',
        'Cargo.toml','Cargo.lock','crates','third_party'],cwd=ROOT).decode().splitlines()
    assert set(required).issubset(frozen)
    assert {'third_party/sqlx_mysql/peer-close.patch','third_party/sqlx_mysql/src/connection/mod.rs',
        'crates/seata_db_mysql/tests/mysql_metadata_peer_close.rs'}.issubset(frozen)
    with zipfile.ZipFile(out/'source-inputs.zip') as archive:
        assert set(archive.namelist())==set(frozen)
        for path,digest in frozen.items():
            assert hashlib.sha256(archive.read(path)).hexdigest()==digest
            actual=out/'runner.py' if path=='tools/formal-source-junit/mysql_metadata_peer_close.py' else ROOT/path
            assert sha(actual)==digest,path
    result=load(out/'result.json');mode=result['mode'];version=result['Rust']
    assert result['status']=='passed' and result['native_exit']==0 and version in ['1.99','1.85']
    assert (out/'compiler.stdout').read_text(encoding='utf-8').startswith('rustc '+version+'.0 ')
    commands={row['label']:row for row in load(out/'commands.json')}
    assert all(row['exit_code']==0 for name,row in commands.items() if not name.startswith('ready-'))
    assert commands['build']['argv'][:3]==['cargo','+'+version+'.0','test']
    process=load(out/'client-process.json');binary=Path(process['argv'][0])
    assert binary.drive.upper()=='E:' and sha(binary)==process['binary_sha256']
    assert binary.read_bytes().startswith(b'MZ')
    assert process['argv'][1:]==['metadata_close_waits_for_original_server_eof','--exact','--ignored','--nocapture']
    assert b'test result: ok. 1 passed;' in (out/'client.stdout').read_bytes()
    connected=load(out/'observations/connected.json');held=load(out/'observations/held.json');closed=load(out/'observations/closed.json')
    assert connected['pid']==process['pid'] and connected['mode']==held['mode']==mode
    assert connected['server_connection_id']==held['server_connection_id']>0
    assert held['server_session_alive']==1 and closed['server_session_remaining']==0
    assert (out/'independent-session-closed.stdout').read_bytes().strip()==b'0'
    tuple_=load(out/'original-tuple.json');actual,=load(out/'tcp-established.stdout')
    assert actual==tuple_ and actual['OwningProcess']==process['pid'] and actual['State']==5
    assert actual['LocalAddress']==actual['RemoteAddress']=='127.0.0.1' and actual['RemotePort']==connected['proxy_port']
    if (out/'native-tcp-api.json').exists():
        api=load(out/'native-tcp-api.json')
        assert api['api']=='GetExtendedTcpTable' and api['dll']=='iphlpapi.dll'
        assert (api['address_family'],api['table_class'],api['row_bytes'])==(2,5,24)
        assert api['established']==[actual] and api['after_close']==load(out/'tcp-after-close.stdout')
        assert api['established_filter']==dict(pid=process['pid'],remote_port=actual['RemotePort'],state=5)
        assert api['closed_filter']==dict(local_port=actual['LocalPort'],remote_port=actual['RemotePort'])
        assert 'tools/formal-source-junit/windows_tcp_table.py' in frozen
    else:assert '-State Established' in commands['tcp-established']['argv'][-1]
    assert result['held']==held and result['closed']==closed
    if mode in ['pass','extra','deadline','default','pool','pool-active']:
        assert held['barrier'] and held['completed_before_release']==(mode in ['default','pool-active']) and held['quit_hex']=='0100000001'
    else:assert not held['barrier'] and held['completed_before_release'] is None and held['quit_hex'] is None
    assert closed['outcome']=={'pass':'closed','extra':'unexpected_data_rejected','deadline':'cancelled',
        'tls':'closed_tls','active':'active_transaction_rejected_and_rolled_back','default':'closed_default',
        'pool':'closed_pool','pool-active':'active_fast_closed_and_rolled_back'}[mode]
    if mode=='tls':assert connected['tls_cipher'].startswith('TLS_')
    else:assert connected['tls_cipher'] is None
    if mode in ['pass','tls','pool']:
        assert not any(row['StateName']=='TimeWait' for row in load(out/'tcp-after-close.stdout'))
    if mode=='default':assert any(row['StateName']=='TimeWait' for row in load(out/'tcp-after-close.stdout'))
    if mode in ['active','pool-active']:
        assert load(out/'observations/business.json')['rows']==0
        assert (out/'independent-business-rollback.stdout').read_bytes().strip()==b'0'
    running,=load(out/'running.stdout');stopped,=load(out/'stopped.stdout')
    cleanup_identity,=load(out/'cleanup-identity.stdout')
    assert cleanup_identity['Id']==running['Id'] and cleanup_identity['Image']==running['Image']
    assert running['Id']==stopped['Id'] and running['State']['Running'] and not stopped['State']['Running']
    assert running['Image']=='sha256:a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902'
    assert running['Config']['Labels']['seata.peer-close'] in running['Name']
    assert load(out/'cleanup.json')['owned_container_removed']
    manifest=load(ROOT/'third_party/sqlx_mysql/upstream-manifest.json');changed={r['path']:r['sha256'] for r in manifest['modified']}
    assert set(changed)=={'Cargo.toml','src/lib.rs','src/connection/auth.rs','src/connection/mod.rs','src/connection/establish.rs'}
    for row in manifest['members']:assert sha(ROOT/'third_party/sqlx_mysql'/row['path'])==changed.get(row['path'],row['sha256'])
    for path in ['third_party/sqlx_mysql/src/connection/auth.rs','third_party/sqlx_mysql/Cargo.toml','Cargo.lock']:
        assert subprocess.check_output(['git','show',BASE+':'+path],cwd=ROOT)==(ROOT/path).read_bytes()
    old=subprocess.check_output(['git','show',BASE+':third_party/sqlx_mysql/src/connection/mod.rs'],cwd=ROOT)
    new=(ROOT/'third_party/sqlx_mysql/src/connection/mod.rs').read_bytes()
    anchor=b'    fn close_hard('
    assert old[old.index(anchor):]==new[new.index(anchor):], 'hard-close and remaining driver methods changed'
    establish=(ROOT/'third_party/sqlx_mysql/src/connection/establish.rs').read_bytes()
    assert b'peer_eof_close: false' in establish
    return dict(status='passed',Rust=version,mode=mode,physical_session_closed=True,original_tuple_observed=True,
                authentication_bytes_unchanged=True,hard_close_bytes_unchanged=True)


if __name__=='__main__':print(json.dumps(verify(Path(sys.argv[1]).resolve()),indent=2))
