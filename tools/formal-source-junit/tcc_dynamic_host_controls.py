"""Reject dynamic-host semantic corruptions after recomputing every evidence digest."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import uuid
import zlib
from verify_linux_tcc_host import verify,wire


def save(path,value):
    path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def frame(row,payload):
    original=bytes.fromhex(row['frame_hex']);head=int.from_bytes(original[7:9],'big')
    raw=bytearray(original[:head]+payload);raw[3:7]=len(raw).to_bytes(4,'big')
    row.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())


def run(out):
    result=json.loads((out/'result.json').read_bytes());mode=result['context_report']
    if mode not in ['immediate','delayed']:raise ValueError('Actual context updates required')
    baseline=verify(out);root=Path('E:/codex-builds')/('tcc-dynamic-controls-'+uuid.uuid4().hex[:12]);root.mkdir()
    case_name='199-commit-normal'
    def wire_change(folder,kind):
        path=folder/case_name/'proxy-events.json';rows=json.loads(path.read_bytes())
        if kind=='missing':
            row=next(r for r in rows if r.get('direction')=='sdk-to-tc' and r.get('payload_type')==13);rows.remove(row)
        elif kind=='status':
            row=next(r for r in rows if r.get('direction')=='sdk-to-tc' and r.get('payload_type')==13)
            raw=bytes.fromhex(row['frame_hex']);head=int.from_bytes(raw[7:9],'big');body=bytearray(raw[head:]);n=int.from_bytes(body[2:4],'big');body[4+n+8]=2;frame(row,body)
        elif kind=='ack':
            row=next(r for r in rows if r.get('direction')=='tc-to-sdk' and r.get('payload_type')==14);rows.remove(row)
        else:
            row=next(r for r in rows if r.get('direction')=='tc-to-sdk' and r.get('payload_type')==3 and wire.decode(r)['resource']=='tcc-host-reporting')
            branch=next(b for b in json.loads((folder/case_name/'tried.json').read_bytes())['branches'] if b['resource_id']=='tcc-host-reporting')
            raw=bytes.fromhex(row['frame_hex']);head=int.from_bytes(raw[7:9],'big');decoded=wire.decode(row);current=decoded['application_data'].encode();original=branch['application_data'].encode()
            payload=raw[head:-(len(current)+4)]+len(original).to_bytes(4,'big')+original;frame(row,payload)
        save(path,rows)
    def journal_change(folder):
        path=folder/case_name/'host.log';data=path.read_bytes();at=8;parts=[data[:8]]
        branch=next(b for b in json.loads((folder/case_name/'tried.json').read_bytes())['branches'] if b['resource_id']=='tcc-host-reporting')
        while at<len(data):
            size=struct.unpack('>I',data[at:at+4])[0];at+=4;raw=data[at:at+size];at+=size
            old=branch['application_data'].encode();new=branch['reported_application_data'].encode()
            if raw[9:-4].endswith(old):
                body=raw[:-4-(len(old)+4)]+len(new).to_bytes(4,'big')+new;raw=body+struct.pack('>I',zlib.crc32(body))
            parts.extend([len(raw).to_bytes(4,'big'),raw])
        path.write_bytes(b''.join(parts))
    def precision(folder):
        for name in ['tried.json','completed.json']:
            path=folder/case_name/name;value=json.loads(path.read_bytes());b=next(b for b in value['branches'] if b['resource_id']=='tcc-host-reporting')
            b['reported_versions'][-1]=b['reported_versions'][-1].replace('1.23000000000000000000000000001','1.23')
            b['reported_application_data']=b['reported_versions'][-1];save(path,value)
    def drop_version(folder):
        path=folder/(case_name+'-context.stdout');rows=path.read_text().splitlines();path.write_text('\n'.join(rows[:-1])+'\n')
    variants=[
        ('missing-report',lambda p:wire_change(p,'missing'),'Dynamic registered report population differs'),
        ('wrong-report-status',lambda p:wire_change(p,'status'),'Dynamic registered report identity/data differs'),
        ('missing-report-ack',lambda p:wire_change(p,'ack'),'Original dynamic report acknowledgement missing'),
        ('stale-callback-parameters',lambda p:wire_change(p,'stale'),'Original callback data changed'),
        ('latest-in-original-journal',journal_change,'GNU durable original branch history differs'),
        ('rounded-precision',precision,'Dynamic context precision/value changed'),
        ('missing-ledger-version',drop_version,'Original reporting context ledger missing'),
        ('stale-business-result',lambda p:(p/(case_name+'-business.stdout')).write_text('1\t14\n2\t14\n'),'Physical business terminal differs'),
    ]
    outcomes=[]
    for name,mutate,reason in variants:
        target=root/name;shutil.copytree(out,target);mutate(target)
        save(target/'catalog.json',[dict(path=p.relative_to(target).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(target.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        try:verify(target)
        except ValueError as error:
            if str(error)!=reason:raise RuntimeError(name+': '+str(error)) from error
            outcomes.append(dict(name=name,rejected=True,reason=str(error),catalog_recomputed=True))
        else:raise RuntimeError('Corrupt dynamic evidence accepted: '+name)
        # 只压缩本次新建的自有证据副本，保留全部原字节和可复查文件。
        if not target.resolve().is_relative_to(Path('E:/codex-builds').resolve()):raise ValueError('Invalid control root')
        compressed=subprocess.run(['compact','/C','/S:'+str(target),'/I','/Q'],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        if compressed.returncode:raise RuntimeError('Owned control compression failed')
    value=dict(context_report=mode,baseline=baseline,controls=outcomes,rejected=len(outcomes),retained_work=str(root));save(root/'result.json',value);return value


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('evidence',type=Path)
    print(json.dumps(run(parser.parse_args().evidence),sort_keys=True))
