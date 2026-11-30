"""Post-run request inventory: every named privilege claim must retain its actual SQL."""
import argparse
from pathlib import Path
from java_writer_jdbc_profile_tc import PASSWORD
from validate_linux_xa_original_tc import load, need, verify
from validate_linux_xa_environment import environment
from validate_linux_xa_privileges import privileges
from validate_xa_binding_retirement import retirement


def probe_queries(out):
    owner=load(out/'result.json')['owner']
    shared={
        'identity':"SELECT CURRENT_USER(); SHOW SESSION STATUS LIKE 'Ssl_version'",
        'locking_read':'SELECT 1 FROM seata_rs_xa_commit_witness_v1 LIMIT 0 FOR UPDATE',
        'lock_without_select':'LOCK TABLES xa_priv_ddl_probe READ',
        'permanent_create':'CREATE TABLE xa_priv_forbidden(id INT)',
        'temporary_create':'CREATE TEMPORARY TABLE xa_priv_forbidden(id INT)',
        'alter':'ALTER TABLE xa_priv_ddl_probe ADD COLUMN forbidden INT',
        'drop':'DROP TABLE xa_priv_ddl_probe',
        'system_accounts':'SELECT User FROM mysql.user',
        'global_setting':'SET GLOBAL max_connections=1000',
        'raw_fk_dictionary':'SELECT COUNT(*) FROM information_schema.INNODB_FOREIGN',
        'routine_replace':'ALTER PROCEDURE seata_rs_at_constraint_flags_v1 SQL SECURITY INVOKER',
        'tc_read':'SELECT xid FROM global_table LIMIT 0',
        'branch_identity':'UPDATE seata_rs_xa_branch_v1 SET resource_id=resource_id WHERE 1=0',
        'witness_update':'UPDATE seata_rs_xa_commit_witness_v1 SET phase=phase WHERE 1=0',
        'enrollment_update':'UPDATE seata_rs_xa_guard_enrollment_v1 SET phase=phase WHERE 1=0',
        'guard_update':'UPDATE seata_rs_xa_session_guard_v1 SET phase=phase WHERE 1=0',
        'prepare_completed':'UPDATE seata_rs_xa_prepare_evidence_v1 SET completed=completed WHERE 1=0',
        'xa_recover':'XA RECOVER',
    }
    for table in ['branch','commit_witness','prepare_evidence','guard_enrollment','session_guard']:
        shared['delete_'+table]=f'DELETE FROM seata_rs_xa_{table}_v1 WHERE 1=0'
    writer={'branch_phase':'UPDATE seata_rs_xa_branch_v1 SET phase=phase WHERE 1=0','prepare_phase':'UPDATE seata_rs_xa_prepare_evidence_v1 SET phase=phase WHERE 1=0'}
    host={'business_read':'SELECT id FROM xa_managed LIMIT 0','business_insert':'INSERT INTO xa_managed(id,v) SELECT 999,1 WHERE FALSE','business_update':'UPDATE xa_managed SET v=v WHERE 1=0','business_delete':'DELETE FROM xa_managed WHERE 1=0',
        'witness_insert':'INSERT INTO seata_rs_xa_commit_witness_v1(xid,branch_id,resource_id,server_uuid) SELECT 0,0,0,0 WHERE FALSE',
        'prepare_insert':'INSERT INTO seata_rs_xa_prepare_evidence_v1(xid,branch_id,resource_id,server_uuid) SELECT 0,0,0,0 WHERE FALSE',
        'enrollment_insert':'INSERT INTO seata_rs_xa_guard_enrollment_v1(xid,branch_id,resource_id,server_uuid) SELECT 0,0,0,0 WHERE FALSE'}
    checked=0
    for version in ['1.99','1.85']:
        for user in ['xa_tls_writer','host_tls_one','host_tls_two']:
            expected=shared|(writer if user=='xa_tls_writer' else host)
            rows=load(out/'privileges'/(version+'-'+user+'-probes.json'))
            need({row['name'] for row in rows}==set(expected),'Named XA privilege SQL inventory differs')
            prefix=['docker','exec','-e','MYSQL_PWD='+PASSWORD,'xa-linux-db-'+owner.lower(),'mysql','--ssl-mode=VERIFY_IDENTITY','--ssl-ca=/seata-tls/ca.pem','--ssl-cert=/seata-tls/client.pem','--ssl-key=/seata-tls/client.key.pem','-h127.0.0.1','-u'+user,'-r','-N','-B','admission','-e']
            for row in rows:
                need(row['argv']==prefix+[expected[row['name']]],'Actual named XA privilege SQL/user/schema differs: '+row['name'])
                checked+=1
    return dict(status='verified',exact_named_probe_requests=checked,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);args=parser.parse_args()
    verify(args.packet);environment(args.packet);retirement(args.packet);print(privileges(args.packet));print(probe_queries(args.packet))
