"""Owned runtime column-privilege loss; preserve Pending and restore the same host."""
import json
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT, module


def setup_history(version,sql):
    if version=='1.99':
        sql('access-thread-observer',"ALTER TABLE host_tls_sessions ADD COLUMN thread_id BIGINT UNSIGNED; DROP PROCEDURE host_tls_observe; CREATE PROCEDURE host_tls_observe() SQL SECURITY DEFINER INSERT INTO host_tls_sessions SELECT CONNECTION_ID(),SUBSTRING_INDEX(USER(),'@',1),(SELECT VARIABLE_VALUE FROM performance_schema.session_status WHERE VARIABLE_NAME='Ssl_version'),(SELECT VARIABLE_VALUE FROM performance_schema.session_status WHERE VARIABLE_NAME='Ssl_cipher'),(SELECT THREAD_ID FROM performance_schema.threads WHERE PROCESSLIST_ID=CONNECTION_ID())")
        for user in ['xa_tls_writer','host_tls_one','host_tls_two']:
            sql('access-observer-'+user,f"GRANT EXECUTE ON PROCEDURE admission.host_tls_observe TO '{user}'@'%'")
    sql('access-history-'+version,"UPDATE performance_schema.setup_consumers SET ENABLED='YES' WHERE NAME IN ('events_statements_current','events_statements_history_long'); UPDATE performance_schema.setup_instruments SET ENABLED='YES',TIMED='YES' WHERE NAME LIKE 'statement/%'")


class XaAccessFault:
    def __init__(self,host):
        self.host=host;self.label=host.case.name;self.attempt=0
        self.wire=module('xa_access_fault_wire',ROOT/'tools/java-go-at-shared-lock/wire.py')

    def revoke(self):
        h=self.host;name=h.hosts[-1]
        h.wait(lambda:h.fetch('permission-initial-ready',200),name,20)
        self.before=h.inspect(name);h.save(h.out/'permission-host-before.json',self.before)
        self.sequence=max((r['sequence'] for r in h.tc_mtls.events()),default=0)
        h.sql(self.label+'-permission-clear-errors','TRUNCATE TABLE performance_schema.events_statements_history_long')
        h.sql(self.label+'-permission-revoke',"REVOKE UPDATE(phase) ON admission.seata_rs_xa_branch_v1 FROM 'host_tls_two'@'%'")
        h.sql(self.label+'-permission-revoked-grants',"SHOW GRANTS FOR 'host_tls_two'@'%'")
        h.wait(lambda:h.fetch('permission-denied-ready',503),name,20)

    def verify_and_restore(self):
        h=self.host;name=h.hosts[-1];commit=self.label.endswith('-commit')
        def denied():
            checkpoint=json.loads((h.case/'proof/platform-prepared.json').read_bytes())
            identity="WHERE xid='"+checkpoint['xid']+"' AND branch_id="+str(int(checkpoint['branch_id']))+" FOR UPDATE"
            # Failed COM_STMT_PREPARE has NULL SQL_TEXT; correlate the exclusive branch lease and column error.
            query="SELECT CAST(JSON_ARRAY(e.MYSQL_ERRNO,e.RETURNED_SQLSTATE,e.ROWS_AFFECTED,h.account,e.THREAD_ID,e.EVENT_NAME,e.SQL_TEXT,e.MESSAGE_TEXT,h.id,CAST(g.argument AS CHAR)) AS CHAR) FROM performance_schema.events_statements_history_long e JOIN host_tls_sessions h ON h.thread_id=e.THREAD_ID JOIN mysql.general_log g ON g.thread_id=h.id WHERE e.MYSQL_ERRNO=1143 AND h.account='host_tls_two' AND e.EVENT_NAME='statement/com/Prepare' AND e.MESSAGE_TEXT LIKE '%UPDATE command denied%column%phase%' AND g.command_type='Execute' AND g.argument LIKE 'SELECT resource_id,server_uuid,schema_version,phase,completed,%FROM seata_rs_xa_branch_v1 "+identity.replace("'", "''")+"'"
            raw=h.sql(self.label+'-permission-errors-'+str(self.attempt),query);self.attempt+=1
            self.errors=[json.loads(row) for row in raw.splitlines()]
            frames=[self.wire.decode(r) for r in h.tc_mtls.events() if r.get('event')=='wire']
            self.failed=[r for r in frames if r['code']==(4 if commit else 6) and r['result']==0 and r['status']==(6 if commit else 9) and r['sequence']>self.sequence]
            return bool(self.errors and self.failed)
        try:
            h.wait(denied,name,25)
        except BaseException:
            # 失败保留独立数据库和进程现场，不能把观察不到的错误当作通过。
            h.sql(self.label+'-permission-diagnostic-errors',"SELECT CAST(JSON_ARRAY(e.MYSQL_ERRNO,e.RETURNED_SQLSTATE,e.ROWS_AFFECTED,e.THREAD_ID,e.EVENT_NAME,e.SQL_TEXT) AS CHAR) FROM performance_schema.events_statements_history_long e WHERE e.MYSQL_ERRNO<>0 ORDER BY e.THREAD_ID,e.EVENT_ID")
            h.sql(self.label+'-permission-diagnostic-sessions','SELECT * FROM host_tls_sessions')
            h.sql(self.label+'-permission-diagnostic-commands','SELECT thread_id,command_type,HEX(argument) FROM mysql.general_log ORDER BY event_time,thread_id')
            h.command(self.label+'-permission-diagnostic-host',['docker','logs',name])
            raise
        assert all(r[0] in [1142,1143] and r[1:4]==['42000',0,'host_tls_two'] for r in self.errors)
        state=h.inspect(name);h.save(h.out/'permission-host-denied.json',state)
        assert state['Id']==self.before['Id'] and state['State']['Pid']==self.before['State']['Pid']
        checkpoint=json.loads((h.case/'proof/platform-prepared.json').read_bytes());xid=checkpoint['xid'];branch=int(checkpoint['branch_id'])
        control=h.sql(self.label+'-permission-control',f"SELECT HEX(xid),branch_id,phase,completed FROM seata_rs_xa_branch_v1 WHERE xid=X'{xid.encode().hex()}' AND branch_id={branch}").strip().decode().split('\t')
        assert control==[xid.encode().hex().upper(),str(branch),'0','0']
        assert h.sql(self.label+'-permission-business','SELECT id,v FROM xa_managed ORDER BY id')==b''
        prepared=h.sql(self.label+'-permission-prepared','XA RECOVER CONVERT XID');qualifier=('-'+str(branch)).encode()
        expected=f'9752\t{len(xid.encode())}\t{len(qualifier)}\t0x{(xid.encode()+qualifier).hex()}'
        assert prepared.decode().strip().lower()==expected.lower()
        pending=(h.case/'host-journal/branches.log').read_bytes();assert pending.startswith((h.out/'pending-before-kill.bin').read_bytes()) and pending[20]==1
        (h.out/'permission-pending.bin').write_bytes(pending)
        h.save(h.out/'permission-denied.json',dict(revoke_after_sequence=self.sequence,failed_reply_sequences=[r['sequence'] for r in self.failed],errors=self.errors,control=control,prepared_preserved=True,business_rows=0,pid=state['State']['Pid']))
        h.sql(self.label+'-permission-restore',"GRANT UPDATE(phase) ON admission.seata_rs_xa_branch_v1 TO 'host_tls_two'@'%'")
        h.sql(self.label+'-permission-restored-grants',"SHOW GRANTS FOR 'host_tls_two'@'%'")
        h.wait(lambda:h.fetch('permission-restored-ready',200),name,20)
        after=h.inspect(name);h.save(h.out/'permission-host-restored.json',after)
        assert after['Id']==self.before['Id'] and after['State']['Pid']==self.before['State']['Pid']
