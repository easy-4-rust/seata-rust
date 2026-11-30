"""Reject recomputed-catalog credential lifecycle and original-Pending counterexamples."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import uuid
from verify_tcc_credentials import verify


def save(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def run(out,verifier=None):
    check=verifier or verify
    baseline=check(out);root=Path('D:/codex-builds')/('tcc-credential-controls-'+uuid.uuid4().hex[:12]);root.mkdir()
    result=subprocess.run(['compact','/C','/I','/Q',str(root)],capture_output=True);assert result.returncode==0
    case='199-commit-recover'
    def document(folder,name,mutate):
        p=folder/case/name;v=json.loads(p.read_bytes());mutate(v);save(p,v)
    def stage(v):next(r for r in v if r['stage']=='retired' and r['generation']=='old')['accepted']=True
    def journal(folder):
        p=folder/case/'credential-pending-after-refusal.bin';raw=bytearray(p.read_bytes());raw[-1]^=1;p.write_bytes(raw)
    def policy(folder):
        name='199-commit-recover-credential-account-policy-retired.stdout';p=folder/name;raw=p.read_bytes().replace(b'X509',b'ANY');p.write_bytes(raw)
        document(folder,'credential-account-policy.json',lambda rows:next(r for r in rows if r['stage']=='retired').update(sha256=hashlib.sha256(raw).hexdigest()))
    def tls(folder):
        p=folder/'commands.json';v=json.loads(p.read_bytes());row=next(r for r in v if r['label']=='199-commit-recover-credential-retired-tcc_rm_two-new');row['argv'][row['argv'].index('--ssl-mode=VERIFY_IDENTITY')]='--ssl-mode=PREFERRED';save(p,v)
    def start(folder):
        name=json.loads((folder/case/'credential-refusal.json').read_bytes())['started']['Name'].lstrip('/')
        p=folder/'commands.json';v=json.loads(p.read_bytes());next(r for r in v if r['label']=='start-'+name)['exit_code']=1;save(p,v)
    def never_started(v):
        for key in ['started','ended']:v[key]['State']['StartedAt']='0001-01-01T00:00:00Z'
    def actor(folder):
        p=folder/'199-commit-recover-credential-refusal-actor-result.stdout';p.write_bytes(p.read_bytes().replace(b'test result: ok. 1 passed;',b'test result: ok. 0 passed;'))
    cases=[
        ('retired-old-accepted',lambda p:document(p,'credential-auth-probes.json',stage),'Dual-password authentication stages differ'),
        ('reused-new-credential',lambda p:document(p,'credential-generations.json',lambda v:v['tcc_rm_two'].update(new=v['tcc_rm_two']['old'])),'Credential generations not separately bound'),
        ('pending-changed',journal,'Stale credential attempt changed original Pending'),
        ('x509-weakened',policy,'Rotation widened X509 account identity'),
        ('extra-tc-contact',lambda p:document(p,'credential-tc-after.json',lambda v:v.append(dict(sequence=len(v)+1,event='connected',connection=999999))),'Stale credential attempt contacted TC'),
        ('wrong-startup-stage',lambda p:document(p,'credential-refusal.json',lambda v:v['error'].update(stage='client_start')),'Retired host crossed database startup boundary'),
        ('replacement-journal',lambda p:document(p,'credential-refusal-host.json',lambda v:v['journal'].update(path='/seata-owned-runtime/empty.log')),'Stale host changed original recovery configuration'),
        ('server-key-mount',lambda p:document(p,'credential-refusal.json',lambda v:v['started']['Mounts'].append(dict(Destination='/server-key',Source='D:/codex-builds/owned-server.key',RW=False))),'Stale host mounted extra private material'),
        ('grants-widened',lambda p:(p/'199-commit-recover-credential-final-grants-tcc_rm_two.stdout').write_bytes(b'GRANT ALL ON *.*\n'),'Credential rotation changed narrow grants'),
        ('fixture-not-restored',lambda p:document(p,'credential-restored.json',lambda v:v.update(fixture_accounts_restored=False)),'Fixture credentials not restored'),
        ('missing-live-actor',actor,'Credential startup proof used another actor or password'),
        ('authentication-tls-downgrade',tls,'Authentication did not use exact credential/TLS identity'),
        ('container-never-started',lambda p:document(p,'credential-refusal.json',never_started),'Actual stale-credential host test did not finish'),
        ('failed-container-start',start,'Actual stale-credential host start not observed'),
    ]
    rows=[]
    for name,mutate,reason in cases:
        target=root/name;shutil.copytree(out,target);mutate(target)
        save(target/'catalog.json',[dict(path=p.relative_to(target).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(target.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        try:check(target)
        except ValueError as error:
            if str(error)!=reason:raise RuntimeError(name+': '+str(error)) from error
        else:raise RuntimeError('Corrupt credential evidence accepted: '+name)
        rows.append(dict(name=name,rejected=True,reason=reason,catalog_recomputed=True))
        value=subprocess.run(['compact','/C','/S:'+str(target),'/I','/Q','*.*'],cwd=target,capture_output=True);assert value.returncode==0
    result=dict(baseline=baseline,retained_work=str(root),controls=rows,rejected=len(rows));save(root/'result.json',result);return result


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(run(args.packet),sort_keys=True))
