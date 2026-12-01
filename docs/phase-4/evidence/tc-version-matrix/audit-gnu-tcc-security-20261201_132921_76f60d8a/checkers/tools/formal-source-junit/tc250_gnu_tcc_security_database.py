"""Independent actual X509 principals, narrow grants, TLS refusals and DML joins."""
import hashlib
import json
from pathlib import Path
import re
import zipfile
from verify_tc250_matrix import need,load,sha
from verify_linux_tcc_security import USERS,COMMON,NAMES
from tc250_gnu_service import UBUNTU
from tc250_runtime import PASSWORD,ROOT


def verify(packet,cases,commands):
    groups={}
    for row in commands:groups.setdefault(row['label'].rsplit('-',1)[0],[]).append(row)
    def record(name):
        rows=groups.get(name,[]);need(len(rows)==1,'Security exact observation missing or duplicated: '+name);return rows[0]
    def raw(name):
        row=record(name);need(row['exit_code']==0,'Security exact observation failed');return (packet/(row['label']+'.stdout')).read_bytes()
    policy=raw('tcc-security-server-policy').decode().splitlines();need(policy[0]=='1\tTLSv1.3','Security actual server TLS policy differs');accounts={r.split('\t')[0]:r.split('\t')[1:] for r in policy[1:6]};need(accounts=={'tcc_metadata':['%','','Y'],'tcc_tc':['%','ANY','N'],**{user:['%','X509','N'] for user in USERS}},'Security actual locked/X509 principals differ')
    bindings=load(packet/'credential-bindings.json');hashes=bindings['identities'];need(bindings['evidence_redacted'] is True and set(hashes)==set(USERS+['tcc_tc']) and len(set(hashes.values()))==4 and all(re.fullmatch('[a-f0-9]{64}',h) for h in hashes.values()),'Security independent credential bindings missing')
    public=(packet/'application.yml').read_text(encoding='utf-8');need('      user: tcc_tc' in public and '      password: [tcc_tc-password]' in public and 'sslMode=VERIFY_IDENTITY' in public and 'trustCertificateKeyStoreUrl=file:/runtime/mysql-tls/trust.p12' in public,'Security original TC database identity/trust differs')
    owner=load(packet/'tc-started.json')['Config']['Labels']['seata.tc250.recovery.owner'];work=Path('D:/codex-builds')/('tc250-gnu-tcc-security-'+owner);private=(work/'runtime/application.yml').read_text(encoding='utf-8');password,=re.findall(r'^      password: (.+)$',private,re.M);need(hashlib.sha256(password.encode()).hexdigest()==hashes['tcc_tc'] and private.replace(password,'[tcc_tc-password]')==public,'Security original TC private config/public binding differs')
    db=load(packet/'mysql-started.json');server=next(m for m in db['Mounts'] if m['Destination']=='/seata-tls');need(not server['RW'] and Path(server['Source']).resolve()==(work/'mysql-server-tls').resolve() and {'--require-secure-transport=ON','--tls-version=TLSv1.3','--ssl-ca=/seata-tls/ca.pem','--ssl-cert=/seata-tls/server.pem','--ssl-key=/seata-tls/server.key.pem'}<=set(db['Config']['Cmd']),'Security actual database TLS mount/options differ');need({p.name for p in (work/'runtime/mysql-tls').iterdir()}=={'ca.pem','trust.p12'},'Security TC received private server/client material')
    for user in USERS:need(record('broad-context-update-'+user)['exit_code']==0,'Security broad-role RED control did not execute')
    probes=denials=cross_denials=0
    for version in ['1.99','1.85']:
        for user in USERS:
            tail=' TO `'+user+'`@`%`';expected={'GRANT USAGE ON *.*'+tail,'GRANT LOCK TABLES ON `admission`.*'+tail,'GRANT SELECT, INSERT, UPDATE, DELETE ON `admission`.`tcc_managed`'+tail,'GRANT EXECUTE ON PROCEDURE `admission`.`host_tls_observe`'+tail,'GRANT EXECUTE ON PROCEDURE `admission`.`seata_rs_at_constraint_flags_v1`'+tail,('GRANT SELECT, INSERT ON `admission`.`seata_rs_tcc_context_v1`' if user==USERS[0] else 'GRANT SELECT ON `admission`.`seata_rs_tcc_context_v1`')+tail,('GRANT SELECT, INSERT ON `admission`.`seata_rs_tcc_fence_v1`' if user==USERS[0] else 'GRANT SELECT, INSERT, UPDATE (`status`) ON `admission`.`seata_rs_tcc_fence_v1`')+tail};need(set(raw(version+'-grants-'+user).decode().splitlines())==expected,'Security actual grants exceed narrow role footprint')
            rows=load(packet/'privileges'/(version+'-'+user+'-probes.json'));need(len(rows)==27 and {r['name'] for r in rows}==NAMES,'Security actual capability matrix differs');allowed=COMMON|({'context_insert'} if user==USERS[0] else {'fence_status'})
            for row in rows:
                permit=row['name'] in allowed;cmd=record('privilege-'+version+'-'+user+'-'+row['name']);need(row['allowed'] is permit and (row['exit_code']==0) is permit and cmd['exit_code']==row['exit_code'] and cmd['argv'][-1]==row['statement'] and '-u'+user in cmd['argv'] and '--ssl-mode=VERIFY_IDENTITY' in cmd['argv'] and 'MYSQL_PWD=['+user+'-password]' in cmd['argv'],'Security role capability/actual TLS command differs')
                need((packet/(cmd['label']+'.stdout')).read_text(encoding='utf-8')==row['stdout'] and (packet/(cmd['label']+'.stderr')).read_text(encoding='utf-8')==row['stderr'],'Security derived permission output differs from actual subprocess')
                if not permit:need(re.search(r'ERROR (1044|1142|1143|1227|1370)\b',row['stderr']) is not None,'Security privilege refusal has no authoritative category')
                elif row['name']=='identity':need(row['stdout'].splitlines()==[user+'@%','Ssl_version\tTLSv1.3'],'Security probe principal/TLS differs')
                probes+=1;denials+=not permit
        crossed=load(packet/'privileges'/(version+'-credential-isolation.json'));need(len(crossed)==2 and {r['source'] for r in crossed}=={'tcc_rm_one','tcc_rm_two'},'Security cross-role credential controls missing')
        for row in crossed:
            cmd=record('credential-cross-'+version+'-'+row['source']);need(row['target']=='tcc_tls_writer' and row['exit_code']==cmd['exit_code']!=0 and 'ERROR 1045' in row['stderr'] and 'MYSQL_PWD=['+row['source']+'-password]' in cmd['argv'] and '-utcc_tls_writer' in cmd['argv'] and (packet/(cmd['label']+'.stderr')).read_text(encoding='utf-8')==row['stderr'],'Security RM credential authenticated as writer or cross-role evidence differs');cross_denials+=1
    actual=load(packet/'independent-observer/result.json');need(actual['status']=='TC250_GNU_TCC_SECURITY_ACTUAL_ENVIRONMENT_OBSERVED' and actual['owner']==owner and actual['raw_inspect_retained'] is False and actual['source_sha256']==sha(ROOT/'tools/formal-source-junit/tc250_gnu_tcc_security_observer.py') and actual['credential_actors']==50 and actual['actual_final_owner_absence'] is True,'Security actual environment observer incomplete')
    observed={r['id']:r for r in actual['actors']};need(len(observed)==len(actual['actors']) and load(packet/'independent-observer/actors.json')==actual['actors'],'Security independent actual actor bindings duplicated');seen=set();root_hash=hashlib.sha256(PASSWORD.encode()).hexdigest()
    def actor(state,expected):
        row=observed.get(state['Id']);need(row is not None and row['name']==state['Name'] and row['image']==state['Image']==UBUNTU and row['owner']==owner and row['credential_environment_sha256']==expected,'Security original actor credential digest differs from actual independent Docker environment');need(('SEATA_TCC_WRITER_PASSWORD' in row['environment_keys']) is ('SEATA_TCC_WRITER_PASSWORD' in expected),'Security actual RM received writer secret');seen.add(row['id'])
    for case in cases:
        folder=packet/case['folder'];actor(load(folder/'producer-started.json'),dict(SEATA_MYSQL_PASSWORD=root_hash,SEATA_TCC_WRITER_PASSWORD=hashes['tcc_tls_writer']));actor(load(folder/'host-started.json'),dict(SEATA_MYSQL_PASSWORD=hashes['tcc_rm_one']))
        if case['mode']=='recover':actor(load(folder/'host-recovered-started.json'),dict(SEATA_MYSQL_PASSWORD=hashes['tcc_rm_two']))
        label=case['folder'];start=load(folder/'role-session-start.json')['after_connection_id'];sessions=[r.split('\t') for r in raw(label+'-role-tls-sessions').decode().splitlines()];users={'tcc_tls_writer','tcc_rm_one'}|({'tcc_rm_two'} if case['mode']=='recover' else set());need({r[1] for r in sessions}==users and all(int(r[0])>start and r[2]=='TLSv1.3' and r[3] not in ['','NULL'] for r in sessions),'Security actual role/TLS sessions differ');owners={int(r[0]):r[1] for r in sessions};old=set(load(folder/'abandoned-sessions.json')['connection_ids']) if case['mode']=='recover' else set()
        for line in raw(label+'-actual-queries').decode().splitlines():
            tid,kind,text=line.split('\t');sql=bytes.fromhex(text)
            if kind=='Execute' and sql.startswith((b'INSERT INTO tcc_managed',b'UPDATE tcc_managed',b'DELETE FROM tcc_managed')):
                user='tcc_tls_writer' if sql.startswith(b'INSERT') else 'tcc_rm_one' if int(tid) in old or case['mode']=='normal' else 'tcc_rm_two';need(owners.get(int(tid))==user,'Security actual business DML escaped original narrow TLS principal')
        need(not raw(label+'-role-sessions-closed'),'Security narrow-role sessions leaked');tc=[r.split('\t') for r in raw(label+'-tc-tls-sessions').decode().splitlines()];need(tc and all(r[1]=='tcc_tc' and r[2]=='TLSv1.3' and r[3] not in ['','NULL'] for r in tc),'Security original TC database TLS was not actually observed')
    refusals=0
    for version in ['1.99','1.85']:
        for scenario in ['wrong_root','wrong_san','missing_client','wrong_client','wrong_password']:
            name=version+'-tls-'+scenario;folder=packet/'tls-refusals'/name;proof=load(folder/'result.json');need(proof['version']==version and proof['scenario']==scenario and proof['tc_contacted'] is False and proof['journal_exists'] is False and proof['trap_positive_control'] is True and proof['error']==dict(schema_version=1,event='error',stage='database_connect',exit_code=1,client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False),'Security actual TLS refusal crossed boundary or changed category')
            need(proof['stopped']['Id']==proof['started']['Id'] and proof['stopped']['State']['ExitCode']==0 and not proof['stopped']['State']['Running'] and b'test result: ok. 1 passed;' in raw(name+'-actor-result'),'Security actual refusal test did not execute successfully');need(record(name+'-trap-control')['exit_code']==0 and 'TCC_TLS_TRAP_CONTROL' in record(name+'-trap-control')['argv'][-1],'Security refusal trap was not actually reachable')
            expected=hashlib.sha256(b'wrong-password').hexdigest() if scenario=='wrong_password' else hashes['tcc_rm_one'];actor(proof['started'],dict(SEATA_MYSQL_PASSWORD=expected));refusals+=1
    need(len(seen)==50 and {r['id'] for r in actual['actors'] if r['credential_environment_sha256']}==seen,'Security original credential-bearing actors missing or duplicated');observe_commands=load(packet/'independent-observer/commands.json');last=observe_commands[-1];need(last['exit_code']==0 and last['stdout_sha256']==hashlib.sha256(b'').hexdigest() and last['argv']==['docker','--config','D:/Temp/seata-docker-config','ps','-a','--filter','label=seata.tc250.recovery.owner='+owner,'--format','{{.ID}}'] and all(row['stdout_retained'] is False for row in observe_commands),'Security observer did not actually finish with original owner absent')
    return dict(permission_probes=probes,permission_denials=denials,credential_cross_refusals=cross_denials,tls_refusals=refusals,actual_credential_actor_bindings=len(seen))


def verify_private_absent(packet):
    hashes=set(load(packet/'credential-bindings.json')['identities'].values());owner=load(packet/'tc-started.json')['Config']['Labels']['seata.tc250.recovery.owner'];work=Path('D:/codex-builds')/('tc250-gnu-tcc-security-'+owner);keys=[p.read_bytes() for p in (work/'mysql-server-tls').glob('*') if p.is_file() and '.key.' in p.name];need(keys,'Security private PKI source inventory absent')
    def check(raw):
        for candidate in re.findall(rb'(?<![a-fA-F0-9])[a-f0-9]{48}(?![a-fA-F0-9])',raw):need(hashlib.sha256(candidate).hexdigest() not in hashes,'Security private role password leaked into evidence')
        need(not any(key in raw for key in keys),'Security actual private key leaked into evidence')
    for path in packet.rglob('*'):
        if path.is_file():
            check(path.read_bytes())
            if path.suffix=='.zip':
                with zipfile.ZipFile(path) as archive:
                    for name in archive.namelist():check(archive.read(name))
