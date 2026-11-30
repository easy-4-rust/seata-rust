"""Check real TCC mTLS handshakes, pinned peers, native byte counts and refusals."""
import argparse
import hashlib
import json
from pathlib import Path
from verify_linux_tcc_security import verify as security
from verify_linux_tcc_host import need,sha,UBUNTU
from verify_tcc_host import wire


def verify(out,full=True):
    totals=security(out,full);load=lambda p:json.loads(p.read_bytes());result=load(out/'result.json')
    need(result.get('tc_mtls') is True and result['report_fault'] in ['report_lost','report_cancel','report_reject'],'TCC TC mTLS scope differs')
    db=load(out/'mysql-started.json');need(not db['HostConfig']['PortBindings'],'Original TC plaintext port published')
    public=out/'tc-certificates';first=sha(public/'client.der');renewed=sha(public/'renewed-client.der');unapproved=sha(public/'unapproved-client.der');need(len({first,renewed,unapproved})==3,'TCC TC peer certificates not distinct')
    need(not any('.key.' in p.name or p.suffix=='.p12' for p in out.rglob('*') if p.is_file()),'Public evidence contains TC private material')
    accepted=rejected=refusals=renewals=tm_reconnections=rm_reconnections=renewed_connections=unit_components=0
    for version in result['versions']:
        artifact=load(out/'artifacts.json')['sidecar-'+version];need('tls' in artifact['compiler_artifact']['features'],'TLS sidecar not explicitly compiled')
        rows=[json.loads(line) for line in (out/('sidecar-build-'+version+'.jsonl')).read_bytes().splitlines() if line.startswith(b'{')];need(artifact['compiler_artifact'] in rows,'Sidecar compiler artifact missing')
        units=load(out/(version+'-report-fault-components.json'))
        need(len(units)==3 and {r['test'] for r in units}=={'lost_response_requires_matching_original_request_and_acknowledgement','cancellation_holds_real_success_until_external_release','clear_rejection_gates_request_and_preserves_original_response'},'GNU frame-fault component matrix missing')
        for row in units:
            need(row['stopped']['State']['ExitCode']==0 and not row['stopped']['State']['Running'] and row['started']['Image']==UBUNTU and row['started']['Config']['Cmd'][0]=='/artifacts/fault-unit-'+version and b'test result: ok. 1 passed;' in (out/('fault-component-result-'+row['name']+'.stdout')).read_bytes(),'GNU original-frame fault unit did not execute')
        unit_components+=3
        for direction in result['directions']:
            for mode in result['modes']:
                case=out/('-'.join([version,direction,mode]));ready=load(case/'tc-tls-ready.json');state=load(case/'tc-tls-running.json');ended=load(case/'tc-tls-ended.json')
                need(ready['pid']==1 and ready['backend']=='127.0.0.1:8091' and ready['tls']=='TLS1.3' and ready['client_auth_required'] is True and set(ready['client_pins'])=={first,renewed} and ready['root_sha256']==sha(public/'root.der') and ready['server_sha256']==sha(public/'server.der'),'TCC TC TLS listener identity differs')
                need(state['Image']==UBUNTU and state['State']['Running'] is True and state['State']['Pid']>0 and state['HostConfig']['NetworkMode']=='container:'+db['Id'] and state['Config']['User']=='65532:65532' and state['HostConfig']['ReadonlyRootfs'] is True and state['HostConfig']['CapDrop']==['ALL'] and 'no-new-privileges' in state['HostConfig']['SecurityOpt'] and state['Config']['Cmd'][0]=='/artifacts/sidecar-'+version,'TC TLS listener sandbox differs')
                need(not ended['State']['Running'] and ended['State']['ExitCode']==0,'TC TLS listener did not drain')
                events=load(case/'proxy-events.json');need([r['sequence'] for r in events]==list(range(1,len(events)+1)) and events[-1]['event']=='stopped' and events[-1]['active_handlers']==0,'TC TLS event continuity/drain differs')
                connected={r['connection']:r for r in events if r['event']=='connected'};closed={r['connection']:r for r in events if r['event']=='closed'};denied=[r for r in events if r['event'] in ['handshake_rejected','identity_rejected']]
                need(set(connected)==set(closed) and not(set(connected)&{r['connection'] for r in denied}) and all(r['native_bytes_forwarded']==0 for r in denied),'Rejected TC TLS connection forwarded native data')
                for number,handshake in connected.items():
                    need(handshake['tls']=='TLS1.3' and handshake['cipher'].startswith('TLS13_') and handshake['peer_sha256'] in {first,renewed},'Accepted TC TLS peer/version differs')
                    frames=[r for r in events if r['event']=='wire' and r['connection']==number]
                    need(all((r['action'],r['delivery_count']) in [('forward',1),('drop_and_close',0)] for r in frames),'TC fault frame delivery accounting missing')
                    need(frames and all(handshake['sequence']<r['sequence']<closed[number]['sequence'] for r in frames),'Native frames escaped accepted TLS lifetime')
                    for flow,counter in [('sdk-to-tc','upstream_bytes'),('tc-to-sdk','downstream_bytes')]:need(closed[number][counter]==sum(len(bytes.fromhex(r['frame_hex']))*r['delivery_count'] for r in frames if r['direction']==flow) and closed[number][counter]>0,'TC TLS byte accounting differs')
                decoded=[wire.decode(r) for r in events if r['event']=='wire'];rm=[r for r in decoded if r['code']==103];tm=[r for r in decoded if r['code']==101]
                rm_connections=list(dict.fromkeys(r['connection'] for r in rm))
                pins=[connected[number]['peer_sha256'] for number in rm_connections]
                originals=sum(pin==first for pin in pins);recovered=sum(pin==renewed for pin in pins)
                need(originals>=2 and pins==[first]*originals+[renewed]*recovered and (recovered>=1 if mode=='recover' else recovered==0) and all(len([r for r in rm if r['connection']==number])==2 and {r['resource'] for r in rm if r['connection']==number}=={'tcc-host-static','tcc-host-reporting'} for number in rm_connections),'TCC RM registration certificates differ')
                rm_reconnections+=len(rm_connections)-(3 if mode=='recover' else 2);renewed_connections+=recovered
                tm_connections=[r['connection'] for r in tm]
                need(tm and len(set(tm_connections))==len(tm_connections) and all(connected[number]['peer_sha256']==first for number in tm_connections) and not(set(tm_connections)&set(rm_connections)),'TCC TM did not use pinned mTLS')
                need(set(connected)==set(tm_connections)|set(rm_connections),'Accepted TC TLS connection lacks exact RM/TM registration')
                tm_reconnections+=len(tm_connections)-1
                binding=load(case/'producer-tc-tls.json');need(bytes(binding['peer_trust_binding'])==(public/'peer-trust-binding.bin').read_bytes(),'TCC producer trust binding differs')
                client=load(case/'client.json');need(client['transport']=='mutual_tls' and client['network']['endpoint']==ready['address'],'TCC host did not select actual TLS endpoint')
                for filename,pin,leaf in [('producer-started.json',first,'client.der'),('host-container-started.json',first,'client.der')]+([('recovered-container-started.json',renewed,'renewed-client.der')] if mode=='recover' else []):
                    actor=load(case/filename);mounts=actor['Mounts'];mount=next(r for r in mounts if r['Destination']=='/seata-tc-tls');folder=Path(mount['Source'])
                    need(not mount['RW'] and {p.name for p in folder.iterdir()}=={'root.der','client.der','client.key.der'} and sha(folder/'client.der')==pin and sha(folder/'root.der')==sha(public/'root.der') and not any(r['Destination']=='/seata-tc-other' for r in mounts),'TCC actor received other TC private credentials')
                for path in (case/'tc-refusals').glob('*/verified.json'):
                    proof=load(path);scenario=proof['scenario'];proof_events=proof['events'];need(proof_events and all(r in events and r['sequence']>proof['before_sequence'] and r['event'] in ['handshake_rejected','identity_rejected'] and r['native_bytes_forwarded']==0 for r in proof_events),'TC refusal not bound to zero-forward events')
                    need(proof['native_bytes_forwarded']==0 and proof['ended']['State']['ExitCode']==0 and not proof['ended']['State']['Running'],'TC refusal actor did not complete')
                    if scenario=='unapproved_client':need(any(r['event']=='identity_rejected' and r['peer_sha256']==unapproved for r in proof_events),'Same-root unapproved peer admitted')
                    if scenario=='anonymous':need(any(r.get('reason')=='missing_client_cert' for r in proof_events),'Anonymous client certificate not refused')
                    else:
                        need(proof['error']==dict(schema_version=1,event='error',stage='client_start',exit_code=1,client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False) and (path.parent/'journal.bin').read_bytes()==b'SRMJNL01','TC refusal crossed TCC registration/journal boundary')
                    refusals+=1
                if direction==result['directions'][0] and mode==result['modes'][0]:need({p.parent.name for p in (case/'tc-refusals').glob('*/verified.json')}=={'wrong_san','wrong_root','wrong_client','unapproved_client','anonymous'},'TC refusal matrix missing')
                fault_stats=load(case/'tc-report-fault-statistics.json');fault=result['report_fault']
                need(fault_stats['fault']==fault and fault_stats['report_responses_dropped']==int(fault!='report_reject') and fault_stats['requests_gated']==int(fault=='report_reject'),'Original-frame sidecar fault counts differ')
                need('SEATA_TCC_REPORT_FAULT='+fault in state['Config']['Env'] and 'SEATA_TCC_REPORT_CONTROL_DIR=/seata-owned-runtime' in state['Config']['Env'],'TC sidecar did not select actual original-frame fault')
                accepted+=len(connected);rejected+=len(denied);renewals+=int(mode=='recover')
    return dict(totals,tc_tls_accepted=accepted,tc_tls_rejected=rejected,tc_tls_refusals=refusals,renewed_host_registrations=renewals,tm_tls_reconnections=tm_reconnections,rm_tls_reconnections=rm_reconnections,renewed_rm_connections=renewed_connections,frame_fault_unit_components=unit_components,full_security_gate=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('evidence',type=Path);parser.add_argument('--partial',action='store_true');args=parser.parse_args();print(json.dumps(verify(args.evidence,not args.partial),sort_keys=True))
