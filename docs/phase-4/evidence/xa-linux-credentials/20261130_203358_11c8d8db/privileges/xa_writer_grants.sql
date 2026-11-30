-- 仅分离部署的第一阶段；同进程回调须另经审查合并宿主模板。
-- 既有 FOR UPDATE 门闩要求锁权限；不授予协议 UPDATE/DELETE 的替代能力。
GRANT LOCK TABLES ON `admission`.* TO 'xa_tls_writer'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE ON `admission`.`xa_managed` TO 'xa_tls_writer'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_xa_branch_v1` TO 'xa_tls_writer'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_xa_commit_witness_v1` TO 'xa_tls_writer'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_xa_prepare_evidence_v1` TO 'xa_tls_writer'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_xa_guard_enrollment_v1` TO 'xa_tls_writer'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_xa_session_guard_v1` TO 'xa_tls_writer'@'%';
GRANT EXECUTE ON PROCEDURE `admission`.`seata_rs_at_constraint_flags_v1` TO 'xa_tls_writer'@'%';
