"""Semantic corruption checks for the actual report-loss/normal-host matrix."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import uuid
from verify_linux_tcc_report_loss_host import verify
from verify_tcc_host import wire


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def run(out,control_root=Path("E:/codex-builds"),verifier=None):
    check=verifier or verify
    baseline=check(out)
    control_root=Path(control_root).resolve()
    if control_root not in [Path('D:/codex-builds').resolve(),Path('E:/codex-builds').resolve()]:raise ValueError('Invalid owned control root')
    rejected=json.loads((out/'result.json').read_bytes()).get('report_fault')=='report_reject'
    root=control_root/('tcc-report-loss-controls-'+uuid.uuid4().hex[:12]);root.mkdir()
    case='199-rollback-normal'
    def evidence(folder,kind):
        path=folder/case/'proxy-events.json';rows=json.loads(path.read_bytes())
        if kind=='delivered':
            row=next(r for r in rows if r.get('payload_type')==14);row['delivery_count']=1;row['action']='forward'
            if rejected:
                raw=bytes.fromhex(row['frame_hex']);head=int.from_bytes(raw[7:9],'big');raw=bytearray(raw[:head]+b'\x00\x0e\x01\x00');raw[3:7]=len(raw).to_bytes(4,'big');row.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())
        elif kind=='replayed':
            row=next(r for r in rows if r.get('payload_type')==13);rows.append(row.copy())
        else:
            row=next(r for r in rows if r.get('payload_type')==5 and wire.decode(r)['resource']=='tcc-host-reporting')
            branch=next(b for b in json.loads((folder/case/'tried.json').read_bytes())['branches'] if b['resource_id']=='tcc-host-reporting')
            frame=bytes.fromhex(row['frame_hex']);head=int.from_bytes(frame[7:9],'big');current=wire.decode(row)['application_data'].encode();original=branch['reported_application_data' if rejected else 'application_data'].encode()
            raw=bytearray(frame[:head]+frame[head:-(len(current)+4)]+len(original).to_bytes(4,'big')+original);raw[3:7]=len(raw).to_bytes(4,'big')
            row.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest())
        save(path,rows)
    def typed(folder):
        path=folder/case/'tried.json';row=json.loads(path.read_bytes());row['report_error_unknown']=not row['report_error_unknown'];save(path,row)
    def fence(folder):
        path=folder/(case+'-fence.stdout');lines=path.read_text().splitlines()
        for index,line in enumerate(lines):
            columns=line.split('\t')
            if bytes.fromhex(columns[2]).decode()=='tcc-host-reporting':columns[-1]='3';lines[index]='\t'.join(columns)
        path.write_text('\n'.join(lines)+'\n')
    def commit(folder):
        path=folder/(case+'-queries.stdout');lines=path.read_text().splitlines()
        thread=next(line.split('\t')[0] for line in lines if line.split('\t')[1]=='Execute' and bytes.fromhex(line.split('\t')[2])==b'INSERT INTO tcc_managed(id,v) VALUES(2,7)')
        index=next(i for i,line in enumerate(lines) if line.split('\t')==[thread,'Query',b'ROLLBACK'.hex().upper()])
        lines[index]='\t'.join([thread,'Query',b'COMMIT'.hex().upper()]);path.write_text('\n'.join(lines)+'\n')
    variants=[('rejection-as-success' if rejected else 'success-delivered',lambda p:evidence(p,'delivered'),'Original TC FailedStore response missing' if rejected else 'Actual successful report response was not lost once'),
              ('unknown-type-lost',typed,'Unknown report result lost or Try committed'),
              ('report-replayed',lambda p:evidence(p,'replayed'),'Report replayed or missing'),
              ('stale-callback',lambda p:evidence(p,'stale'),'Original Cancel identity/current context changed'),
              ('empty-rollback-as-cancel',fence,'Same branch empty rollback/Fence differs'),
              ('unconfirmed-try-committed',commit,'Unconfirmed Try committed or effect replayed')]
    value=subprocess.run(['compact','/C','/I','/Q',str(root)],capture_output=True)
    if value.returncode:raise RuntimeError('Owned control compression unavailable')
    rows=[]
    for name,mutate,reason in variants:
        target=root/name;shutil.copytree(out,target);mutate(target)
        save(target/'catalog.json',[dict(path=p.relative_to(target).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(target.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        try:check(target)
        except ValueError as error:
            if str(error)!=reason:raise RuntimeError(name+': '+str(error)) from error
        else:raise RuntimeError('Corrupt report-loss evidence accepted: '+name)
        rows.append(dict(name=name,rejected=True,reason=reason,catalog_recomputed=True))
        assert target.resolve().is_relative_to(control_root)
        value=subprocess.run(['compact','/C','/S:'+str(target),'/I','/Q','*.*'],cwd=target,capture_output=True)
        if value.returncode:raise RuntimeError('Owned evidence compression failed')
    result=dict(baseline=baseline,retained_work=str(root),controls=rows,rejected=len(rows));save(root/'result.json',result);return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('evidence',type=Path)
    print(json.dumps(run(parser.parse_args().evidence),sort_keys=True))
