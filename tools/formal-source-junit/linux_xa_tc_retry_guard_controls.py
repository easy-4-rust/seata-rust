"""Reject attempts to hide or weaken the explicit experimental TC overlay."""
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
    for name in ['undeclared','unmodified_claim','writable','wrong_digest','wrong_patch','unrelated_class','not_loaded','loader_path']:
        packet=args.scratch/name;shutil.copytree(args.packet,packet,copy_function=os.link)
        if name in ['undeclared','unmodified_claim']:
            path=packet/'result.json';value=load(path)
            if name=='undeclared':value['tc_retry_guard']=False
            else:value['unmodified_TC_gate_passed']=True
            save(path,value)
        elif name in ['writable','loader_path']:
            path=packet/'tc-started.json';value=load(path)
            if name=='writable':next(m for m in value['Mounts'] if m['Destination']=='/tc-retry-guard.jar')['RW']=True
            else:value['Config']['Cmd']=[arg for arg in value['Config']['Cmd'] if not arg.startswith('-Dloader.path=')]
            save(path,value)
        elif name=='not_loaded':write(packet/'tc-retry-class-load.log',b'')
        else:
            path=packet/'tc-retry-guard-binding.json';value=load(path)
            if name=='wrong_digest':value['jar_sha256']='0'*64
            elif name=='wrong_patch':value['patch_sha256']='0'*64
            else:value['classes']['unrelated.class']='0'*64
            save(path,value)
        save(packet/'catalog.json',{p.relative_to(packet).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'})
        try:check(packet)
        except ValueError as error:rows.append(dict(case=name,rejected=True,reason=str(error)))
        else:raise AssertionError('Experimental profile weakening accepted: '+name)
    check(args.packet)
    (args.scratch/'result.json').write_text(json.dumps(dict(status='passed',baseline_before_after=True,controls=rows,whole_plan_complete=False),indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',controls=len(rows),report=str(args.scratch/'result.json'))))


if __name__=='__main__':main()
