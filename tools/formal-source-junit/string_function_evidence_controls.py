"""Reject weakened original-TC evidence even after recomputing its catalog."""
import argparse,contextlib,hashlib,io,json,os,shutil
from pathlib import Path
from validate_native_sql_matrix import verify


def write(path,data):
    path.unlink();path.write_bytes(data)


def save(path,value):
    write(path,(json.dumps(value,indent=2)+'\n').encode())


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);parser.add_argument('scratch',type=Path);args=parser.parse_args()
    if args.scratch.exists() or args.scratch.resolve().drive.upper() not in ['D:','E:']:raise ValueError('Use a new D/E scratch directory')
    args.scratch.mkdir(parents=True)
    with contextlib.redirect_stdout(io.StringIO()):verify(args.packet,True)
    prefix='1.99-commit-func_lower';rows=[]
    cases=[('omit_version','Full matrix missing'),('omit_java_case','Original Druid coverage differs'),
        ('wrong_java_rows','Original Druid/JDBC result differs'),('wrong_branch','Phase identity differs'),
        ('no_atomic_witness','Atomic Undo SHA differs'),('wrong_tc_status','Independent TC rows differ'),
        ('omit_callback','Original callback missing'),('wrong_recovery_digest','Recovery history/checksum differs')]
    for name,expected in cases:
        packet=args.scratch/name;shutil.copytree(args.packet,packet,copy_function=os.link)
        if name=='omit_version':
            path=packet/'result.json';value=json.loads(path.read_bytes());value['versions']=['1.99'];save(path,value)
        elif name in ['omit_java_case','wrong_java_rows']:
            path=packet/'java-string-function-reference.json';value=json.loads(path.read_bytes())
            if name=='omit_java_case':value['cases'].pop()
            else:value['cases'][0]['rows'][0][1]=999
            save(path,value)
        elif name=='wrong_branch':
            path=packet/'1.99-commit/func_lower.held.json';value=json.loads(path.read_bytes());value['branch_id']+=1;save(path,value)
        elif name=='no_atomic_witness':
            path=packet/(prefix+'-undo.stdout');value=path.read_text().strip().split('\t');value[2]='0';write(path,('\t'.join(value)+'\n').encode())
        elif name=='wrong_tc_status':
            path=packet/(prefix+'-tc.stdout');lines=path.read_text().splitlines();row=lines[0].split('\t');row[-1]='1';lines[0]='\t'.join(row);write(path,('\n'.join(lines)+'\n').encode())
        elif name=='omit_callback':
            path=packet/'1.99-commit/proxy-events.json';value=json.loads(path.read_bytes());save(path,[row for row in value if not(row.get('event')=='wire' and row.get('direction')=='tc-to-sdk' and row.get('payload_type')==3)])
        else:
            path=packet/(prefix+'-recovery.stdout');value=path.read_text().strip().split('\t');value[-1]='0'*64;write(path,('\t'.join(value)+'\n').encode())
        save(packet/'catalog.json',dict(members=[dict(path=p.relative_to(packet).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json']))
        try:
            with contextlib.redirect_stdout(io.StringIO()):verify(packet,True)
        except ValueError as error:
            assert str(error)==expected,(name,str(error),expected)
            rows.append(dict(case=name,rejected=True,reason=str(error)))
        else:raise AssertionError('Weakened evidence accepted: '+name)
    with contextlib.redirect_stdout(io.StringIO()):verify(args.packet,True)
    (args.scratch/'result.json').write_text(json.dumps(dict(status='passed',baseline_before_after=True,controls=rows,whole_plan_complete=False),indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',controls=len(rows),report=str(args.scratch/'result.json'))))


if __name__=='__main__':main()
