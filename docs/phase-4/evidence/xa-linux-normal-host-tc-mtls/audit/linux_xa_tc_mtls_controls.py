"""Re-catalog hostile TC mTLS evidence changes and require independent refusal."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from linux_xa_evidence_controls import check, load, save, write
from validate_linux_xa_tc_mtls import tc_mtls


def verify(packet):
    check(packet);tc_mtls(packet)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);parser.add_argument('scratch',type=Path);args=parser.parse_args()
    assert not args.scratch.exists() and args.scratch.resolve().drive.upper() in ['D:','E:'] and args.scratch.resolve().drive==args.packet.resolve().drive
    verify(args.packet);args.scratch.mkdir(parents=True);controls=[]
    names=['mtls_scope','plaintext_publish','fixture_digest','anonymous_listener','unapproved_pin','wrong_backend','writable_ca','old_replacement_leaf',
           'plaintext_host','plaintext_producer','altered_peer','altered_byte_count','active_workers','rejection_forwarded','unapproved_identity','anonymous_reason']
    for name in names:
        packet=args.scratch/name;shutil.copytree(args.packet,packet,copy_function=os.link);case=packet/'1.99-recover-commit'
        if name=='mtls_scope':
            path=packet/'result.json';value=load(path);value['tc_mtls']=False;save(path,value)
        elif name=='plaintext_publish':
            path=packet/'mysql-started.json';value=load(path);value['HostConfig']['PortBindings']={'8091/tcp':[{'HostIp':'0.0.0.0','HostPort':'8091'}]};save(path,value)
        elif name=='fixture_digest':
            path=packet/'tc-mtls-artifacts.json';value=load(path);value['1.99']['sha256']='0'*64;save(path,value)
        elif name in ['anonymous_listener','unapproved_pin']:
            path=case/'tc-tls-ready.json';value=load(path)
            if name=='anonymous_listener':value['client_auth_required']=False
            else:value['client_pins'].append(hashlib.sha256((packet/'tc-certificates/unapproved-client.der').read_bytes()).hexdigest())
            save(path,value)
        elif name in ['wrong_backend','writable_ca']:
            path=case/'tc-tls-running.json';value=load(path)
            if name=='wrong_backend':value['Config']['Env']=[row.replace('SEATA_TLS_BACKEND=127.0.0.1:8091','SEATA_TLS_BACKEND=127.0.0.1:8092') for row in value['Config']['Env']]
            else:next(row for row in value['Mounts'] if row['Destination']=='/seata-tc-tls')['RW']=True
            save(path,value)
        elif name=='old_replacement_leaf':
            path=case/'host-2-configuration.json';value=load(path);value['tc_tls'].update(certificate_chain_der=['/seata-tc-tls/client.der'],private_key_der='/seata-tc-tls/client.key.der');save(path,value)
        elif name=='plaintext_host':
            path=case/'observations/host-config/client.json';value=load(path);value['transport']='plaintext';save(path,value)
        elif name=='plaintext_producer':
            path=packet/'artifacts.json';value=load(path);value['1.99']['compiler_artifact']['features'].remove('transport_tls');save(path,value)
        elif name in ['altered_peer','altered_byte_count','active_workers']:
            path=case/'proxy-events.json';events=load(path)
            if name=='altered_peer':next(r for r in events if r['event']=='connected')['peer_sha256']='0'*64
            elif name=='altered_byte_count':next(r for r in events if r['event']=='closed')['upstream_bytes']+=1
            else:events[-1]['active_handlers']=1
            save(path,events);write(case/'tc-tls-native-events.jsonl',b''.join((json.dumps(r)+'\n').encode() for r in events))
        else:
            scenario='unapproved_client' if name in ['rejection_forwarded','unapproved_identity'] else 'anonymous'
            path=packet/'1.99-commit/tc-refusals'/scenario/'verified.json';value=load(path)
            if name=='rejection_forwarded':value['native_bytes_forwarded']=1
            elif name=='unapproved_identity':
                value['events']=load(packet/'1.99-commit/tc-refusals/anonymous/verified.json')['events']
            else:value['events']=[]
            save(path,value)
        save(packet/'catalog.json',{p.relative_to(packet).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'})
        try:verify(packet)
        except ValueError as error:controls.append(dict(case=name,rejected=True,reason=str(error)))
        else:raise AssertionError('TC mTLS evidence weakening accepted: '+name)
    verify(args.packet)
    (args.scratch/'result.json').write_text(json.dumps(dict(status='verified',controls=controls,whole_plan_complete=False),indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='verified',controls=len(controls))))


if __name__=='__main__':main()
