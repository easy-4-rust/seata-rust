"""Recompute evidence catalogs while weakening early-event invariants."""
import argparse,contextlib,hashlib,io,json,os,shutil
from pathlib import Path
from verify_host_windows import verify


def save(path,value):
    path.unlink();path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['green','red','scratch']:parser.add_argument(name,type=Path)
    args=parser.parse_args()
    if args.scratch.exists() or args.scratch.resolve().drive.upper() not in ['D:','E:']:raise ValueError('Use a new D/E scratch directory')
    args.scratch.mkdir(parents=True)
    verify(args.green,args.red)
    cases=[('late_first_event','First event was not sent before poll'),('wrong_second_kind','Cancel reuse event order differs'),
        ('different_pid','Owned console delivery differs'),('wrong_binary','Test binary differs'),
        ('visible_console','Hidden isolated console differs'),('cancel_not_reused','Completion assertion differs'),
        ('wrong_compiler','Compiler version differs'),('omit_version','OS case coverage differs')]
    rows=[]
    for name,expected in cases:
        packet=args.scratch/name;shutil.copytree(args.green,packet,copy_function=os.link)
        result=json.loads((packet/'result.json').read_bytes());row=result['cases'][0]
        folder=packet/(row['version']+'-'+str(row['event']))
        if name=='late_first_event':row['deliveries'][0]['after_ns']=row['poll_release_ns']+1
        elif name=='wrong_second_kind':row['deliveries'][1]['event']=row['event']
        elif name=='different_pid':row['deliveries'][0]['pid']+=1
        elif name=='wrong_binary':row['binary_sha256']='0'*64
        elif name=='visible_console':row['hidden_console']=False
        elif name=='cancel_not_reused':
            path=folder/'completed.json';value=json.loads(path.read_bytes());value['cancelled_wait_reused']=False;save(path,value)
        elif name=='wrong_compiler':
            path=packet/(row['version']+'-rustc.stdout');path.unlink();path.write_bytes(b'rustc 1.70.0 unrelated')
        else:result['cases'].pop()
        save(folder/'observed.json',row);save(packet/'result.json',result)
        save(packet/'catalog.json',{p.relative_to(packet).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in packet.rglob('*') if p.is_file() and p.name!='catalog.json'})
        try:verify(packet,args.red)
        except ValueError as error:
            assert str(error)==expected,(name,str(error),expected)
            rows.append(dict(case=name,rejected=True,reason=str(error)))
        else:raise AssertionError('Weakened evidence accepted: '+name)
    verify(args.green,args.red)
    (args.scratch/'result.json').write_text(json.dumps(dict(status='passed',baseline_before_after=True,controls=rows,whole_plan_complete=False),indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',controls=len(rows),report=str(args.scratch/'result.json'))))


if __name__=='__main__':main()
