"""Run frozen controls with the reviewed checker and targeted TM reconnect negatives."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import uuid
import tcc_tc_mtls_controls as frozen
from verify_tcc_tc_mtls_runtime import verify
from verify_tcc_host import wire


def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')


def run(out,verifier=None):
    check=verifier or verify
    original=frozen.verify
    try:frozen.verify=check;value=frozen.run(out)
    finally:frozen.verify=original
    root=Path('D:/codex-builds')/('tcc-tc-mtls-review-controls-'+uuid.uuid4().hex[:12]);root.mkdir();r=subprocess.run(['compact','/C','/I','/Q',str(root)],capture_output=True);assert r.returncode==0
    label='199-'+json.loads((out/'result.json').read_bytes())['directions'][0]+'-normal'
    def wrong_tm(rows):
        tm=next(wire.decode(r) for r in rows if r['event']=='wire' and wire.decode(r)['code']==101)
        next(r for r in rows if r['event']=='connected' and r['connection']==tm['connection'])['peer_sha256']=hashlib.sha256((out/'tc-certificates/renewed-client.der').read_bytes()).hexdigest()
    def unregistered(rows):
        number=max(r.get('connection',0) for r in rows)+1;connected=next(r.copy() for r in rows if r['event']=='connected');connected['connection']=number
        events=[connected]
        for kind,flow in [(3,'sdk-to-tc'),(4,'tc-to-sdk')]:
            raw=b'\xda\xda\x01'+(16).to_bytes(4,'big')+(16).to_bytes(2,'big')+bytes([kind])+b'\x01\x00'+(1).to_bytes(4,'big')
            events.append(dict(event='wire',connection=number,direction=flow,id=1,kind=kind,payload_type=None,action='forward',delivery_count=1,frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest()))
        events.append(dict(event='closed',connection=number,upstream_bytes=16,downstream_bytes=16));rows[-1]['connections']+=1;rows[-1:-1]=events
        for index,row in enumerate(rows,1):row['sequence']=index
    results=[]
    for name,mutate,reason in [('tm-used-recovery-certificate',wrong_tm,'TCC TM did not use pinned mTLS'),('unregistered-accepted-channel',unregistered,'Accepted TC TLS connection lacks exact RM/TM registration')]:
        target=root/name;shutil.copytree(out,target);path=target/label/'proxy-events.json';rows=json.loads(path.read_bytes());mutate(rows);save(path,rows)
        if name=='unregistered-accepted-channel':
            p=target/label/'proxy-result.json';v=json.loads(p.read_bytes());v['connections']+=1;save(p,v)
        save(target/'catalog.json',[dict(path=p.relative_to(target).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(target.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        try:check(target)
        except ValueError as error:
            if str(error)!=reason:raise RuntimeError(name+': '+str(error)) from error
        else:raise RuntimeError('TM reconnect counterexample admitted')
        results.append(dict(name=name,rejected=True,reason=reason,catalog_recomputed=True))
    value['revision_controls']=dict(retained_work=str(root),controls=results,rejected=2);value['rejected']+=2;save(root/'result.json',value);return value
