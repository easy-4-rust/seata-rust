"""Re-catalog normal-host/cancellation evidence mutations and require rejection."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from linux_xa_evidence_controls import check, load, save, write


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);parser.add_argument('scratch',type=Path);args=parser.parse_args()
    assert not args.scratch.exists() and args.scratch.resolve().drive.upper() in ['D:','E:'] and args.scratch.resolve().drive==args.packet.resolve().drive
    check(args.packet);args.scratch.mkdir(parents=True);rows=[]
    names=['mode_selection','host_digest','host_feature','host_image','config_writable','journal_readonly','at_config','health_restart',
        'missing_unhealthy','kill_not_observed','pending_missing','initial_callback_identity','producer_handled','stop_failed','cancel_same_connection','binding_write','binding_missing_coverage','binding_rollback']
    for name in names:
        packet=args.scratch/name;shutil.copytree(args.packet,packet,copy_function=os.link)
        case=packet/'1.99-recover-commit'
        if name=='mode_selection':
            path=packet/'result.json';value=load(path);value['normal_host']=False;save(path,value)
        elif name in ['host_digest','host_feature']:
            path=packet/'host-artifacts.json';value=load(path)
            if name=='host_digest':value['1.99']['sha256']='0'*64
            else:value['1.99']['compiler_artifact']['features']=[]
            save(path,value)
        elif name in ['host_image','config_writable','journal_readonly']:
            path=case/'host-1-started.json';value=load(path)
            if name=='host_image':value['Image']='sha256:'+'0'*64
            else:next(m for m in value['Mounts'] if m['Destination']==('/runtime' if name=='config_writable' else '/journal'))['RW']=name=='config_writable'
            save(path,value)
        elif name=='at_config':
            path=case/'observations/host-config/host.json';value=load(path);value['transaction_mode']='at';save(path,value)
        elif name=='health_restart':
            path=case/'host-damaged.json';value=load(path);value['State']['Pid']+=1;save(path,value)
        elif name=='missing_unhealthy':
            path=case/'probe-requests.json';save(path,[row for row in load(path) if not row['label'].startswith('damaged-ready-')])
        elif name=='kill_not_observed':
            path=case/'host-killed.json';value=load(path);value['State']['ExitCode']=0;save(path,value)
        elif name=='pending_missing':write(case/'pending-before-kill.bin',b'SRMJNL01')
        elif name=='initial_callback_identity':
            path=case/'proxy-events.json';value=load(path);row=next(row for row in value if row.get('payload_type')==3)
            raw=bytearray.fromhex(row['frame_hex']);head=int.from_bytes(raw[7:9],'big');length=int.from_bytes(raw[head+2:head+4],'big');offset=head+4+length
            branch=int.from_bytes(raw[offset:offset+8],'big',signed=True);raw[offset:offset+8]=(branch+1).to_bytes(8,'big',signed=True)
            row['frame_hex']=raw.hex();row['sha256']=hashlib.sha256(raw).hexdigest();save(path,value)
        elif name=='producer_handled':write(case/'observations/producer-journal/branches.log',b'SRMJNL01fake')
        elif name=='stop_failed':
            path=case/'host-final.json';value=load(path);value['State']['ExitCode']=1;save(path,value)
        elif name=='cancel_same_connection':
            path=packet/'binding-1.99-observations/proof/cancelled-xa-binding.json';value=load(path);value['distinct_connections'][1]=value['distinct_connections'][0];save(path,value)
        elif name=='binding_missing_coverage':
            path=packet/'binding-1.99-observations/proof/readonly-xa-binding.json';value=load(path);value['missing_table_rejections']=4;save(path,value)
        elif name=='binding_write':
            path=packet/'binding-1.99-commands.stdout';raw=path.read_bytes();write(path,raw+raw.split(b'\t',1)[0]+b'\tQuery\tCOMMIT\n')
        else:
            path=packet/'binding-1.99-commands.stdout';write(path,b'\n'.join(row for row in path.read_bytes().splitlines() if not row.endswith(b'\tROLLBACK'))+b'\n')
        save(packet/'catalog.json',{p.relative_to(packet).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'})
        try:check(packet)
        except ValueError as error:rows.append(dict(case=name,rejected=True,reason=str(error)))
        else:raise AssertionError('Normal XA host weakening accepted: '+name)
    check(args.packet)
    (args.scratch/'result.json').write_text(json.dumps(dict(status='passed',baseline_before_after=True,controls=rows,whole_plan_complete=False),indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',controls=len(rows),report=str(args.scratch/'result.json'))))


if __name__=='__main__':main()
