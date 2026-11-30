"""Recompute catalogs after semantic weakenings; the original baseline must remain valid."""
import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import zlib
from validate_linux_xa_original_tc import load, verify
from validate_linux_xa_environment import environment


def write(path,data):
    path.unlink();path.write_bytes(data)


def save(path,value):
    write(path,(json.dumps(value,indent=2)+'\n').encode())


def check(packet):
    with contextlib.redirect_stdout(io.StringIO()):
        verify(packet);environment(packet)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet',type=Path);parser.add_argument('scratch',type=Path);args=parser.parse_args()
    assert not args.scratch.exists() and args.scratch.resolve().drive.upper() in ['D:','E:']
    assert args.scratch.resolve().drive==args.packet.resolve().drive,'Hardlink controls require the same volume'
    args.scratch.mkdir(parents=True)
    check(args.packet)
    prefix='1.99-commit';observations=[]
    controls=[('scope','GNU XA scope differs'),('prepared','Original Prepared bytes differ'),
        ('visibility','Prepared visibility or AT locks differ'),('tc_type','Original TC XA branch differs'),
        ('witness','Independent XA commit witness differs'),('native_end','Original native XA sequence differs'),
        ('callback','Original callback coverage differs'),('journal_identity','Original journal identity differs'),
        ('tc_image','Linux service image/process differs'),('jar_writable','Original Java readonly mount differs'),
        ('missing_removal','Owned container removal missing'),('elf_digest','GNU executable differs'),
        ('checkpoint','Prepared identity differs'),('protocol_tables','XA protocol tables or physical binding differ')]
    for name,expected in controls:
        packet=args.scratch/name;shutil.copytree(args.packet,packet,copy_function=os.link)
        if name=='scope':
            path=packet/'result.json';value=load(path);value['versions']=['1.99'];save(path,value)
        elif name=='prepared':
            path=packet/(prefix+'-prepared.stdout');parts=path.read_text().strip().split('\t');parts[-1]='0x00';write(path,('\t'.join(parts)+'\n').encode())
        elif name=='visibility':write(packet/(prefix+'-held-business.stdout'),b'1\t42\n')
        elif name=='tc_type':
            path=packet/(prefix+'-held-branch.stdout');write(path,path.read_bytes().replace(b'\tXA\t',b'\tAT\t'))
        elif name=='witness':
            path=packet/(prefix+'-witness.stdout');parts=path.read_text().strip().split('\t');parts[-1]='0';write(path,('\t'.join(parts)+'\n').encode())
        elif name=='native_end':
            path=packet/(prefix+'-native-commands.stdout');write(path,b'\n'.join(line for line in path.read_bytes().splitlines() if b'XA COMMIT ' not in line)+b'\n')
        elif name=='callback':
            path=packet/prefix/'proxy-events.json';save(path,[r for r in load(path) if not (r.get('event')=='wire' and r.get('payload_type')==3)])
        elif name=='journal_identity':
            path=packet/prefix/('observations/host-journal/branches.log' if load(packet/'result.json').get('normal_host') else 'observations/java-journal/branches.log');data=bytearray(path.read_bytes())
            size=int.from_bytes(data[8:12],'big');record=bytearray(data[12:12+size]);length=int.from_bytes(record[11:13],'big')
            offset=13+length;branch=int.from_bytes(record[offset:offset+8],'big',signed=True)
            record[offset:offset+8]=(branch+1).to_bytes(8,'big',signed=True)
            record[-4:]=zlib.crc32(record[:-4]).to_bytes(4,'big');data[12:12+size]=record;write(path,data)
        elif name in ['tc_image','jar_writable']:
            path=packet/'tc-started.json';value=load(path)
            if name=='tc_image':value['Image']='sha256:'+'0'*64
            else:next(m for m in value['Mounts'] if m['Destination']=='/seata-server.jar')['RW']=True
            save(path,value)
        elif name=='missing_removal':
            path=packet/'commands.json';value=load(path);save(path,[r for r in value if r['argv'][:2]!=['docker','rm']])
        elif name=='protocol_tables':
            path=packet/(prefix+'-auxiliary.stdout');write(path,b'')
        elif name=='elf_digest':
            path=packet/'artifacts.json';value=load(path);value['1.99']['sha256']='0'*64;save(path,value)
        else:
            path=packet/prefix/'checkpoint.json';value=load(path);value['branch_id']=str(int(value['branch_id'])+1);save(path,value)
        save(packet/'catalog.json',{p.relative_to(packet).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(packet.rglob('*')) if p.is_file() and p.name!='catalog.json'})
        try:check(packet)
        except ValueError as error:
            assert str(error)==expected,(name,str(error),expected)
            observations.append(dict(case=name,rejected=True,reason=str(error)))
        else:raise AssertionError('Weakened evidence accepted: '+name)
    check(args.packet)
    result=dict(status='passed',baseline_before_after=True,controls=observations,whole_plan_complete=False)
    (args.scratch/'result.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',controls=len(observations),report=str(args.scratch/'result.json'))))


if __name__=='__main__':
    main()
