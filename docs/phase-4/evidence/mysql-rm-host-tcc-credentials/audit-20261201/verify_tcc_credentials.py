"""Independently bind actual dual-password authentication to original TCC takeover."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from verify_tcc_tc_mtls_runtime import verify as baseline
from verify_linux_tcc_host import need, UBUNTU
from verify_tcc_host import journal

USERS=('tcc_rm_one','tcc_rm_two')
POLICY="SELECT User,Host,ssl_type,account_locked,plugin FROM mysql.user WHERE User IN ('tcc_rm_one','tcc_rm_two') ORDER BY User"
EXPECTED_POLICY=b'tcc_rm_one\t%\tX509\tN\tcaching_sha2_password\ntcc_rm_two\t%\tX509\tN\tcaching_sha2_password\n'


def sha(raw):return hashlib.sha256(raw).hexdigest()


def verify(out,full=True):
    totals=baseline(out,full);load=lambda p:json.loads(p.read_bytes());result=load(out/'result.json')
    need(result.get('credential_rotation') is True and result['report_fault'] is None,'TCC credential rotation scope differs')
    commands={r['label']:r for r in load(out/'commands.json')}
    bindings=load(out/'credential-bindings.json')['identities'];all_new=set();auth=denied=hosts=accounts=0
    artifacts=load(out/'artifacts.json');work=Path(artifacts['actor-199' if '199' in result['versions'] else 'actor-185']['path']).parent.parent
    need(work.resolve().is_relative_to(Path('D:/codex-builds').resolve()),'Credential runtime escaped owned scope')
    def record(label,statement=None):
        need(label in commands,'Credential command missing')
        row=commands[label]
        if statement is not None:need(row['exit_code']==0 and row['argv'][-1]==statement,'Credential management statement differs')
        return row
    for version in result['versions']:
        for direction in result['directions']:
            for mode in result['modes']:
                label='-'.join([version,direction,mode]);case=out/label
                if mode!='recover':
                    need(not list(case.glob('credential-*')),'Normal regression unexpectedly rotated credentials')
                    continue
                def name(suffix):return label+'-credential-'+suffix
                generations=load(case/'credential-generations.json')
                need(set(generations)==set(USERS),'Credential role generation coverage differs')
                for user in USERS:
                    row=generations[user]
                    need(set(row)=={'old','new'} and row['old']==bindings[user] and re.fullmatch('[a-f0-9]{64}',row['new']) and row['new'] not in set(bindings.values())|all_new,'Credential generations not separately bound')
                    all_new.add(row['new'])
                    for suffix,statement in [
                        ('retain-',"ALTER USER '"+user+"'@'%' IDENTIFIED BY '["+user+"-rotated-password]' RETAIN CURRENT PASSWORD"),
                        ('discard-',"ALTER USER '"+user+"'@'%' DISCARD OLD PASSWORD"),
                        ('reset-',"ALTER USER '"+user+"'@'%' IDENTIFIED BY '["+user+"-password]'; ALTER USER '"+user+"'@'%' DISCARD OLD PASSWORD")]:
                        record(name(suffix+user),statement)
                    before=(out/(name('before-grants-'+user)+'.stdout')).read_bytes()
                    need(before==(out/(name('final-grants-'+user)+'.stdout')).read_bytes()==(out/(version+'-grants-'+user+'.stdout')).read_bytes(),'Credential rotation changed narrow grants')
                policies=load(case/'credential-account-policy.json')
                need([r['stage'] for r in policies]==['before','overlap','retired','restored'],'Account policy stage coverage differs')
                for row in policies:
                    command=name('account-policy-'+row['stage']);record(command,POLICY)
                    raw=(out/(command+'.stdout')).read_bytes()
                    need(raw==EXPECTED_POLICY and sha(raw)==row['sha256'],'Rotation widened X509 account identity')
                probes=load(case/'credential-auth-probes.json');expected=[]
                for stage in ['overlap','retired','restored']:
                    for user in USERS:
                        for generation in ['old','new']:
                            accepted=stage=='overlap' or (stage=='retired' and generation=='new') or (stage=='restored' and generation=='old')
                            expected.append((stage,user,generation,accepted))
                need([(r['stage'],r['user'],r['generation'],r['accepted']) for r in probes]==expected,'Dual-password authentication stages differ')
                fence=(out/(name('before-refusal-fence')+'.stdout')).read_bytes().splitlines()
                need(len(fence)==2,'Credential refusal did not preserve original Fence pair')
                server_uuids={bytes.fromhex(r.decode().split('\t')[4]).decode() for r in fence}
                need(len(server_uuids)==1,'Credential snapshots changed physical database')
                for row in probes:
                    command=name(row['stage']+'-'+row['user']+'-'+row['generation']);need(row['label']==command,'Credential probe label differs')
                    recorded=record(command);argv=recorded['argv'];marker='['+row['user']+('-rotated' if row['generation']=='new' else '')+'-password]'
                    need(recorded['exit_code']==row['exit_code'] and argv[:4]==['docker','exec','-e','MYSQL_PWD='+marker] and '-u'+row['user'] in argv and '--ssl-mode=VERIFY_IDENTITY' in argv and '--ssl-cert=/seata-tls/client.pem' in argv,'Authentication did not use exact credential/TLS identity')
                    stdout=(out/(command+'.stdout')).read_bytes();stderr=(out/(command+'.stderr')).read_bytes()
                    if row['accepted']:
                        need(row['exit_code']==0 and stderr==b'' and stdout.decode().splitlines()==[row['user']+'@%\t'+next(iter(server_uuids))+'\tadmission','Ssl_version\tTLSv1.3'],'Accepted fresh connection identity differs')
                    else:need(row['exit_code']!=0 and not stdout and re.search(rb'ERROR 1045\b',stderr) is not None,'Retired credential not authoritatively refused')
                    auth+=1;denied+=not row['accepted']
                refusal=load(case/'credential-refusal.json');started=refusal['started'];ended=refusal['ended']
                need(refusal['error']==dict(schema_version=1,event='error',stage='database_connect',exit_code=1,client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False) and refusal['tc_contacted'] is False,'Retired host crossed database startup boundary')
                need(started['Image']==ended['Image']==UBUNTU and started['Id']==ended['Id'] and ended['State']['ExitCode']==0 and not ended['State']['Running'] and started['State']['StartedAt']==ended['State']['StartedAt'] and not ended['State']['StartedAt'].startswith('0001-') and datetime.fromisoformat(ended['State']['StartedAt'])<datetime.fromisoformat(ended['State']['FinishedAt']),'Actual stale-credential host test did not finish')
                actor_name=started['Name'].lstrip('/');start_command=record('start-'+actor_name)
                need(start_command['exit_code']==0 and start_command['argv']==['docker','start',actor_name] and ((started['State']['Running'] and started['State']['Pid']>0) or (not started['State']['Running'] and started['State']['ExitCode']==0)),'Actual stale-credential host start not observed')
                need(started['Config']['Cmd']==['/artifacts/actor-'+version,'--ignored','--exact','tcc_database_tls_refusal_precedes_tc_and_journal','--nocapture'] and 'SEATA_MYSQL_PASSWORD=[tcc_rm_two-password]' in started['Config']['Env'] and b'test result: ok. 1 passed;' in (out/(label+'-credential-refusal-actor-result.stdout')).read_bytes(),'Credential startup proof used another actor or password')
                mounts={m['Destination']:m for m in started['Mounts']};need(set(mounts)=={'/artifacts','/seata-owned-runtime','/seata-pending/host.log','/seata-tls','/seata-tc-tls'},'Stale host mounted extra private material')
                pending_mount=mounts['/seata-pending/host.log'];need(not pending_mount['RW'] and Path(pending_mount['Source']).resolve()==(work/label/'host.log').resolve(),'Stale host did not reference original Pending journal')
                host=load(case/'host.json');host['journal']['path']='/seata-pending/host.log'
                need(load(case/'credential-refusal-host.json')==host and load(case/'credential-refusal-client.json')==load(case/'client.json'),'Stale host changed original recovery configuration')
                pending=(case/'pending-journal.bin').read_bytes();need(pending==(case/'credential-pending-after-refusal.bin').read_bytes() and sha(pending)==refusal['pending_sha256'] and 1<=len(journal(pending))<=2 and all(r['state']==1 for r in journal(pending)),'Stale credential attempt changed original Pending')
                for kind in ['business','fence','context','tc']:
                    before=(out/(name('before-refusal-'+kind)+'.stdout')).read_bytes();after=(out/(name('after-refusal-'+kind)+'.stdout')).read_bytes()
                    need(before==after and sha(before)==refusal['physical_sha256'][kind],'Stale credential attempt changed original physical state')
                first=load(case/'credential-tc-before.json');last=load(case/'credential-tc-after.json');events=load(case/'proxy-events.json')
                need(first==last[:len(first)] and last==events[:len(last)] and {r['connection'] for r in first if 'connection' in r}=={r['connection'] for r in last if 'connection' in r},'Stale credential attempt contacted TC')
                need(load(case/'credential-restored.json')==dict(grants_unchanged=True,fixture_accounts_restored=True),'Fixture credentials not restored')
                hosts+=1;accounts+=2
    # general_log 的 SQL 参数以十六进制封存，解码后同样不得泄漏任一代真实口令。
    secrets=set(bindings.values())|all_new
    for path in out.glob('*-queries.stdout'):
        for line in path.read_bytes().splitlines():
            parts=line.split(b'\t');need(len(parts)==3,'Original query record malformed')
            for value in re.findall(rb'(?<![a-f0-9])[a-f0-9]{48}(?![a-f0-9])',bytes.fromhex(parts[2].decode())):
                need(sha(value) not in secrets,'Credential leaked in decoded SQL evidence')
    return dict(totals,rotation_auth_probes=auth,rotation_auth_refusals=denied,retired_host_refusals=hosts,rotated_accounts=accounts,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('evidence',type=Path);parser.add_argument('--partial',action='store_true');args=parser.parse_args();print(json.dumps(verify(args.evidence,not args.partial),sort_keys=True))
