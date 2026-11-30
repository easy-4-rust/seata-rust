"""Reject weakened packaged-host evidence after recomputing its catalog."""
import argparse,contextlib,hashlib,io,json,os,re,shutil
from pathlib import Path
from validate_sdk_host_runtime import verify


def save(path,value):
    path.unlink();path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def recatalog(packet):
    save(packet/'catalog.json',{p.relative_to(packet).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in packet.rglob('*') if p.is_file() and p.name!='catalog.json'})


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);parser.add_argument('scratch',type=Path);args=parser.parse_args()
    if args.scratch.exists() or args.scratch.resolve().drive.upper() not in ['D:','E:']:raise ValueError('Use a new D/E scratch directory')
    args.scratch.mkdir(parents=True)
    with contextlib.redirect_stdout(io.StringIO()):verify(args.packet)
    baseline=args.scratch/'baseline'/args.packet.name;shutil.copytree(args.packet,baseline,copy_function=os.link)
    with contextlib.redirect_stdout(io.StringIO()):verify(baseline)
    cases=['foreign_asset_path','wrong_source_commit','wrong_host_identity','lost_grant_renderer_origin',
        'foreign_runtime_mount','wrong_process_name','missing_permission_probe','changed_checksum']
    rows=[]
    for name in cases:
        packet=args.scratch/name/args.packet.name;shutil.copytree(args.packet,packet,copy_function=os.link)
        if name in ['foreign_asset_path','wrong_source_commit','wrong_host_identity']:
            path=packet/'sdk-deployment.json';value=json.loads(path.read_bytes())
            if name=='foreign_asset_path':next(iter(value['used_assets'].values()))['path']='E:/unrelated/asset.sql'
            elif name=='wrong_source_commit':value['source_commit']='0'*40
            else:value['host']['sha256']='0'*64
            save(path,value)
        elif name=='lost_grant_renderer_origin':
            path=packet/'privileges/template-sources.json';value=json.loads(path.read_bytes());value.pop();save(path,value)
        elif name=='foreign_runtime_mount':
            path=packet/'commit/one-running.json';value=json.loads(path.read_bytes());next(m for m in value['Mounts'] if m['Destination']=='/runtime')['Source']='E:/unrelated/runtime';save(path,value)
        elif name=='wrong_process_name':
            path=packet/'commit-one-linux-sockets.stdout';value=path.read_text();value=re.sub(r'^1 \([^)]+\)', '1 (unrelated)',value,count=1);path.unlink();path.write_text(value)
        elif name=='missing_permission_probe':
            path=packet/'privileges/host_tls_two-probes.json';value=json.loads(path.read_bytes());value.pop();save(path,value)
        else:
            path=packet/'commit/phase-held.json';value=json.loads(path.read_bytes());value['checksum']='0'*64;save(path,value)
        recatalog(packet)
        try:
            with contextlib.redirect_stdout(io.StringIO()):verify(packet)
        except (ValueError,AssertionError) as error:rows.append(dict(case=name,rejected=True,error_type=type(error).__name__,reason=str(error)))
        else:raise AssertionError('Weakened runtime evidence accepted: '+name)
    with contextlib.redirect_stdout(io.StringIO()):verify(args.packet)
    (args.scratch/'result.json').write_text(json.dumps(dict(status='passed',baseline_before_after=True,relocated_baseline=True,controls=rows,whole_plan_complete=False),indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',controls=len(rows),report=str(args.scratch/'result.json'))))


if __name__=='__main__':main()
