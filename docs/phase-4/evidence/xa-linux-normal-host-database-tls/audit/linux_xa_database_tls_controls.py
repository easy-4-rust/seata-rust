"""Reject TLS evidence weakenings after recomputing the complete packet catalog."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from linux_xa_evidence_controls import load, save, write, check
from validate_linux_xa_database_tls import database_tls


def verify(packet):
    check(packet)
    database_tls(packet)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);parser.add_argument('scratch',type=Path);args=parser.parse_args()
    assert not args.scratch.exists() and args.scratch.resolve().drive.upper() in ['D:','E:'] and args.scratch.resolve().drive==args.packet.resolve().drive
    verify(args.packet);args.scratch.mkdir(parents=True);controls=[]
    names=['tls_scope','server_policy','server_runtime','writable_certificate','plaintext_session','empty_cipher','missing_replacement','leaked_session',
           'host_insecure','producer_plaintext','refusal_contacted_tc','refusal_stage','wrong_root_input','private_material']
    for name in names:
        packet=args.scratch/name;shutil.copytree(args.packet,packet,copy_function=os.link)
        if name=='tls_scope':
            path=packet/'result.json';value=load(path);value['database_tls']=False;save(path,value)
        elif name=='server_policy':write(packet/'mysql-tls-policy.stdout',b'0\tTLSv1.3\nhost_tls_one\tX509\nhost_tls_two\tX509\n')
        elif name in ['server_runtime','writable_certificate']:
            path=packet/'mysql-started.json';value=load(path)
            if name=='server_runtime':value['Config']['Cmd'].remove('--require-secure-transport=ON')
            else:next(row for row in value['Mounts'] if row['Destination']=='/seata-tls')['RW']=True
            save(path,value)
        elif name in ['plaintext_session','empty_cipher','missing_replacement']:
            path=packet/'1.99-recover-commit-host-tls-sessions.stdout';rows=[row.split(b'\t') for row in path.read_bytes().splitlines()]
            if name=='missing_replacement':rows=[row for row in rows if row[1]!=b'host_tls_two']
            elif name=='plaintext_session':rows[0][2]=b''
            else:rows[0][3]=b''
            write(path,b'\n'.join(b'\t'.join(row) for row in rows)+b'\n')
        elif name=='leaked_session':write(packet/'1.99-commit-host-tls-closed.stdout',b'123\thost_tls_one\n')
        elif name=='host_insecure':
            path=packet/'1.99-commit/host-1-configuration.json';value=load(path);value['database']['tls']={'mode':'insecure_loopback'};save(path,value)
        elif name=='producer_plaintext':
            path=packet/'1.99-commit/client-started.json';value=load(path);value['Config']['Env'].remove('SEATA_JAVA_MYSQL_TLS=/seata-tls');save(path,value)
        elif name in ['refusal_contacted_tc','refusal_stage']:
            path=packet/'tls-refusals/1.99-tls-wrong_root/result.json';value=load(path)
            if name=='refusal_contacted_tc':value['tc_contacted']=True
            else:value['error']['stage']='database_binding'
            save(path,value)
        elif name=='wrong_root_input':
            path=packet/'tls-refusals/1.99-tls-wrong_root/host.json';value=load(path);value['database']['tls']['ca_pem']='/seata-tls/ca.pem';save(path,value)
        else:(packet/'forged-client.key.pem').write_bytes(b'fixture-private-material-marker')
        save(packet/'catalog.json',{p.relative_to(packet).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'})
        try:verify(packet)
        except ValueError as error:controls.append(dict(case=name,rejected=True,reason=str(error)))
        else:raise AssertionError('XA TLS evidence weakening accepted: '+name)
    verify(args.packet)
    (args.scratch/'result.json').write_text(json.dumps(dict(status='verified',controls=controls,whole_plan_complete=False),indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='verified',controls=len(controls))))


if __name__=='__main__':main()
