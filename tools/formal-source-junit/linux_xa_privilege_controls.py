"""Require semantic rejection of forged separate-role XA authorization evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from linux_xa_evidence_controls import check, load, save, write
from validate_linux_xa_privileges import privileges
from validate_xa_grant_probe_queries import probe_queries


def verify(packet):
    check(packet);privileges(packet);probe_queries(packet)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);parser.add_argument('scratch',type=Path);args=parser.parse_args()
    assert not args.scratch.exists() and args.scratch.resolve().drive.upper() in ['D:','E:'] and args.scratch.resolve().drive==args.packet.resolve().drive
    verify(args.packet);args.scratch.mkdir(parents=True);controls=[]
    names=['scope','runtime_process','protocol_all','host_business','host_witness_insert','writer_admin_after_control','definer_unlocked','routine_invoker','probe_succeeded',
           'probe_root','probe_query_replaced','probe_missing','recover_positive_failed','recover_denial_missing','hidden_constraints_missing','root_producer','component_digest','metadata_calls_missing','rendered_template_changed','host_at_sql','maintenance_resource']
    for name in names:
        packet=args.scratch/name;shutil.copytree(args.packet,packet,copy_function=os.link)
        if name=='scope':
            path=packet/'result.json';value=load(path);value['least_privilege']=False;save(path,value)
        elif name in ['runtime_process','protocol_all','host_business','host_witness_insert','writer_admin_after_control']:
            user='xa_tls_writer' if name in ['runtime_process','protocol_all'] else 'host_tls_one'
            path=packet/('least-xa-1.99-writer-grants-after-control.stdout' if name=='writer_admin_after_control' else 'least-xa-1.99-grants-'+user+'.stdout')
            raw=path.read_bytes()
            if name=='runtime_process':raw+=b'GRANT PROCESS ON *.* TO `xa_tls_writer`@`%`\n'
            elif name=='protocol_all':raw=raw.replace(b'SELECT, INSERT ON `admission`.`seata_rs_xa_branch_v1`',b'ALL PRIVILEGES ON `admission`.`seata_rs_xa_branch_v1`')
            elif name=='host_business':raw+=b'GRANT SELECT ON `admission`.`xa_managed` TO `host_tls_one`@`%`\n'
            elif name=='host_witness_insert':raw+=b'GRANT INSERT ON `admission`.`seata_rs_xa_commit_witness_v1` TO `host_tls_one`@`%`\n'
            else:raw+=b'GRANT XA_RECOVER_ADMIN ON *.* TO `xa_tls_writer`@`%`\n'
            write(path,raw)
        elif name=='definer_unlocked':
            path=packet/'least-xa-definer-facts.stdout';write(path,path.read_bytes().replace(b'xa_metadata\t%\t\tY',b'xa_metadata\t%\t\tN'))
        elif name=='routine_invoker':
            path=packet/'least-xa-procedure-contract.stdout';write(path,path.read_bytes().replace(b'DEFINER',b'INVOKER'))
        elif name in ['probe_succeeded','probe_root','probe_query_replaced','probe_missing']:
            path=packet/'privileges/1.99-xa_tls_writer-probes.json';rows=load(path);row=next(r for r in rows if r['name']=='branch_identity')
            if name=='probe_succeeded':row['exit_code']=0
            elif name=='probe_root':row['argv']=[value.replace('-uxa_tls_writer','-uroot') for value in row['argv']]
            elif name=='probe_query_replaced':row['argv'][-1]='SELECT User FROM mysql.user'
            else:rows.remove(row)
            save(path,rows)
        elif name in ['recover_positive_failed','recover_denial_missing']:
            path=packet/'privileges/1.99-recover-permission-control.json';value=load(path);value['granted_exit_code' if name=='recover_positive_failed' else 'after_exit_code']=1 if name=='recover_positive_failed' else 0;save(path,value)
        elif name=='hidden_constraints_missing':
            path=packet/'permissions-1.99-observations/proof/restricted-xa-roles.json';value=load(path);value['hidden_protocol_rejections']=0;save(path,value)
        elif name=='root_producer':
            path=packet/'1.99-commit/client-started.json';value=load(path);value['Config']['Env'].remove('SEATA_XA_WRITER_USER=xa_tls_writer');save(path,value)
        elif name=='component_digest':
            path=packet/'permission-artifacts.json';value=load(path);value['1.99']['sha256']='0'*64;save(path,value)
        elif name=='metadata_calls_missing':
            path=packet/'permissions-1.99-commands.stdout';rows=[row.split(b'\t',2) for row in path.read_bytes().splitlines()]
            write(path,b'\n'.join(b'\t'.join(row) for row in rows if b'CALL `admission`.`seata_rs_at_constraint_flags_v1`' not in bytes.fromhex(row[2].decode()))+b'\n')
        elif name=='host_at_sql':
            path=packet/'1.99-commit-host-role-commands.stdout';write(path,path.read_bytes()+b'999999\tQuery\t'+b'DELETE FROM undo_log WHERE 1=0'.hex().encode()+b'\n')
        elif name=='maintenance_resource':
            path=packet/'1.99-commit/proxy-events.json';events=load(path)
            connection=next(row['connection'] for row in events if row.get('payload_type')==103)
            resource=b'jdbc:mysql://127.0.0.1:3306/admission-other';body=b'\x00o\x00'+len(resource).to_bytes(2,'big')+resource+b'\x00\x07'
            frame=bytearray(bytes.fromhex('dada010000000000100201000000270f')+body);frame[3:7]=len(frame).to_bytes(4,'big')
            sequence=events[-1]['sequence'];events[-1]['sequence']+=1
            events.insert(-1,dict(sequence=sequence,event='wire',connection=connection,direction='tc-to-sdk',id=9999,kind=2,payload_type=111,frame_hex=frame.hex(),sha256=hashlib.sha256(frame).hexdigest()));save(path,events)
        else:
            path=packet/'privileges/xa_writer_grants.sql';write(path,path.read_bytes().replace(b'GRANT SELECT, INSERT ON',b'GRANT SELECT, INSERT, UPDATE ON',1))
        save(packet/'catalog.json',{p.relative_to(packet).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'})
        try:verify(packet)
        except ValueError as error:controls.append(dict(case=name,rejected=True,reason=str(error)))
        else:raise AssertionError('XA privilege evidence weakening accepted: '+name)
    verify(args.packet)
    (args.scratch/'result.json').write_text(json.dumps(dict(status='verified',controls=controls,whole_plan_complete=False),indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='verified',controls=len(controls))))


if __name__=='__main__':main()
