"""Apply explicit XA deployment grants and observe real separate-role refusals."""
import json
import re
import subprocess


class XaPrivileges:
    def __init__(self,root,work,out,db,command,sql,save,env,password):
        self.root,self.work,self.out,self.db=root,work,out,db
        self.command,self.sql,self.save,self.env,self.password=command,sql,save,env,password
        self.configured=False

    def configure(self,version):
        if not self.configured:
            self.sql('least-xa-accounts',f"CREATE USER 'xa_tls_writer'@'%' IDENTIFIED BY '{self.password}' REQUIRE X509; CREATE USER 'xa_metadata'@'%' IDENTIFIED BY '{self.password}' ACCOUNT LOCK; CREATE TABLE xa_priv_ddl_probe(id INT) ENGINE=InnoDB")
            body=(self.root/'crates/seata_db_mysql/migrations/012_seata_rs_at_constraint_flags.sql').read_text(encoding='utf-8')
            assert body.count('CREATE PROCEDURE seata_rs_at_constraint_flags_v1')==1
            body=body.replace('CREATE PROCEDURE seata_rs_at_constraint_flags_v1',"CREATE DEFINER='xa_metadata'@'%' PROCEDURE seata_rs_at_constraint_flags_v1")
            target=self.out/'privileges';target.mkdir(exist_ok=True)
            (target/'metadata-procedure.sql').write_text(body,encoding='utf-8')
            self.command('least-xa-procedure',['docker','exec','-i','-e','MYSQL_PWD='+self.password,self.db,'mysql','-uroot','admission'],data=body.encode())
            self.command('least-xa-broad-identity-write',self.probe_argv('host_tls_one')+['UPDATE seata_rs_xa_branch_v1 SET resource_id=resource_id WHERE 1=0'])
            for user in ['xa_tls_writer','host_tls_one','host_tls_two']:
                self.sql('least-xa-revoke-'+user,f"REVOKE ALL PRIVILEGES, GRANT OPTION FROM '{user}'@'%'")
            values=dict(SCHEMA='admission',BUSINESS_TABLE='xa_managed',WRITER_USER='xa_tls_writer',METADATA_USER='xa_metadata',ACCOUNT_HOST='%')
            for name,extra in [('at_metadata_grants.sql.in',{}),('xa_writer_grants.sql.in',{}),('xa_rm_grants.sql.in',dict(RM_USER='host_tls_one')),('xa_rm_grants.sql.in',dict(RM_USER='host_tls_two'))]:
                settings=values|extra;text=re.sub(r'\{\{([A-Z_]+)\}\}',lambda m:settings[m[1]],(self.root/'deploy/mysql'/name).read_text(encoding='utf-8'))
                assert '{{' not in text and '}}' not in text
                label=name.removesuffix('.sql.in')+('-'+extra['RM_USER'] if extra else '')
                (target/(label+'.sql')).write_text(text,encoding='utf-8');self.sql('least-xa-'+label,text)
            for user in ['xa_tls_writer','host_tls_one','host_tls_two']:
                self.sql('least-xa-observer-'+user,f"GRANT EXECUTE ON PROCEDURE admission.host_tls_observe TO '{user}'@'%'")
            self.sql('least-xa-definer-facts',"SELECT User,Host,ssl_type,account_locked FROM mysql.user WHERE User IN ('xa_tls_writer','host_tls_one','host_tls_two','xa_metadata') ORDER BY User; SHOW GRANTS FOR 'xa_metadata'@'%'; SHOW CREATE PROCEDURE seata_rs_at_constraint_flags_v1")
            self.sql('least-xa-procedure-contract',"SELECT DEFINER,SECURITY_TYPE,SQL_DATA_ACCESS FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA='admission' AND ROUTINE_NAME='seata_rs_at_constraint_flags_v1'")
            self.configured=True
        for user in ['xa_tls_writer','host_tls_one','host_tls_two']:
            self.sql('least-xa-'+version+'-grants-'+user,f"SHOW GRANTS FOR '{user}'@'%'")
            self.boundaries(version,user)

    def boundaries(self,version,user):
        probes=[('identity',"SELECT CURRENT_USER(); SHOW SESSION STATUS LIKE 'Ssl_version'",True),
            ('locking_read','SELECT 1 FROM seata_rs_xa_commit_witness_v1 LIMIT 0 FOR UPDATE',True),
            ('lock_without_select','LOCK TABLES xa_priv_ddl_probe READ',False),
            ('permanent_create','CREATE TABLE xa_priv_forbidden(id INT)',False),
            ('temporary_create','CREATE TEMPORARY TABLE xa_priv_forbidden(id INT)',False),
            ('alter','ALTER TABLE xa_priv_ddl_probe ADD COLUMN forbidden INT',False),
            ('drop','DROP TABLE xa_priv_ddl_probe',False),
            ('system_accounts','SELECT User FROM mysql.user',False),
            ('global_setting','SET GLOBAL max_connections=1000',False),
            ('raw_fk_dictionary','SELECT COUNT(*) FROM information_schema.INNODB_FOREIGN',False),
            ('routine_replace','ALTER PROCEDURE seata_rs_at_constraint_flags_v1 SQL SECURITY INVOKER',False),
            ('tc_read','SELECT xid FROM global_table LIMIT 0',False),
            ('branch_identity','UPDATE seata_rs_xa_branch_v1 SET resource_id=resource_id WHERE 1=0',False),
            ('witness_update','UPDATE seata_rs_xa_commit_witness_v1 SET phase=phase WHERE 1=0',False),
            ('enrollment_update','UPDATE seata_rs_xa_guard_enrollment_v1 SET phase=phase WHERE 1=0',False),
            ('guard_update','UPDATE seata_rs_xa_session_guard_v1 SET phase=phase WHERE 1=0',False),
            ('prepare_completed','UPDATE seata_rs_xa_prepare_evidence_v1 SET completed=completed WHERE 1=0',False)]
        for short in ['branch','commit_witness','prepare_evidence','guard_enrollment','session_guard']:
            probes.append(('delete_'+short,f'DELETE FROM seata_rs_xa_{short}_v1 WHERE 1=0',False))
        if user=='xa_tls_writer':
            probes += [('branch_phase','UPDATE seata_rs_xa_branch_v1 SET phase=phase WHERE 1=0',False),('prepare_phase','UPDATE seata_rs_xa_prepare_evidence_v1 SET phase=phase WHERE 1=0',False),('xa_recover','XA RECOVER',False)]
        else:
            probes += [('business_read','SELECT id FROM xa_managed LIMIT 0',False),('business_insert','INSERT INTO xa_managed(id,v) SELECT 999,1 WHERE FALSE',False),('business_update','UPDATE xa_managed SET v=v WHERE 1=0',False),('business_delete','DELETE FROM xa_managed WHERE 1=0',False),
                ('witness_insert','INSERT INTO seata_rs_xa_commit_witness_v1(xid,branch_id,resource_id,server_uuid) SELECT 0,0,0,0 WHERE FALSE',False),
                ('prepare_insert','INSERT INTO seata_rs_xa_prepare_evidence_v1(xid,branch_id,resource_id,server_uuid) SELECT 0,0,0,0 WHERE FALSE',False),
                ('enrollment_insert','INSERT INTO seata_rs_xa_guard_enrollment_v1(xid,branch_id,resource_id,server_uuid) SELECT 0,0,0,0 WHERE FALSE',False),('xa_recover','XA RECOVER',True)]
        argv=self.probe_argv(user)
        rows=[]
        for name,statement,allowed in probes:
            result=subprocess.run(argv+[statement],cwd=self.work,env=self.env,capture_output=True,timeout=20)
            row=dict(name=name,argv=argv+[statement],expected_allowed=allowed,exit_code=result.returncode,stdout=result.stdout.decode(errors='replace'),stderr=result.stderr.decode(errors='replace'))
            rows.append(row);self.save(self.out/'privileges'/(version+'-'+user+'-probes.json'),rows)
            if allowed:
                assert result.returncode==0,(version,user,name,row)
                if name=='identity':assert result.stdout.decode().splitlines()==[user+'@%','Ssl_version\tTLSv1.3']
            elif user=='xa_tls_writer' and name=='xa_recover':
                assert result.returncode!=0 and re.search(r'ERROR 1401 \(XAE03\).*XAER_RMERR',row['stderr']),(version,user,name,row)
                self.sql('least-xa-'+version+'-recover-control-grant',"GRANT XA_RECOVER_ADMIN ON *.* TO 'xa_tls_writer'@'%'")
                try:
                    positive=self.command('least-xa-'+version+'-recover-control-positive',argv+['XA RECOVER'])
                    assert positive.stdout==b''
                finally:self.sql('least-xa-'+version+'-recover-control-revoke',"REVOKE XA_RECOVER_ADMIN ON *.* FROM 'xa_tls_writer'@'%'")
                after=subprocess.run(argv+['XA RECOVER'],cwd=self.work,env=self.env,capture_output=True,timeout=20)
                control=dict(before=row,granted_exit_code=positive.returncode,granted_stdout=positive.stdout.decode(),after_exit_code=after.returncode,after_stderr=after.stderr.decode())
                self.save(self.out/'privileges'/(version+'-recover-permission-control.json'),control)
                assert after.returncode!=0 and re.search(r'ERROR 1401 \(XAE03\).*XAER_RMERR',control['after_stderr'])
                self.sql('least-xa-'+version+'-writer-grants-after-control',"SHOW GRANTS FOR 'xa_tls_writer'@'%'")
            else:assert result.returncode!=0 and re.search(r'ERROR (1044|1142|1143|1227|1370)\b',row['stderr']),(version,user,name,row)

    def probe_argv(self,user):
        return ['docker','exec','-e','MYSQL_PWD='+self.password,self.db,'mysql','--ssl-mode=VERIFY_IDENTITY','--ssl-ca=/seata-tls/ca.pem','--ssl-cert=/seata-tls/client.pem','--ssl-key=/seata-tls/client.key.pem','-h127.0.0.1','-u'+user,'-r','-N','-B','admission','-e']

    def client_options(self):
        return ['-e','SEATA_XA_WRITER_USER=xa_tls_writer']
