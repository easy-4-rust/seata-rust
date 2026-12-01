"""Render TCC-only role assets and verify real non-root privilege boundaries."""
import json
import re
import subprocess


class TccSecurityGrants:
    USERS=['tcc_tls_writer','tcc_rm_one','tcc_rm_two']

    def __init__(self,root,out,sql,command,argv,password,save,db):
        self.root,self.out,self.sql,self.command,self.argv,self.password,self.save=root,out,sql,command,argv,password,save
        self.db=db
        self.configured=False;self.versions=set()

    def configure(self,version):
        target=self.out/'privileges';target.mkdir(exist_ok=True)
        if not self.configured:
            # 宽权限对照必须真正允许原地改写，然后窄模板才被认为补上边界。
            for user in self.USERS:
                self.sql('broad-grant-'+user,"GRANT ALL PRIVILEGES ON admission.* TO '"+user+"'@'%'")
                result=self.command('broad-context-update-'+user,self.argv(user)+['UPDATE seata_rs_tcc_context_v1 SET checksum=checksum WHERE 1=0'])
                if result.returncode:raise RuntimeError('Broad-role RED control did not exercise UPDATE')
                self.sql('revoke-broad-'+user,"REVOKE ALL PRIVILEGES, GRANT OPTION FROM '"+user+"'@'%'")
            body=(self.root/'crates/seata_db_mysql/migrations/012_seata_rs_at_constraint_flags.sql').read_text(encoding='utf-8')
            if body.count('CREATE PROCEDURE seata_rs_at_constraint_flags_v1')!=1:raise ValueError('Original metadata procedure missing')
            body=body.replace('CREATE PROCEDURE seata_rs_at_constraint_flags_v1',"CREATE DEFINER='tcc_metadata'@'%' PROCEDURE seata_rs_at_constraint_flags_v1")
            (target/'metadata-procedure.sql').write_text(body,encoding='utf-8')
            self.command('tcc-metadata-procedure',['docker','exec','-i','-e','MYSQL_PWD='+self.password,self.db,'mysql','-uroot','admission'],data=body.encode())
            self.render('at_metadata_grants.sql.in',dict(METADATA_USER='tcc_metadata'),target)
            self.configured=True
        self.render('tcc_writer_grants.sql.in',dict(WRITER_USER='tcc_tls_writer'),target)
        for user in ['tcc_rm_one','tcc_rm_two']:self.render('tcc_rm_grants.sql.in',dict(RM_USER=user),target,user)
        for user in self.USERS:self.sql('grant-observer-'+user,"GRANT EXECUTE ON PROCEDURE admission.host_tls_observe TO '"+user+"'@'%'")
        if version not in self.versions:
            for user in self.USERS:
                self.sql(version+'-grants-'+user,"SHOW GRANTS FOR '"+user+"'@'%'")
                self.boundaries(version,user)
            cross=[]
            for user in ['tcc_rm_one','tcc_rm_two']:
                wrong=self.argv(user)[3]
                argv=self.argv('tcc_tls_writer');argv[3]=wrong
                result=self.command('credential-cross-'+version+'-'+user,argv+['SELECT CURRENT_USER()'],expected=None)
                if not result.returncode or b'ERROR 1045' not in result.stderr:raise RuntimeError('RM credential authenticated as Try writer')
                cross.append(dict(source=user,target='tcc_tls_writer',exit_code=result.returncode,stderr=result.stderr.decode(errors='replace')))
            self.save(target/(version+'-credential-isolation.json'),cross)
            self.sql(version+'-metadata-facts',"SELECT User,Host,ssl_type,account_locked FROM mysql.user WHERE User IN ('tcc_metadata','tcc_tls_writer','tcc_rm_one','tcc_rm_two','tcc_tc') ORDER BY User; SHOW GRANTS FOR 'tcc_metadata'@'%'; SHOW CREATE PROCEDURE seata_rs_at_constraint_flags_v1")
            self.versions.add(version)

    def render(self,name,extra,target,suffix=''):
        values=dict(SCHEMA='admission',BUSINESS_TABLE='tcc_managed',ACCOUNT_HOST='%')|extra
        text=re.sub(r'\{\{([A-Z_]+)\}\}',lambda match:values[match[1]],(self.root/'deploy/mysql'/name).read_text(encoding='utf-8'))
        if '{{' in text or '}}' in text:raise ValueError('Unresolved grant parameter')
        label=name.removesuffix('.sql.in')+('-'+suffix if suffix else '')
        (target/(label+'.sql')).write_text(text,encoding='utf-8');self.sql('apply-'+label,text)

    def boundaries(self,version,user):
        writer=user=='tcc_tls_writer'
        probes=[
            ('identity',"SELECT CURRENT_USER(); SHOW SESSION STATUS LIKE 'Ssl_version'",True),
            ('context_lock','SELECT 1 FROM seata_rs_tcc_context_v1 LIMIT 0 FOR UPDATE',True),
            ('fence_lock','SELECT 1 FROM seata_rs_tcc_fence_v1 LIMIT 0 FOR UPDATE',True),
            ('business_read','SELECT id FROM tcc_managed LIMIT 0',True),
            ('business_insert','INSERT INTO tcc_managed(id,v) SELECT 999,1 WHERE FALSE',True),
            ('business_update','UPDATE tcc_managed SET v=v WHERE 1=0',True),
            ('business_delete','DELETE FROM tcc_managed WHERE 1=0',True),
            ('fence_insert','INSERT INTO seata_rs_tcc_fence_v1(xid,branch_id,resource_id,application_data,server_uuid,schema_version,status) SELECT 0,0,0,0,0,1,1 WHERE FALSE',True),
            ('fence_status','UPDATE seata_rs_tcc_fence_v1 SET status=status WHERE 1=0',not writer),
            ('fence_identity','UPDATE seata_rs_tcc_fence_v1 SET resource_id=resource_id WHERE 1=0',False),
            ('fence_application','UPDATE seata_rs_tcc_fence_v1 SET application_data=application_data WHERE 1=0',False),
            ('fence_delete','DELETE FROM seata_rs_tcc_fence_v1 WHERE 1=0',False),
            ('context_insert','INSERT INTO seata_rs_tcc_context_v1(xid,branch_id,revision,resource_id,registration_data,application_data,server_uuid,schema_version,checksum) SELECT 0,0,0,0,0,0,0,1,0 WHERE FALSE',writer),
            ('context_update','UPDATE seata_rs_tcc_context_v1 SET checksum=checksum WHERE 1=0',False),
            ('context_delete','DELETE FROM seata_rs_tcc_context_v1 WHERE 1=0',False),
            ('other_lock','LOCK TABLES tcc_security_hidden READ',False),
            ('permanent_create','CREATE TABLE tcc_forbidden(id INT)',False),
            ('temporary_create','CREATE TEMPORARY TABLE tcc_forbidden(id INT)',False),
            ('alter','ALTER TABLE tcc_security_hidden ADD COLUMN forbidden INT',False),
            ('drop','DROP TABLE tcc_security_hidden',False),
            ('account','CREATE USER tcc_forbidden@localhost ACCOUNT LOCK',False),
            ('system_accounts','SELECT User FROM mysql.user',False),
            ('global_setting','SET GLOBAL max_connections=1000',False),
            ('raw_fk_dictionary','SELECT COUNT(*) FROM information_schema.INNODB_FOREIGN',False),
            ('routine_alter','ALTER PROCEDURE seata_rs_at_constraint_flags_v1 COMMENT "forbidden"',False),
            ('observer_read','SELECT * FROM host_tls_sessions',False),
            ('tc_read','SELECT branch_id FROM branch_table LIMIT 0',False),
        ]
        rows=[]
        for name,statement,allowed in probes:
            value=self.command('privilege-'+version+'-'+user+'-'+name,self.argv(user)+[statement],expected=None)
            row=dict(name=name,statement=statement,allowed=allowed,exit_code=value.returncode,stdout=value.stdout.decode(errors='replace'),stderr=value.stderr.decode(errors='replace'));rows.append(row)
            self.save(self.out/'privileges'/(version+'-'+user+'-probes.json'),rows)
            if allowed:
                if value.returncode:raise RuntimeError('Allowed TCC capability rejected: '+user+'/'+name+': '+row['stderr'])
                if name=='identity' and value.stdout.decode().splitlines()!=[user+'@%','Ssl_version\tTLSv1.3']:raise ValueError('Original TLS principal differs')
            elif not value.returncode or not re.search(r'ERROR (1044|1142|1143|1227|1370)\b',row['stderr']):
                raise RuntimeError('Forbidden TCC capability admitted or failed for wrong reason: '+user+'/'+name+': '+row['stderr'])
