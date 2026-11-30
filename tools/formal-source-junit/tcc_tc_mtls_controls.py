"""Reject recomputed-catalog native-TC TLS evidence counterexamples."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import uuid
import tcc_security_controls as database_controls
from verify_linux_tcc_tc_mtls import verify
from verify_tcc_host import wire


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def run(out,verifier=None):
    check=verifier or verify
    baseline=check(out);root=Path('D:/codex-builds')/('tcc-tc-mtls-controls-'+uuid.uuid4().hex[:12]);root.mkdir()
    result=subprocess.run(['compact','/C','/I','/Q',str(root)],capture_output=True);assert result.returncode==0
    result=json.loads((out/'result.json').read_bytes());direction=result['directions'][0]
    normal='199-'+direction+'-normal';recovery='199-'+direction+'-recover'
    def document(folder,path,mutate):
        p=folder/path;v=json.loads(p.read_bytes());mutate(v);save(p,v)
    def downgrade(v):next(r for r in v if r['event']=='connected')['tls']='TLS1.2'
    def accounting(v):next(r for r in v if r['event']=='closed')['upstream_bytes']+=1
    def renewed(v):
        registrations=[wire.decode(r) for r in v if r['event']=='wire' and wire.decode(r)['code']==103];number=registrations[-1]['connection']
        next(r for r in v if r['event']=='connected' and r['connection']==number)['peer_sha256']=hashlib.sha256((out/'tc-certificates/client.der').read_bytes()).hexdigest()
    def actor(v):
        m=next(m for m in v['Mounts'] if m['Destination']=='/seata-tc-tls').copy();m['Destination']='/seata-tc-other';v['Mounts'].append(m)
    def forwarded(folder):
        path=normal+'/tc-refusals/wrong_root/verified.json';v=json.loads((folder/path).read_bytes());row=v['events'][0];sequence=row['sequence'];row['native_bytes_forwarded']=1;save(folder/path,v)
        document(folder,normal+'/proxy-events.json',lambda rows:next(r for r in rows if r['sequence']==sequence).update(native_bytes_forwarded=1))
    def replay(v):
        r=next(r for r in v if r['event']=='wire' and wire.decode(r)['code']==1).copy();v.insert(-1,r)
        for i,r in enumerate(v,1):r['sequence']=i
    cases=[('plaintext-published',lambda p:document(p,'mysql-started.json',lambda v:v['HostConfig'].update(PortBindings={'8091/tcp':[dict(HostIp='127.0.0.1',HostPort='8091')]})),'Original TC plaintext port published'),
           ('unapproved-pin-added',lambda p:document(p,normal+'/tc-tls-ready.json',lambda v:v['client_pins'].append(hashlib.sha256((out/'tc-certificates/unapproved-client.der').read_bytes()).hexdigest())),'TCC TC TLS listener identity differs'),
           ('tls-downgraded',lambda p:document(p,normal+'/proxy-events.json',downgrade),'Accepted TC TLS peer/version differs'),
           ('native-byte-accounting',lambda p:document(p,normal+'/proxy-events.json',accounting),'TC TLS byte accounting differs'),
           ('recovered-old-certificate',lambda p:document(p,recovery+'/proxy-events.json',renewed),'TCC RM registration certificates differ'),
           ('refusal-created-branch-state',lambda p:(p/(normal+'/tc-refusals/wrong_root/journal.bin')).write_bytes(b'SRMJNL01BAD'),'TC refusal crossed TCC registration/journal boundary'),
           ('refusal-forwarded-native',forwarded,'Rejected TC TLS connection forwarded native data'),
           ('other-private-material-in-actor',lambda p:document(p,normal+'/host-container-started.json',actor),'TCC actor received other TC private credentials'),
           ('begin-replayed',lambda p:document(p,normal+'/proxy-events.json',replay),'Begin/register/End replayed' if result.get('report_fault') else 'Global/branch replay observed')]
    results=[]
    for name,mutate,reason in cases:
        target=root/name;shutil.copytree(out,target);mutate(target)
        save(target/'catalog.json',[dict(path=p.relative_to(target).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(target.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        try:check(target)
        except ValueError as error:
            if str(error)!=reason:raise RuntimeError(name+': '+str(error)) from error
        else:raise RuntimeError('Corrupt TCC TC mTLS evidence accepted')
        results.append(dict(name=name,rejected=True,reason=reason,catalog_recomputed=True))
    original=database_controls.verify
    try:database_controls.verify=check;database=database_controls.run(out)
    finally:database_controls.verify=original
    value=dict(baseline=baseline,retained_work=str(root),controls=results,tc_rejected=len(results),security=database,rejected=len(results)+database['rejected']);save(root/'result.json',value);return value
