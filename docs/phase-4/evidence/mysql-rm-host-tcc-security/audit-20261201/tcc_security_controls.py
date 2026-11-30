"""Reject recomputed-catalog role, session, certificate and privacy counterexamples."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import uuid
from verify_linux_tcc_security import verify


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def run(out):
    baseline=verify(out);root=Path('D:/codex-builds')/('tcc-security-controls-'+uuid.uuid4().hex[:12]);root.mkdir()
    label='199-commit-normal'
    def grants(folder):
        p=folder/'199-grants-tcc_rm_one.stdout';p.write_bytes(p.read_bytes()+b'GRANT UPDATE ON `admission`.* TO `tcc_rm_one`@`%`\n')
    def permission(folder):
        p=folder/'privileges/199-tcc_rm_one-probes.json';rows=json.loads(p.read_bytes());row=next(r for r in rows if r['name']=='context_update');row.update(allowed=True,exit_code=0);save(p,rows)
    def credentials(folder):
        p=folder/'credential-bindings.json';v=json.loads(p.read_bytes());v['identities']['tcc_rm_one']=v['identities']['tcc_tls_writer'];save(p,v)
    def session(folder,principal=False):
        p=folder/(label+'-role-tls-sessions.stdout');rows=[line.split('\t') for line in p.read_text().splitlines()]
        if principal:
            query=next(line.split('\t')[0] for line in (folder/(label+'-queries.stdout')).read_text().splitlines() if line.split('\t')[1]=='Execute' and bytes.fromhex(line.split('\t')[2]).startswith(b'INSERT INTO tcc_managed'))
            next(r for r in rows if r[0]==query)[1]='tcc_rm_one'
        else:rows[0][2]='TLSv1.2'
        p.write_text('\n'.join('\t'.join(r) for r in rows)+'\n')
    def refusal(folder):
        p=folder/'tls-refusals/199-tls-wrong_root/result.json';v=json.loads(p.read_bytes());v['tc_contacted']=True;save(p,v)
    def env(folder):
        p=folder/label/'host-container-started.json';v=json.loads(p.read_bytes());v['Config']['Env'].append('SEATA_TCC_WRITER_PASSWORD=[tcc_tls_writer-password]');save(p,v)
    def mount(folder):
        p=folder/label/'host-container-started.json';v=json.loads(p.read_bytes());m=next(m for m in v['Mounts'] if m['Destination']=='/seata-tls');m['Source']=str(Path(m['Source']).parent/'mysql-server-tls');save(p,v)
    def leak(folder):
        artifacts=json.loads((folder/'artifacts.json').read_bytes());work=Path(artifacts['actor-199']['path']).parent.parent
        text=(work/'runtime/application.yml').read_text();secret=re.search(r'^      password: ([a-f0-9]{48})$',text,re.M).group(1)
        (folder/'private-leak-counterexample.txt').write_text(secret)
    cases=[('broad-runtime-grant',grants,'Runtime grant footprint exceeds TCC profile'),
           ('context-update-admitted',permission,'TCC role capability boundary changed'),
           ('shared-role-credential',credentials,'Separate role credential bindings missing'),
           ('lower-tls-session',lambda p:session(p),'Actual business-role TLS session matrix differs'),
           ('wrong-business-principal',lambda p:session(p,True),'Business DML escaped exact narrow role/TLS session'),
           ('tls-failure-contacted-tc',refusal,'TLS failure crossed TC/journal boundary'),
           ('writer-secret-in-rm',env,'RM process received another role credential'),
           ('server-key-mounted',mount,'Business process received server TLS private material'),
           ('private-role-leak',leak,'Private role credential leaked into evidence')]
    results=[]
    for name,mutate,reason in cases:
        target=root/name;shutil.copytree(out,target);mutate(target)
        save(target/'catalog.json',[dict(path=p.relative_to(target).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(target.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        try:verify(target)
        except ValueError as error:
            if str(error)!=reason:raise RuntimeError(name+': '+str(error)) from error
        else:raise RuntimeError('Corrupt TCC security evidence accepted: '+name)
        results.append(dict(name=name,rejected=True,reason=reason,catalog_recomputed=True))
        for path in target.rglob('*'):
            meta=path.lstat()
            if meta.st_file_attributes & (0x400|0x800) or not stat.S_ISREG(meta.st_mode):continue
            if not path.resolve().is_relative_to(root.resolve()):raise ValueError('Control path escaped owned root')
            value=subprocess.run(['compact','/C','/I','/Q',str(path)],capture_output=True)
            if value.returncode:raise RuntimeError('Owned evidence compression failed')
    value=dict(baseline=baseline,retained_work=str(root),controls=results,rejected=len(results));save(root/'result.json',value);return value
