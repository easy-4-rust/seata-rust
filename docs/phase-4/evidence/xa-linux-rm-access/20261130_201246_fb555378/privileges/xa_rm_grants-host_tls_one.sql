-- 二阶段宿主不执行业务 SQL，不签发原生产者提交见证；全局恢复权限属于管理信任域。
-- 既有 FOR UPDATE 门闩要求锁权限；不授予协议 UPDATE/DELETE 的替代能力。
GRANT LOCK TABLES ON `admission`.* TO 'host_tls_one'@'%';
GRANT XA_RECOVER_ADMIN ON *.* TO 'host_tls_one'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_xa_branch_v1` TO 'host_tls_one'@'%';
GRANT UPDATE (phase, completed) ON `admission`.`seata_rs_xa_branch_v1` TO 'host_tls_one'@'%';
GRANT SELECT ON `admission`.`seata_rs_xa_commit_witness_v1` TO 'host_tls_one'@'%';
GRANT SELECT ON `admission`.`seata_rs_xa_prepare_evidence_v1` TO 'host_tls_one'@'%';
GRANT UPDATE (phase) ON `admission`.`seata_rs_xa_prepare_evidence_v1` TO 'host_tls_one'@'%';
GRANT SELECT ON `admission`.`seata_rs_xa_guard_enrollment_v1` TO 'host_tls_one'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_xa_session_guard_v1` TO 'host_tls_one'@'%';
GRANT EXECUTE ON PROCEDURE `admission`.`seata_rs_at_constraint_flags_v1` TO 'host_tls_one'@'%';
