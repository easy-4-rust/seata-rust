"""Verify real TLS identities and native XA frames at the original TC boundary."""
import argparse
import hashlib
import json
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT, module
from validate_linux_xa_original_tc import load, need, sha, verify
from validate_linux_xa_environment import environment, normalized
from validate_xa_binding_retirement import retirement


def tc_mtls(out):
    result=load(out/'result.json');work=Path(result['work']);artifacts=load(out/'tc-mtls-artifacts.json')
    need(result.get('tc_mtls') is True and result['database_tls'] and result['tc_mtls_containers']==8 and result['tc_refusal_containers']==10,'XA TC mTLS scope differs')
    db=load(out/'mysql-started.json')
    need(not db['HostConfig']['PortBindings'],'Original TC plaintext port was published')
    public=out/'tc-certificates';client=sha(public/'client.der');renewed=sha(public/'renewed-client.der');unapproved=sha(public/'unapproved-client.der')
    need(len({client,renewed,unapproved})==3,'XA TC client identities are not distinct')
    material=work/'runtime/tc-tls'
    for name in ['root.der','server.der','client.der','renewed-client.der','unapproved-client.der','peer-trust-binding.bin']:
        need((material/name).read_bytes()==(public/name).read_bytes(),'XA TC public material differs')
    need(not any('.key.' in path.name or path.suffix=='.p12' for path in out.rglob('*') if path.is_file()),'XA TC evidence retained private material')
    wire=module('xa_mtls_independent_reader',ROOT/'tools/java-go-at-shared-lock/wire.py')
    totals={'accepted':0,'rejected':0,'renewed_host_registrations':0}
    for version in ['1.99','1.85']:
        artifact=artifacts[version];binary=Path(artifact['path'])
        need(binary.read_bytes()[:4]==b'\x7fELF' and sha(binary)==artifact['sha256'] and 'tls' in artifact['compiler_artifact']['features'],'Actual TC TLS fixture executable differs')
        rows=[json.loads(row) for row in (out/('sidecar-build-'+version+'.jsonl')).read_bytes().splitlines() if row.startswith(b'{')]
        need(any(row==artifact['compiler_artifact'] for row in rows),'TC TLS fixture compiler artifact missing')
        for mode in ['normal','recover']:
            for direction in ['commit','rollback']:
                label=version+'-'+(mode+'-' if mode!='normal' else '')+direction;case=out/label
                ready=load(case/'tc-tls-ready.json');state=load(case/'tc-tls-running.json');ended=load(case/'tc-tls-ended.json')
                need(ready['pid']==1 and ready['backend']=='127.0.0.1:8091' and ready['tls']=='TLS1.3' and ready['client_auth_required'] is True
                     and set(ready['client_pins'])=={client,renewed} and ready['root_sha256']==sha(public/'root.der') and ready['server_sha256']==sha(public/'server.der'),'Actual XA TC TLS listener differs')
                need(state['Image']==db_image_ubuntu() and state['State']['Running'] and state['State']['Pid']>0 and state['Config']['Labels']['seata.xa-linux.owner']==result['owner']
                     and state['HostConfig']['NetworkMode']=='container:'+db['Id'] and state['Config']['User']=='65532:65532' and state['HostConfig']['ReadonlyRootfs']
                     and state['HostConfig']['CapDrop']==['ALL'] and 'no-new-privileges' in state['HostConfig']['SecurityOpt'],'Actual XA TC TLS process/isolation differs')
                need(state['Config']['Cmd']==['/artifacts/sidecar-'+version,'--exact','owned_tc_tls_sidecar','--ignored','--nocapture']
                     and 'SEATA_TLS_BACKEND=127.0.0.1:8091' in state['Config']['Env'],'TC TLS executable/backend differs')
                mounts={row['Destination']:row for row in state['Mounts']}
                need(not mounts['/artifacts']['RW'] and not mounts['/seata-tc-tls']['RW'] and mounts['/tls-events']['RW']
                     and normalized(mounts['/seata-tc-tls']['Source'])==normalized(material)
                     and normalized(mounts['/tls-events']['Source'])==normalized(work/label/'tc-tls'),'XA TC TLS owned mounts differ')
                need(ended['Id']==state['Id'] and not ended['State']['Running'] and ended['State']['ExitCode']==0,'XA TC TLS process did not exit cleanly')
                events=load(case/'proxy-events.json');raw=[json.loads(row) for row in (case/'tc-tls-native-events.jsonl').read_bytes().splitlines()]
                need(events==raw and [row['sequence'] for row in events]==list(range(1,len(events)+1))
                     and events[-1]['event']=='stopped' and events[-1]['active_handlers']==0,'Actual TC TLS event stream/worker drain differs')
                need((work/label/'tc-tls/native-events.jsonl').read_bytes()==(case/'tc-tls-native-events.jsonl').read_bytes(),'TC TLS event source bytes differ')
                connected={r['connection']:r for r in events if r['event']=='connected'};closed={r['connection']:r for r in events if r['event']=='closed'}
                rejected=[r for r in events if r['event'] in ['handshake_rejected','identity_rejected']]
                need(set(connected)==set(closed) and not (set(connected)&{r['connection'] for r in rejected}),'TC TLS accepted/rejected/closed connections overlap')
                for connection,handshake in connected.items():
                    need(handshake['tls']=='TLS1.3' and handshake['cipher'].startswith('TLS13_') and handshake['peer_sha256'] in {client,renewed},'Actual XA TC session identity differs')
                    native=[r for r in events if r['event']=='wire' and r['connection']==connection]
                    need(native and all(handshake['sequence']<r['sequence']<closed[connection]['sequence'] and hashlib.sha256(bytes.fromhex(r['frame_hex'])).hexdigest()==r['sha256'] for r in native),'XA native frame digest/authentication order differs')
                    for direction_name,counter in [('sdk-to-tc','upstream_bytes'),('tc-to-sdk','downstream_bytes')]:
                        need(closed[connection][counter]>0 and closed[connection][counter]==sum(len(bytes.fromhex(r['frame_hex'])) for r in native if r['direction']==direction_name),'XA TLS/native byte accounting differs')
                frames=[wire.decode(r) for r in events if r['event']=='wire'];registrations=[r for r in frames if r['code']==103]
                pins=[connected[r['connection']]['peer_sha256'] for r in registrations]
                need(pins==([client,client,renewed] if mode=='recover' else [client,client]),'Original XA RM registration client certificates differ')
                tm=[r for r in frames if r['code']==101]
                need(tm and all(connected[r['connection']]['peer_sha256']==client for r in tm),'XA original TM did not use approved TLS identity')
                settings=load(case/'observations/host-config/client.json')
                need(settings['transport']=='mutual_tls' and settings['network']['endpoint']==ready['address'],'Normal XA host did not select TC mutual TLS')
                for index in range(1,3 if mode=='recover' else 2):
                    config=load(case/f'host-{index}-configuration.json');leaf='client' if index==1 else 'renewed-client'
                    need(config['tc_tls']==dict(server_name='seata.example.test',roots_der=['/seata-tc-tls/root.der'],certificate_chain_der=[f'/seata-tc-tls/{leaf}.der'],private_key_der=f'/seata-tc-tls/{leaf}.key.der'),'XA host TLS certificate generation differs')
                    host=load(case/f'host-{index}-started.json');mount=next(row for row in host['Mounts'] if row['Destination']=='/seata-tc-tls')
                    need(not mount['RW'] and normalized(mount['Source'])==normalized(material),'XA host TC credential mount differs')
                producer=load(case/'client-started.json')
                need('SEATA_TRANSPORT_TLS_MATERIAL=/seata-tc-tls' in producer['Config']['Env']
                     and 'transport_tls' in load(out/'artifacts.json')[version]['compiler_artifact']['features'],'XA producer did not enable transport TLS')
                need(all(r['native_bytes_forwarded']==0 for r in rejected),'Rejected XA TLS peer forwarded native bytes')
                if mode=='normal' and direction=='commit':
                    for scenario in ['wrong_san','wrong_root','wrong_client','unapproved_client','anonymous']:
                        folder=case/'tc-refusals'/scenario;proof=load(folder/'verified.json');failed=load(folder/'ended.json')
                        need(proof['status']=='passed' and proof['scenario']==scenario and proof['native_bytes_forwarded']==0 and proof['events']
                             and all(r in events and r['sequence']>proof['before_sequence'] and r['event'] in ['handshake_rejected','identity_rejected'] and r['native_bytes_forwarded']==0 for r in proof['events']),'XA TC refusal event evidence differs')
                        need(not failed['State']['Running'] and failed['State']['ExitCode']==(0 if scenario=='anonymous' else 1),'XA TC refusal actual exit differs')
                        if scenario=='unapproved_client':need(any(r['event']=='identity_rejected' and r['peer_sha256']==unapproved for r in proof['events']),'Unapproved same-CA XA peer was not rejected by identity')
                        if scenario=='anonymous':need(any(r.get('reason')=='missing_client_cert' for r in proof['events']),'Anonymous XA peer rejection missing')
                        else:
                            error=load(out/(label+'-tc-'+scenario+'-logs.stderr'))
                            need(error==dict(schema_version=1,event='error',stage='client_start',exit_code=1,client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False)
                                 and (folder/'journal.bin').read_bytes()==b'SRMJNL01','XA TC refusal cleanup/log differs')
                totals['accepted']+=len(connected);totals['rejected']+=len(rejected);totals['renewed_host_registrations']+=int(mode=='recover')
    return dict(status='verified',globals=8,refusals=10,**totals,whole_plan_complete=False)


def db_image_ubuntu():
    return 'sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);args=parser.parse_args()
    verify(args.packet);environment(args.packet);retirement(args.packet);print(tc_mtls(args.packet))
