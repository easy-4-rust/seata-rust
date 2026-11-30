"""Re-catalog actual interruption evidence mutations and require semantic rejection."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from linux_xa_evidence_controls import check, load, save, write


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);parser.add_argument('scratch',type=Path)
    args=parser.parse_args()
    assert not args.scratch.exists() and args.scratch.resolve().drive.upper() in ['D:','E:']
    assert args.scratch.resolve().drive==args.packet.resolve().drive
    check(args.packet);args.scratch.mkdir(parents=True)
    controls=['stop_mode','stop_command','pid_not_changed','client_restarted','anchor_pid','db_identity','data_mount',
        'uuid','prepared','branch','global','auxiliary','end_before_ready','native_before_missing','native_replay','tc_logs']
    rows=[]
    for name in controls:
        packet=args.scratch/name;shutil.copytree(args.packet,packet,copy_function=os.link)
        case=packet/'1.99-crash-commit';prefix='1.99-crash-commit-'
        if name=='stop_mode':
            path=case/'database-stopped.json';value=load(path);value['State']['ExitCode']=0;save(path,value)
        elif name=='stop_command':
            path=packet/'commands.json';value=load(path);row=next(row for row in value if row['label']==prefix+'database-stop');row['argv'][3]='TERM';save(path,value)
        elif name in ['pid_not_changed','client_restarted','anchor_pid','db_identity','data_mount']:
            path=case/'database-after.json';value=load(path)
            if name=='pid_not_changed':value['mysql']['State']['Pid']=load(case/'database-before.json')['mysql']['State']['Pid']
            elif name=='client_restarted':value['client']['State']['Pid']+=1
            elif name=='anchor_pid':value['anchor']['State']['Pid']+=1
            elif name=='db_identity':value['mysql']['Id']+='-other'
            else:next(m for m in value['mysql']['Mounts'] if m['Destination']=='/var/lib/mysql')['Source']+='-other'
            save(path,value)
        elif name in ['uuid','prepared','branch','global','auxiliary']:
            suffix={'uuid':'uuid','prepared':'prepared','branch':'branch','global':'global','auxiliary':'auxiliary'}[name]
            path=packet/(prefix+suffix+'-after-restart.stdout');write(path,b'altered-original-state\n')
        elif name=='end_before_ready':
            path=case/'post-restart-proxy-events.json';value=load(path);end=next(row for row in load(case/'proxy-events.json') if row.get('payload_type') in [7,9]);value.append(end);save(path,value)
        elif name=='native_before_missing':
            path=packet/(prefix+'native-before-restart.stdout');write(path,b'\n'.join(row for row in path.read_bytes().splitlines() if b'XA PREPARE ' not in row)+b'\n')
        elif name=='native_replay':
            path=packet/(prefix+'native-commands.stdout');raw=path.read_bytes();line=next(row for row in raw.splitlines() if b'XA COMMIT ' in row);write(path,raw+line+b'\n')
        else:write(case/'tc-stdout.log',b'')
        save(packet/'catalog.json',{p.relative_to(packet).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'})
        try:check(packet)
        except ValueError as error:rows.append(dict(case=name,rejected=True,reason=str(error)))
        else:raise AssertionError('Database fault evidence weakening accepted: '+name)
    check(args.packet)
    (args.scratch/'result.json').write_text(json.dumps(dict(status='passed',baseline_before_after=True,controls=rows,whole_plan_complete=False),indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',controls=len(rows),report=str(args.scratch/'result.json'))))


if __name__=='__main__':
    main()
