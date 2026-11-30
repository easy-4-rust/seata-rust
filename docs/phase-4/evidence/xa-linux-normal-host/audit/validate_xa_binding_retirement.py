"""Join cancellation witnesses to independent MySQL Connect/ROLLBACK and original SQL bytes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from linux_xa_evidence_controls import check, load, save, write


def retirement(packet):
    result=[]
    for version in ['1.99','1.85']:
        state=load(packet/('binding-'+version+'-started.json'))
        user,=[entry.split('=',1)[1] for entry in state['Config']['Env'] if entry.startswith('SEATA_XA_CANCEL_USER=')]
        rows=[row.split(b'\t',2) for row in (packet/('binding-'+version+'-commands.stdout')).read_bytes().splitlines()]
        own={int(row[0]) for row in rows if row[1]==b'Connect' and row[2].startswith(user.encode()+b'@')}
        proof=load(packet/('binding-'+version+'-observations/proof/cancelled-xa-binding.json'))
        ids=proof['distinct_connections']
        if len(own)!=3 or len(set(ids))!=2 or not set(ids)<=own:
            raise ValueError('Cancelled binding identities do not match actual MySQL user connections')
        for connection in own:
            if not any(int(row[0])==connection and row[2]==b'ROLLBACK' for row in rows):
                raise ValueError('Cancelled binding MySQL transaction did not actually roll back')
        completed,=own-set(ids)
        commands=[row[2] for row in rows if int(row[0])==completed]
        if not any(command==b'ROLLBACK' for command in commands) or not all(any(table.encode() in command for command in commands) for table in
            ['seata_rs_xa_branch_v1','seata_rs_xa_commit_witness_v1','seata_rs_xa_prepare_evidence_v1','seata_rs_xa_guard_enrollment_v1','seata_rs_xa_session_guard_v1']):
            raise ValueError('Post-cancel binding lacks complete physical checks and rollback')
        result.append(dict(version=version,cancelled_connection_ids=ids,post_cancel_connection_id=completed,actual_connect_rollback_pairs=3))
    return result


def verify(packet):
    check(packet)
    return retirement(packet)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);parser.add_argument('--scratch',type=Path);args=parser.parse_args()
    cases=verify(args.packet);controls=[]
    if args.scratch:
        assert not args.scratch.exists() and args.scratch.resolve().drive.upper() in ['D:','E:'] and args.scratch.resolve().drive==args.packet.resolve().drive
        args.scratch.mkdir(parents=True)
        for name in ['invented_connection','wrong_user','missing_rollback','missing_post_cancel_table','typed_kind','typed_active','typed_opposite','typed_status','typed_prefix','typed_exception','typed_message','typed_budget']:
            packet=args.scratch/name;shutil.copytree(args.packet,packet,copy_function=os.link)
            proof=load(packet/'binding-1.99-observations/proof/cancelled-xa-binding.json');connection=proof['distinct_connections'][0]
            path=packet/'binding-1.99-commands.stdout';rows=[row.split(b'\t',2) for row in path.read_bytes().splitlines()]
            if name.startswith('typed_'):
                path=packet/'1.99-commit/observations/proof/original-java-xa-end-result.json';value=load(path)
                if name=='typed_kind':value['observation']['kind']='unexpected'
                elif name=='typed_active':value['metrics_after']['active']=1
                elif name=='typed_opposite':value['opposite_metrics']['observed']=1
                elif name=='typed_status':value['observation']['status_code']+=1
                elif name=='typed_prefix':value['observation']['result_code']=0
                elif name=='typed_exception':value['observation']['exception_code']+=1
                elif name=='typed_message':value['observation']['message']='forged response'
                else:value['request_timeout_ms']+=1
                save(path,value)
            elif name=='invented_connection':
                value=load(packet/'binding-1.99-observations/proof/cancelled-xa-binding.json');value['distinct_connections'][0]=max(int(row[0]) for row in rows)+1
                save(packet/'binding-1.99-observations/proof/cancelled-xa-binding.json',value)
            else:
                if name=='wrong_user':
                    for row in rows:
                        if int(row[0])==connection and row[1]==b'Connect':row[2]=b'other-user@localhost on admission using TCP/IP'
                elif name=='missing_rollback':rows=[row for row in rows if not(int(row[0])==connection and row[2]==b'ROLLBACK')]
                else:
                    completed=cases[0]['post_cancel_connection_id']
                    rows=[row for row in rows if not(int(row[0])==completed and b'seata_rs_xa_session_guard_v1' in row[2])]
                write(path,b'\n'.join(b'\t'.join(row) for row in rows)+b'\n')
            save(packet/'catalog.json',{p.relative_to(packet).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'})
            try:verify(packet)
            except ValueError as error:controls.append(dict(case=name,rejected=True,reason=str(error)))
            else:raise AssertionError('Binding cancellation evidence weakening accepted: '+name)
        verify(args.packet)
    report=dict(status='verified',cases=cases,controls=controls,whole_plan_complete=False)
    if args.scratch:(args.scratch/'result.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report))
