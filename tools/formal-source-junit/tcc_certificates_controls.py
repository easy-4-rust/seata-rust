"""Reject actual credential and certificate lifecycle evidence weakenings together."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import uuid
from tcc_credentials_controls import run as credential_controls
from verify_tcc_certificates import verify


def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')


def run(out,credential_evidence=None):
    baseline=verify(out)
    if credential_evidence is None:prior=credential_controls(out,verifier=verify)
    else:
        credential_evidence=Path(credential_evidence).resolve();assert credential_evidence.is_relative_to(Path('D:/codex-builds').resolve())
        prior=json.loads(credential_evidence.read_bytes());assert prior['baseline']==baseline and prior['rejected']==14
    root=Path('D:/codex-builds')/('tcc-certificate-controls-'+uuid.uuid4().hex[:12]);root.mkdir()
    r=subprocess.run(['compact','/C','/I','/Q',str(root)],capture_output=True);assert r.returncode==0
    case='199-commit-recover'
    def document(folder,path,mutate):
        p=folder/path;v=json.loads(p.read_bytes());mutate(v);save(p,v)
    def mount(v,destination,source):next(m for m in v['Mounts'] if m['Destination']==destination)['Source']=source
    def wrong_root(folder):
        first=json.loads((folder/case/'host-container-started.json').read_bytes());source=next(m['Source'] for m in first['Mounts'] if m['Destination']=='/seata-tls')
        document(folder,case+'/recovered-container-started.json',lambda v:mount(v,'/seata-tls',source))
    def upgraded_refusal(folder):
        recovered=json.loads((folder/case/'recovered-container-started.json').read_bytes());source=next(m['Source'] for m in recovered['Mounts'] if m['Destination']=='/seata-tls')
        document(folder,case+'/certificate-refusal.json',lambda v:[mount(v[k],'/seata-tls',source) for k in ['started','ended']])
    def jdbc_result(folder,trust,mutate):
        p=folder/case/('certificate-jdbc-'+trust+'.json');v=json.loads(p.read_bytes());mutate(v['result']);save(p,v);save(folder/(case+'-certificate-jdbc-logs-'+trust+'.stdout'),v['result'])
    def jdbc_mount(v):
        for key in ['started','ended']:v[key]['Mounts'].append(dict(Destination='/server-key',Source='D:/codex-builds/owned-server.key',RW=False))
    def compile_missing(v):next(r for r in v if r['label']=='certificate-jdbc-compile')['exit_code']=1
    def old_roots(folder):
        p=folder/'certificate-trust-list-trust.p12.stdout';raw=p.read_bytes();raw=re.sub(rb'-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----',b'',raw,count=1,flags=re.S);p.write_bytes(raw)
    def bad_succeeded(folder):
        document(folder,case+'/certificate-failed-reload.json',lambda v:v.update(exit_code=0))
        document(folder,'commands.json',lambda rows:next(r for r in rows if r['label']==case+'-certificate-failed-reload').update(exit_code=0))
    def unsafe_reload(v):
        row=next(r for r in v if r['label']==case+'-certificate-reload-b');row['argv'][-1]+=' NO ROLLBACK ON ERROR'
    def issuer(v):
        row=next(r for r in v if r['label']==case+'-certificate-pin-issuer-tcc_rm_two');row['argv'][-1]="ALTER USER 'tcc_rm_two'@'%' REQUIRE X509"
    def pending(folder):
        p=folder/case/'certificate-pending-after-refusal.bin';raw=bytearray(p.read_bytes());raw[-1]^=1;p.write_bytes(raw)
    def password(v):
        for key in ['started','ended']:v[key]['Config']['Env']=[r.replace('[tcc_rm_two-rotated-password]','[tcc_rm_two-password]') for r in v[key]['Config']['Env']]
    def wrong_owner(v):
        for key in ['started','ended']:v[key]['Config']['Labels']['seata.tcc.linux.owner']='not-original-owner'
    cases=[
        ('recovery-still-trusts-a',wrong_root,'TCC database client material boundary differs'),
        ('stale-host-uses-b',upgraded_refusal,'TCC database client material boundary differs'),
        ('jdbc-server-key-mounted',lambda p:document(p,case+'/certificate-jdbc-overlap.json',jdbc_mount),'TCC JDBC observer received unexpected artifacts/private material'),
        ('old-jdbc-trust-accepted',lambda p:jdbc_result(p,'old',lambda v:v.update(status='accepted',tls_error=False)),'TCC old JDBC trust not refused by TLS'),
        ('wrong-observed-server-leaf',lambda p:jdbc_result(p,'overlap',lambda v:v.update(server_sha256='0'*64)),'TCC JDBC did not observe actual B server identity'),
        ('wrong-original-driver',lambda p:document(p,'certificate-jdbc-artifact.json',lambda v:v.update(driver_sha256='0'*64)),'TCC JDBC observer changed original driver'),
        ('jdbc-not-compiled',lambda p:document(p,'commands.json',compile_missing),'TCC JDBC observer compile missing'),
        ('overlap-root-b-removed',old_roots,'TCC JDBC old/overlap trust roots differ'),
        ('bad-reload-claimed-success',bad_succeeded,'TCC bad-key reload rollback not proved'),
        ('reload-no-rollback',lambda p:document(p,'commands.json',unsafe_reload),'TCC server reload/restore statement differs'),
        ('new-client-issuer-admitted',lambda p:document(p,case+'/certificate-auth-probes.json',lambda v:next(r for r in v if r['stage']=='switched-client-b').update(accepted=True)),'TCC certificate fresh connection input differs'),
        ('client-issuer-unpinned',lambda p:document(p,'commands.json',issuer),'TCC original client authorization changed'),
        ('original-pending-changed',pending,'Old-trust TCC attempt changed original Pending'),
        ('wrong-refusal-credential',lambda p:document(p,case+'/certificate-refusal.json',password),'Old-trust TCC proof used another actor or credential'),
        ('physical-state-changed',lambda p:(p/(case+'-credential-certificate-after-refusal-tc.stdout')).write_bytes(b'changed\n'),'Old-trust TCC attempt changed original physical state'),
        ('extra-tc-contact',lambda p:document(p,case+'/certificate-tc-after.json',lambda v:v.append(dict(sequence=len(v)+1,event='connected',connection=999999))),'Old-trust TCC attempt contacted TC'),
        ('wrong-refusal-stage',lambda p:document(p,case+'/certificate-refusal.json',lambda v:v['error'].update(stage='client_start')),'Old-trust TCC host crossed database startup boundary'),
        ('jdbc-owner-label-swapped',lambda p:document(p,case+'/certificate-jdbc-overlap.json',wrong_owner),'TCC fresh JDBC process differs'),
        ('server-not-restored',lambda p:document(p,case+'/certificate-restored.json',lambda v:v.update(server_a_restored=False)),'TCC original server TLS context not restored'),
    ]
    rows=[]
    for name,mutate,reason in cases:
        target=root/name;shutil.copytree(out,target);mutate(target)
        save(target/'catalog.json',[dict(path=p.relative_to(target).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(target.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        try:verify(target)
        except ValueError as error:
            if str(error)!=reason:raise RuntimeError(name+': '+str(error)) from error
        else:raise RuntimeError('Corrupt TCC certificate evidence accepted: '+name)
        rows.append(dict(name=name,rejected=True,reason=reason,catalog_recomputed=True))
        r=subprocess.run(['compact','/C','/S:'+str(target),'/I','/Q','*.*'],cwd=target,capture_output=True);assert r.returncode==0
    result=dict(baseline=baseline,retained_work=str(root),controls=rows,credentials=prior,rejected=len(rows)+prior['rejected']);save(root/'result.json',result);return result
