"""Reject fault-specific weakenings after catalog repair, in addition to the common XA controls."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from linux_xa_evidence_controls import check, load, save, write


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);parser.add_argument('scratch',type=Path);args=parser.parse_args()
    assert not args.scratch.exists() and args.scratch.resolve().drive.upper() in ['D:','E:']
    assert args.scratch.resolve().drive==args.packet.resolve().drive
    args.scratch.mkdir(parents=True);check(args.packet)
    controls=[('modes','GNU XA fault modes differ'),('proxy_pid','Actual proxy readiness differs'),
        ('proxy_stopped','Owned proxy cleanup differs'),('summary','Actual proxy fault summary differs'),
        ('duplicate_copies','Original callback duplication differs'),('duplicate_release','Original duplicated reply release differs'),
        ('dropped_reply','Original terminal loss/connection close differs'),('retry_branch','Original fault callback identity differs'),
        ('re_registration','Actual RM re-registration differs'),('tc_logs','Original TC branch/global completion logs differ'),
        ('unknown_claim','Unknown initial XA end was treated as terminal success'),('heartbeat','Native heartbeat request/response missing'),
        ('native_replay','Original native XA sequence differs'),('physical_binding','XA protocol tables or physical binding differ')]
    rows=[]
    for name,expected in controls:
        packet=args.scratch/name;shutil.copytree(args.packet,packet,copy_function=os.link)
        duplicate=packet/'1.99-duplicate-commit';reconnect=packet/'1.99-reconnect-commit'
        if name=='modes':
            path=packet/'result.json';value=load(path);value['modes']=['normal','duplicate'];save(path,value)
        elif name=='proxy_pid':
            path=reconnect/'proxy-processes.json';value=load(path);value[0]['pid']+=1;save(path,value)
            path=reconnect/'proxy-cleanup.json';value=load(path);value[0]['pid']+=1;save(path,value)
        elif name=='proxy_stopped':
            path=reconnect/'proxy-cleanup.json';value=load(path);value[0]['stopped']=False;save(path,value)
        elif name in ['summary','duplicate_copies','duplicate_release','dropped_reply','retry_branch','re_registration','heartbeat']:
            path=(duplicate if name.startswith('duplicate') else reconnect)/'RM-frames.jsonl'
            value=[json.loads(line) for line in path.read_bytes().splitlines()]
            if name=='summary':next(r for r in value if r['event']=='summary')['faults']=0
            elif name=='duplicate_copies':next(r for r in value if r.get('action')=='duplicate_original')['delivery_count']=1
            elif name=='duplicate_release':next(r for r in value if r.get('action')=='release_original')['released_frame_hex']='00'
            elif name=='dropped_reply':
                row=next(r for r in value if r.get('action')=='drop_and_close');row['action']='forward';row['delivery_count']=1
            elif name=='retry_branch':
                dropped=next(r for r in value if r.get('action')=='drop_and_close')
                row=next(r for r in value if r.get('event')=='frame' and r.get('kind')==3 and r['connection']>dropped['connection'])
                raw=bytearray.fromhex(row['frame_hex']);header=int.from_bytes(raw[7:9],'big');length=int.from_bytes(raw[header+2:header+4],'big')
                offset=header+4+length;branch=int.from_bytes(raw[offset:offset+8],'big',signed=True);raw[offset:offset+8]=(branch+1).to_bytes(8,'big',signed=True);row['frame_hex']=raw.hex()
            elif name=='re_registration':value=[r for r in value if not(r.get('event')=='frame' and r.get('kind')==104 and r.get('connection',0)>1)]
            else:value=[r for r in value if not(r.get('event')=='frame' and r.get('kind') is None)]
            write(path,('\n'.join(json.dumps(r) for r in value)+'\n').encode())
        elif name=='tc_logs':write(reconnect/'tc-stdout.log',b'')
        elif name=='unknown_claim':
            path=reconnect/'observations/proof/original-java-xa-fault.json';value=load(path);value['finished_inferred_as_success']=True;save(path,value)
        elif name=='native_replay':
            path=packet/'1.99-reconnect-commit-native-commands.stdout';raw=path.read_bytes();line=next(r for r in raw.splitlines() if b'XA COMMIT ' in r);write(path,raw+line+b'\n')
        else:write(packet/'1.99-reconnect-commit-auxiliary.stdout',b'')
        save(packet/'catalog.json',{p.relative_to(packet).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'})
        try:check(packet)
        except ValueError as error:
            assert str(error)==expected,(name,str(error),expected)
            rows.append(dict(case=name,rejected=True,reason=str(error)))
        else:raise AssertionError('Weakened original XA fault accepted: '+name)
    check(args.packet)
    (args.scratch/'result.json').write_text(json.dumps(dict(status='passed',baseline_before_after=True,controls=rows,whole_plan_complete=False),indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',controls=len(rows),report=str(args.scratch/'result.json'))))


if __name__=='__main__':
    main()
