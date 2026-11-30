"""Verify no-write XA permission sampling and same-host privilege-loss recovery."""
import argparse
import json
from pathlib import Path
import re
from validate_linux_xa_original_tc import load, need, sha, verify
from validate_linux_xa_environment import environment
from validate_xa_binding_retirement import retirement


def access(out):
    result=load(out/'result.json')
    need(result.get('xa_access') is True and result['access_containers']==2 and result['least_privilege'] and result['tc_mtls'],'XA access runtime scope differs')
    names={'branch_insert','branch_phase','branch_completed','guard_insert','prepare_phase','branch_select','witness_select','prepare_select','enrollment_select','guard_select','schema_lock','metadata_execute','recover_admin'}
    binding={'branch_insert','branch_phase','branch_completed','guard_insert','prepare_phase','recover_admin'}
    for version in ['1.99','1.85']:
        artifact=load(out/'access-artifacts.json')[version];binary=Path(artifact['path'])
        need(binary.read_bytes()[:4]==b'\x7fELF' and sha(binary)==artifact['sha256'] and 'xa' in artifact['compiler_artifact']['features'],'XA access component executable differs')
        started=load(out/('access-'+version+'-started.json'));ended=load(out/('access-'+version+'-ended.json'))
        need(started['State']['Running'] and started['State']['Pid']>0 and ended['Id']==started['Id'] and not ended['State']['Running'] and ended['State']['ExitCode']==0,'Actual XA access process differs')
        proof=load(out/('access-'+version+'-observations/proof/xa-rm-access.json'))
        need(len(proof['cases'])==13 and {row['permission'] for row in proof['cases']}==names and all(row['access_rejected'] and row['restored'] and row['binding_passed']==(row['permission'] in binding) for row in proof['cases'])
             and proof['data_rows']==0 and proof['invalid_budgets_rejected']==2,'XA permission loss/restoration matrix differs')
        retired=load(out/('access-'+version+'-observations/proof/xa-access-retirement.json'))
        need(retired['cancelled_connection']>0 and retired['timed_out_connection']>0 and retired['cancelled_connection']!=retired['timed_out_connection'] and retired['distinct_connections'] and retired['post_failure_check_passed'] and retired['active_host_sessions']==0,'XA access cancellation/deadline retirement differs')
        records=[]
        for raw in (out/('access-'+version+'-commands.stdout')).read_bytes().splitlines():
            connection,command,sql=raw.split(b'\t',2);records.append((int(connection),command.decode(),bytes.fromhex(sql.decode()).decode(errors='replace')))
        ids={id for id,command,sql in records if command=='Connect' and sql.startswith('host_tls_two@')}
        prepared=set()
        for id,command,sql in records:
            if id not in ids:continue
            query=sql.upper()
            need(not query.startswith('XA ') and query!='COMMIT','XA access sampling sent native XA/COMMIT')
            if re.match(r'^(INSERT|UPDATE|DELETE|REPLACE)\b',query) and ('SEATA_RS_XA_' in query or 'XA_MANAGED' in query):
                need(command=='Prepare','XA access sampling executed control/business DML')
                prepared.add(sql)
        need(len(prepared)==4 and any('SET phase=?,completed=?' in sql for sql in prepared) and any('seata_rs_xa_session_guard_v1' in sql for sql in prepared),'XA access fixed prepared permission coverage differs')
        for id in [retired['cancelled_connection'],retired['timed_out_connection']]:
            need(id in ids and any(cid==id and sql=='ROLLBACK' for cid,command,sql in records),'XA access cancelled/timed-out MySQL transaction did not roll back')
        for mode in ['normal','recover']:
            for direction in ['commit','rollback']:
                label=version+'-'+(mode+'-' if mode!='normal' else '')+direction;case=out/label
                for index in range(1,3 if mode=='recover' else 2):
                    need(load(case/f'host-{index}-configuration.json')['xa_permissions']=={'check_timeout_ms':2000},'Actual XA host did not enable permission readiness')
                if mode=='recover':verify_fault(out,case)
    return dict(status='verified',globals=8,permission_revocations=26,cancelled_probes=2,timed_out_probes=2,runtime_denials=4,whole_plan_complete=False)


def verify_fault(out,case):
    from java_writer_jdbc_profile_tc import ROOT,module
    wire=module('xa_access_independent_wire',ROOT/'tools/java-go-at-shared-lock/wire.py')
    frames=[wire.decode(row) for row in load(case/'proxy-events.json') if row.get('event')=='wire'];commit=case.name.endswith('-commit')
    proof=load(case/'permission-denied.json');checkpoint=load(case/'checkpoint.json')
    before=load(case/'permission-host-before.json')
    for phase in ['denied','restored']:
        state=load(case/('permission-host-'+phase+'.json'))
        need(state['Id']==before['Id'] and state['State']['Pid']==before['State']['Pid']==proof['pid'] and state['State']['StartedAt']==before['State']['StartedAt'],'Permission readiness replaced original XA host')
    need(before['Id']==load(case/'host-2-started.json')['Id'],'Permission loss tested a different host')
    probes=load(case/'probe-requests.json')
    for prefix,status in [('permission-initial-ready',200),('permission-denied-ready',503),('permission-restored-ready',200)]:
        rows=[r for r in probes if r['label'].startswith(prefix+'-') and r['status_line'].startswith(f'HTTP/1.1 {status} ')]
        need(rows and all((out/(case.name+'-'+r['label']+'.stdout')).read_bytes().startswith((r['status_line']+'\r\n').encode()) for r in rows),'Actual XA permission readiness transition missing')
    errors=proof['errors']
    expected_read="WHERE xid='"+checkpoint['xid']+"' AND branch_id="+checkpoint['branch_id']+" FOR UPDATE"
    need(errors and all(row[0]==1143 and row[1:4]==['42000',0,'host_tls_two'] and row[5]=='statement/com/Prepare' and row[6] is None
         and 'UPDATE command denied' in row[7] and "column 'phase'" in row[7] and row[8]>0
         and row[9].startswith('SELECT resource_id,server_uuid,schema_version,phase,completed,')
         and ('FROM seata_rs_xa_branch_v1 '+expected_read) in row[9] for row in errors),'Real XA callback control privilege failure missing')
    raw_errors=[]
    for path in out.glob(case.name+'-permission-errors-*.stdout'):
        raw_errors.extend(json.loads(row) for row in path.read_text().splitlines())
    need(all(row in raw_errors for row in errors),'Actual XA permission error observation missing')
    replies=[r for r in frames if r['code']==(4 if commit else 6)]
    success=[r for r in replies if r['result']==1 and r['status']==(5 if commit else 8)]
    failed=[r for r in replies if r['result']==0]
    need(success and failed and all(r['error']==0 and r['status']==(6 if commit else 9) and r['message']=='resource action not confirmed' and proof['revoke_after_sequence']<r['sequence']<success[0]['sequence'] for r in failed)
         and set(proof['failed_reply_sequences']).issubset({r['sequence'] for r in failed}) and proof['failed_reply_sequences'],'Original XA callback failure/success order differs')
    need(all(r['xid']==checkpoint['xid'] and str(r['branch_id'])==checkpoint['branch_id'] for r in failed),'Denied XA callback changed branch identity')
    need(proof['control']==[checkpoint['xid'].encode().hex().upper(),checkpoint['branch_id'],'0','0'] and proof['prepared_preserved'] and proof['business_rows']==0,'Permission failure advanced original XA state')
    pending=(case/'permission-pending.bin').read_bytes()
    need(pending.startswith((case/'pending-before-kill.bin').read_bytes()) and pending[20]==1 and (case/'observations/host-journal/branches.log').read_bytes().startswith(pending),'Permission loss replaced original Pending bytes')
    need((out/(case.name+'-permission-business.stdout')).read_bytes()==b'','Denied XA callback exposed business changes')
    commands=load(out/'commands.json')
    for suffix,statement in [('revoke',"REVOKE UPDATE(phase) ON admission.seata_rs_xa_branch_v1 FROM 'host_tls_two'@'%'"),('restore',"GRANT UPDATE(phase) ON admission.seata_rs_xa_branch_v1 TO 'host_tls_two'@'%'")]:
        need(any(row['label']==case.name+'-permission-'+suffix and row['argv'][-1]==statement and row['exit_code']==0 for row in commands),'Actual XA runtime revoke/restore differs')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);args=parser.parse_args()
    verify(args.packet);environment(args.packet);retirement(args.packet);print(access(args.packet))
