"""Audit actual Pending recovery, raw Undo/control facts, original TC frames and same-process restoration."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT, module, need, reg, sha


def verify(out,full=True):
    names=set()
    for row in json.loads((out/'catalog.json').read_bytes())['members']:
        name=row['path'];need(not Path(name).is_absolute() and '..' not in Path(name).parts and name not in names,'Invalid catalog member')
        names.add(name);need(sha(out/name)==row['sha256'],'Catalog digest differs')
    need(names=={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'},'Catalog coverage differs')
    result=json.loads((out/'result.json').read_bytes());versions=result['versions'];directions=result['directions']
    renewal=result['scope']=='normal-feature mTLS host renews client identity under same TC trust and recovers original Pending through Undo restore'
    database_tls=result.get('database_tls',False)
    privileges=result.get('least_privilege',False)
    if full:need(versions==['1.99','1.85'] and directions==['commit','rollback'],'Full recovery matrix missing')
    need(result['status']=='passed' and result['mocks'] is False and result['tc_sha256']==reg.JAR_SHA
        and result['globals']==len(versions)*len(directions) and (renewal or result['scope']=='normal-feature host recovers durable Pending and rejects modified Undo; exact bytes restore permits same original TC branch completion'
        or database_tls and result['scope']=='normal-feature host verifies MySQL TLS identity and recovers original Pending through Undo restore'),'Result scope differs')
    for name,digest in json.loads((out/'source-inputs.json').read_bytes()).items():need(sha(ROOT/name)==digest,'Executed source differs')
    for row in json.loads((out/'dependencies.json').read_bytes()):need(sha(Path(row['path']))==row['sha256'],'Java dependency differs')
    commands=json.loads((out/'commands.json').read_bytes());need(all(c['exit_code']==0 for c in commands),'Fixture command failed')
    status_source=next(c for c in commands if c['label']=='branch-status-source')
    need(status_source['argv'][-1]==reg.PIN+':core/src/main/java/org/apache/seata/core/model/BranchStatus.java','Status source pin differs')
    status_codes={name:int(code) for name,code in re.findall(r'^\s*(\w+)\((\d+)\)[,;]',(out/'branch-status-source.stdout').read_text(encoding='utf-8'),re.M)}
    for version in versions:
        args=next(c['argv'] for c in commands if c['label']=='build-host-'+version)
        need('--features' not in args and '--all-features' not in args,'Host enabled experimental first-phase commit')
    oracle=json.loads((out/'java-oracle.json').read_bytes());need(oracle['jackson']=='2.18.3' and len(oracle['cases'])==result['globals'],'Original parser scope differs')
    dependencies=json.loads((out/'dependencies.json').read_bytes())
    parser_jar,=[Path(row['path']) for row in dependencies if Path(row['path']).name=='seata-rm-datasource-2.8.0-SNAPSHOT.jar']
    need('org.apache.seata.rm.datasource.undo.parser.JacksonUndoLogParser source: file:/'+parser_jar.as_posix()
        in (out/'oracle-class-load.log').read_text(encoding='utf-8'),'Oracle did not load original Java parser')
    decoder=module('rm_host_recovery_wire_audit',ROOT/'tools/java-go-at-shared-lock/wire.py')
    observations=json.loads((out/'observations.json').read_bytes())
    need(len(observations)==result['globals'] and {(o['version'],o['direction']) for o in observations}=={(v,d) for v in versions for d in directions},'Observation coverage differs')
    for observation in observations:
        version,direction=observation['version'],observation['direction'];label=version+'-'+direction;folder=out/label
        phase=observation['phase'];xid=phase['xid'];branch=phase['branch_id'];digest=phase['checksum']
        need([case for case in oracle['cases'] if case['path']==label+'/original.undo.json']==[
            dict(path=label+'/original.undo.json',xid=xid,branch_id=branch,logs=1)],'Original Java parser identity differs')
        need(phase==json.loads((folder/'phase-held.json').read_bytes()) and phase['lock']=='rm_host_records:1' and phase['affected_rows']==1
            and phase['initial_rm_closed'] and phase['barrier_locked'],'Phase-one provenance differs')
        original=(folder/'original.undo.json').read_bytes();altered=(folder/'tampered-undo.bin').read_bytes()
        need(hashlib.sha256(original).hexdigest()==digest and altered==original+b' ' and hashlib.sha256(altered).hexdigest()!=digest,'Undo byte mutation differs')
        need(json.loads(original)==json.loads(altered),'Mutation changed JSON semantics')
        need(bytes.fromhex((out/(label+'-original-undo.stdout')).read_text().strip())==original,'Original database Undo differs')
        need(bytes.fromhex((out/(label+'-corrupt-undo.stdout')).read_text().strip())==altered,'Corrupted database Undo differs')
        expected=['1','0','1','1'] if direction=='commit' else ['2','1','0','1']
        final=(out/(label+'-final-control.stdout')).read_text().strip().split('\t')
        need(final==observation['final_control'] and final[:4]==expected and final[4].lower()==digest,'Final durable control differs')
        rejected=(out/(label+'-rejected-control.stdout')).read_text().strip().split('\t')
        need(rejected==observation['rejected_control'] and rejected[1:4]==['0','0','1'] and rejected[4].lower()==digest,'Corrupt Undo advanced terminal state')
        need((out/(label+'-phase-one-business.stdout')).read_bytes().strip()==b'11' and (out/(label+'-rejected-business.stdout')).read_bytes().strip()==b'11','Uncommitted or corrupted data effect differs')
        final_value=11 if direction=='commit' else 10
        need(int((out/(label+'-final-business.stdout')).read_text().strip())==observation['final_value']==final_value,'Final business effect differs')
        tc=[line.split('\t') for line in (out/(label+'-phase-one-tc.stdout')).read_text().splitlines()]
        need(tc==[[xid,str(branch),phase['resource'],'2'],[xid,str(branch),'rm_host_records','1']],'Original TC branch/lock facts differ')
        need((out/(label+'-counts.stdout')).read_bytes().strip()==b'0\t0\t0\t0','Original TC/Normal Undo not terminal')
        fences=(out/(label+'-final-fences.stdout')).read_text().splitlines()
        need(fences==([] if direction=='commit' else [xid+'\t'+str(branch)+'\t1']),'Undo cleanup/fence differs')
        need(json.loads((folder/'pending-reopened.json').read_bytes())==dict(xid=xid,branch_id=branch,state='Pending',pending=1),'Durable Pending reopening differs')
        need(json.loads((folder/'completed-reopened.json').read_bytes())==dict(xid=xid,branch_id=branch,state='Completed',pending=0,completed=1),'Durable Completed reopening differs')
        pending_bytes=(folder/'pending-journal.bin').read_bytes();final_bytes=(folder/'branches.log').read_bytes()
        need(pending_bytes.startswith(b'SRMJNL01') and len(pending_bytes)>8 and final_bytes.startswith(pending_bytes) and len(final_bytes)>len(pending_bytes),'Journal was replaced instead of appended')
        for name in ['end-started.json','end-result.json']:
            end=json.loads((folder/name).read_bytes());need(end['xid']==xid and end['attempts']==1,'Business end was resent')
        killed=json.loads((folder/'host-one-killed.json').read_bytes())
        one=json.loads((folder/'host-one-command.json').read_bytes());two=json.loads((folder/'host-two-command.json').read_bytes())
        need(killed['pid']==one['pid']==observation['host_one']['pid'] and killed['pending_observed'] and killed['exit_code']!=0,'First host death not observed')
        need(two['pid']==observation['host_two']['pid'] and two['pid']!=one['pid'],'Host two process identity differs')
        if database_tls:
            for host_name,user in [('host-one','host_tls_one'),('host-two','host_tls_two')]:
                settings=json.loads((folder/(host_name+'-host.json')).read_bytes())
                need(settings['database']['user']==user and settings['database']['tls']['mode']=='verify_identity','Host database identity policy differs')
                tls=settings['database']['tls'];material=Path(json.loads((out/'mysql-tls-material.json').read_bytes())['path'])
                need(tls==dict(mode='verify_identity',ca_pem=str(material/'ca.pem'),client_certificate_pem=str(material/'client.pem'),client_private_key_pem=str(material/'client.key.pem')),'Host TLS material differs')
                for suffix in ['-mysql-sessions']+(['-final-mysql-sessions'] if host_name=='host-two' else []):
                    lines=(out/(label+'-'+host_name+suffix+'.stdout')).read_text().splitlines()
                    need(lines,'No actual owned MySQL session')
                    for line in lines:
                        fields=line.split('\t');need(len(fields)==4 and fields[0].isdigit() and fields[1]==user and fields[2]=='TLSv1.3' and fields[3] not in ['', 'NULL'],'Actual MySQL TLS differs')
                need((out/(label+'-'+host_name+'-mysql-closed.stdout')).read_bytes().strip()==b'','Owned MySQL sessions survived host exit')
        need(json.loads((folder/'host-two-cleaned.json').read_bytes())==dict(pid=two['pid'],exit_code=0,listener_closed=True),'Second-host cleanup differs')
        started=[json.loads(line) for line in (folder/'host-two.stdout').read_bytes().splitlines()]
        need(len(started)==2 and started[0]==observation['host_two'] and started[1]==dict(schema_version=1,event='stopped',clean=True),'Host two restarted or failed cleanup')
        need(not (folder/'host-one.stderr').read_bytes() and not (folder/'host-two.stderr').read_bytes(),'Unexpected host diagnostics')
        need('test result: ok. 1 passed;' in (folder/'producer-stdout.log').read_text(),'Producer assertions did not run')
        def metric(name,key):
            text=(folder/name).read_text();return next(int(line.rsplit(' ',1)[1]) for line in text.splitlines() if line.startswith(key+' '))
        prefix='seata_rm_journal_branches{phase="'+direction+'",state="'
        need(metric('pending.metrics',prefix+'pending"}')==1 and metric('rejected.metrics',prefix+'pending"}')==1
            and metric('rejected.metrics',prefix+'completed"}')==0 and metric('completed.metrics',prefix+'pending"}')==0
            and metric('completed.metrics',prefix+'completed"}')==1,'Runtime journal transitions differ')
        recover='seata_rm_resource_attempts_total{phase="'+direction+'",operation="recover"}'
        need(metric('rejected.metrics',recover)>=1 and metric('completed.metrics',recover)>=2,'Pending did not enter actual recovery')
        need(metric('rejected.metrics','seata_mysql_control_total{operation="'+direction+'",outcome="before_commit_error"}')>=1,'Corrupt recovery did not fail')
        events=json.loads((folder/'proxy-events.json').read_bytes());frames=[]
        for row in events:
            if row['event']!='wire':continue
            need(row['payload_type']!=111,'Unexpected cleanup frame requires explicit audit')
            value=decoder.decode(row);value['direction']=row['direction'];frames.append(value)
        begins=[f for f in frames if f['code']==1];ends=[f for f in frames if f['code'] in [7,9]];registrations=[f for f in frames if f['code']==11]
        need(len(begins)==len(ends)==len(registrations)==1 and ends[0]['code']==(7 if direction=='commit' else 9) and ends[0]['xid']==xid,'Business request replay or direction changed')
        need(registrations[0]['xid']==xid and registrations[0]['resource']==phase['resource'] and registrations[0]['lock_key']==phase['lock'],'Original branch registration differs')
        ack=[f for f in frames if f['code']==12 and f['id']==registrations[0]['id'] and f['connection']==registrations[0]['connection']]
        need(len(ack)==1 and ack[0]['branch_id']==branch and ack[0]['result']==1,'Original registration receipt differs')
        rm=[f for f in frames if f['code']==103]
        if privileges:
            producer=json.loads((folder/'producer-command.json').read_bytes())
            binaries=json.loads((out/'rust-binaries.json').read_bytes())[version]
            need(producer['sha256']==binaries['producer']['sha256'] and producer['argv'][0]==binaries['producer']['path'],'Producer executable provenance differs')
            owners={producer['pid'],one['pid'],two['pid']};need(len(owners)==3,'Owned process identities overlap')
            connected={e['connection']:e for e in events if e['event']=='connected'}
            need(connected and all(e.get('client_pid') in owners and e.get('owner_api')=='GetExtendedTcpTable/TCP_TABLE_OWNER_PID_ALL' for e in connected.values()),'Owned TCP origin process differs')
            need(len(rm)>=3 and len({f['connection'] for f in rm})==len(rm),'Expected distinct original RM generations')
            roles=[connected[f['connection']]['client_pid'] for f in rm]
            ranks={producer['pid']:0,one['pid']:1,two['pid']:2}
            need(roles[0]==producer['pid'] and roles.count(producer['pid'])==1 and set(roles)==owners and [ranks[p] for p in roles]==sorted(ranks[p] for p in roles) and all(f['resource']==phase['resource'] for f in rm),'Host RM registration process provenance differs')
            first_requests=[f for f in rm if connected[f['connection']]['client_pid']==one['pid']]
            second_requests=[f for f in rm if connected[f['connection']]['client_pid']==two['pid']]
            need(all(f['sequence']<killed['proxy_sequence'] for f in first_requests) and all(f['sequence']>killed['proxy_sequence'] for f in second_requests),'RM generation crossed owned process death')
            first_connections={f['connection'] for f in first_requests};first_connection=first_requests[-1]['connection']
            second_connections={f['connection'] for f in second_requests};second_connection=second_requests[0]['connection']
        else:
            need(len(rm)==3,'Expected producer and two host RM registrations')
            first_connection=rm[1]['connection'];second_connection=rm[2]['connection'];second_connections={second_connection}
            first_connections={first_connection}
        for request in rm:
            replies=[f for f in frames if f['code']==104 and f['id']==request['id'] and f['connection']==request['connection']]
            need(len(replies)==1 and replies[0]['identified'],'Host was not identified by original TC')
        callbacks=[f for f in frames if f['code'] in [3,5]]
        need(callbacks and all(f['xid']==xid and f['branch_id']==branch and f['resource']==phase['resource'] and f['code']==(3 if direction=='commit' else 5) for f in callbacks),'Callback identity/direction changed')
        need(any(f['connection'] in first_connections and f['sequence']<killed['proxy_sequence'] for f in callbacks),'First host had no callback before death')
        replies=[f for f in frames if f['code']==(4 if direction=='commit' else 6) and f['connection'] in second_connections]
        failed=status_codes['PhaseTwo_CommitFailed_Retryable' if direction=='commit' else 'PhaseTwo_RollbackFailed_Retryable']
        success=status_codes['PhaseTwo_Committed' if direction=='commit' else 'PhaseTwo_Rollbacked']
        need(any(f['status']==failed for f in replies) and any(f['status']==success for f in replies),'Original TC did not observe rejection then success')
        need(all(f['xid']==xid and f['branch_id']==branch for f in replies),'Response identity changed')
        if privileges:
            need(all(f['connection'] in (first_connections|second_connections) for f in callbacks),'Callback targeted an unowned RM generation')
            need(all(sum(request['connection']==reply['connection'] and request['id']==reply['id'] for request in callbacks)==1 for reply in replies),'Callback reply lacks original generation/request pairing')
        errors=[e for e in events if e['event']=='stream_error']
        need(all(e['connection'] in first_connections and e['error_type']=='ConnectionResetError' and e['winerror']==10054 and e['pending_bytes']==0 for e in errors),'Unattributed or truncated stream error')
        proxy=json.loads((folder/'proxy-result.json').read_bytes())
        need(len(proxy['errors'])==len(errors) and not proxy['field_translation'] and not proxy['fault_injection'],'Proxy source differs')
        if renewal:
            tls=json.loads((folder/'transport-tls.json').read_bytes())
            old=sha(out/'certificates/client.der');new=sha(out/'certificates/renewed-client.der')
            need(old!=new and tls['expected_clients_sha256']==sorted([old,new]),'Certificate renewal did not change identity')
            need(tls['mutual_TLS'] and tls['TLS']=='TLSv1.3' and tls['stopped'] and not tls['handshake_errors'] and tls['active_handlers']==tls['active_writers']==0,'Renewal TLS lifecycle differs')
            connections={e['connection']:e['client_port'] for e in events if e['event']=='connected'}
            sessions=tls['sessions']
            need(len(sessions)==tls['accepted_connections']==len(connections),'Native/TLS connection coverage differs')
            for session in sessions:
                need(session['TLS']=='TLSv1.3' and session['closed'] and session['upstream_bytes']>0 and session['downstream_bytes']>0,'Incomplete actual TLS session')
                mapped=[connection for connection,port in connections.items() if port==session['backend_client_port']]
                need(len(mapped)==1,'Cannot attribute TLS session to actual TC stream')
                connection=mapped[0]
                need(session['peer_sha256']==(new if connection==second_connection else old),'Unexpected certificate on native stream')
            document=json.loads((folder/'client.json').read_bytes());need(document['transport']=='mutual_tls','Host transport downgraded')
            first=json.loads((folder/'host-one-host.json').read_bytes());second=json.loads((folder/'host-two-host.json').read_bytes())
            first_tls=first['tc_tls'];second_tls=second['tc_tls']
            need(first_tls['server_name']==second_tls['server_name']=='seata.example.test' and first_tls['roots_der']==second_tls['roots_der'],'TC trust boundary changed during renewal')
            need(sha(Path(first_tls['roots_der'][0]))==sha(out/'certificates/root.der') and sha(Path(first_tls['certificate_chain_der'][0]))==old
                and sha(Path(second_tls['certificate_chain_der'][0]))==new and first_tls['private_key_der']!=second_tls['private_key_der'],'Certificate/key replacement differs')
            need(Path(first_tls['private_key_der']).read_bytes()!=Path(second_tls['private_key_der']).read_bytes(),'Renewal reused old private key')
            need(json.loads((folder/'producer-tls.json').read_bytes())==dict(mutual_tls=True,peer_trust_binding=(out/'certificates/peer-trust-binding.bin').read_bytes().hex()),'Producer TC trust differs')
    if renewal:
        material=json.loads((out/'tls-material.json').read_bytes())
        need(material['private_keys_only_in_D'] and Path(material['path']).drive.upper()=='D:','Private material location differs')
        for row in material['certificates']:need(sha(out/row['path'])==row['sha256'],'Renewal public material differs')
        need(not any('key.der' in name or 'key.pem' in name for name in names),'Private material entered evidence')
    if database_tls:
        material=json.loads((out/'mysql-tls-material.json').read_bytes());folder=Path(material['path'])
        need(material['private_keys_only_in_D'] and folder.drive.upper()=='D:','MySQL private material location differs')
        for row in material['certificates']:need(sha(out/row['path'])==row['sha256']==sha(folder/Path(row['path']).name),'Actual MySQL certificate differs')
        private_names={name for name in names if 'key.der' in name or 'key.pem' in name or name.endswith('.p12')}
        if privileges:
            # 完整源码快照包含上游公开、已提交的固定测试密钥；只允许这个路径和原字节。
            published='source/third_party/rbdc/tests/fixtures/test_server_key.pem'
            need(private_names <= {published},'Private MySQL material entered evidence')
            if published in private_names:
                need(sha(out/published)=='2dfa4c9fbf07b6db02709ef3318d220912275b230349b045443cd0649daccadf','Published vendored test key differs')
        else:need(not private_names,'Private MySQL material entered evidence')
        need((out/'mysql-tls-policy.stdout').read_text().splitlines()==['1\tTLSv1.3','host_tls_one\tX509','host_tls_two\tX509'],'Database enforcement differs')
        observer=(out/'mysql-tls-observer.stdout').read_text()
        need(observer.startswith('CALL admission.host_tls_observe()\n') and 'performance_schema.session_status' in observer and 'Ssl_version' in observer and 'Ssl_cipher' in observer and 'CONNECTION_ID()' in observer.upper(),'Connection observer is not actual per-session status')
        create=next(c['argv'] for c in commands if c['label']=='create')
        need('--require-secure-transport=ON' in create and '--tls-version=TLSv1.3' in create and 'type=bind,source='+folder.as_posix()+',target=/seata-tls,readonly' in create,'Actual MySQL startup differs')
        jdbc=(out/'application.yml').read_text()
        need('useSSL=false' not in jdbc and 'sslMode=VERIFY_IDENTITY' in jdbc and 'trustCertificateKeyStoreType=PKCS12' in jdbc,'Original Java TC JDBC TLS downgraded')
        for version in versions:
            for scenario in ['wrong_root','wrong_san','missing_client','wrong_client','wrong_password']:
                case=out/'mysql-rejections'/version/scenario;refusal=json.loads((case/'result.json').read_bytes())
                need(refusal['exit_code']==1 and not refusal['tc_connected'] and not refusal['journal_exists'] and not (case/'branches.log').exists()
                    and (case/'host.stdout').read_bytes()==b'','Invalid database identity reached TC or journal')
                need(json.loads((case/'host.stderr').read_bytes())==dict(schema_version=1,event='error',stage='database_connect',exit_code=1,
                    client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False),'Database refusal leaked diagnostics')
                doc=json.loads((case/'host.json').read_bytes());tls=doc['database']['tls']
                expected=dict(mode='verify_identity',ca_pem=str(folder/'ca.pem'),client_certificate_pem=str(folder/'client.pem'),client_private_key_pem=str(folder/'client.key.pem'))
                if scenario=='wrong_root':expected['ca_pem']=str(folder/'other-ca.pem')
                if scenario=='missing_client':expected.pop('client_certificate_pem');expected.pop('client_private_key_pem')
                if scenario=='wrong_client':expected.update(client_certificate_pem=str(folder/'other-client.pem'),client_private_key_pem=str(folder/'other-client.key.pem'))
                need(tls==expected,'Database negative input differs')
                need(refusal['argv'][0]==json.loads((out/'rust-binaries.json').read_bytes())[version]['host']['path'],'Negative scenario used different host')
            for change,cert in [('wrong-san-install','wrong-san'),('correct-san-restore','server')]:
                argv=next(c['argv'] for c in commands if c['label']==version+'-'+change)
                need(argv[-1]=="SET GLOBAL ssl_cert='/seata-tls/"+cert+".pem'; SET GLOBAL ssl_key='/seata-tls/"+cert+".key.pem'; ALTER INSTANCE RELOAD TLS",'Server SAN change was not executed')
    print('HOST_RECOVERY_VERIFIED '+str(out),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--evidence',type=Path,required=True);parser.add_argument('--partial',action='store_true')
    args=parser.parse_args();verify(args.evidence.resolve(),not args.partial)
