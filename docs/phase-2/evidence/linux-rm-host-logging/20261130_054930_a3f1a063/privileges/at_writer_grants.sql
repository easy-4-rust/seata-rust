-- 仅由部署管理员渲染并审核后执行；账号、TLS 与 012 过程预先存在。
GRANT SELECT, INSERT, UPDATE, DELETE ON `admission`.`rm_host_records` TO 'host_tls_writer'@'%';
GRANT CREATE TEMPORARY TABLES ON `admission`.* TO 'host_tls_writer'@'%';
GRANT SELECT ON `admission`.`seata_rs_at_resource_binding` TO 'host_tls_writer'@'%';
GRANT SELECT, INSERT, DELETE ON `admission`.`undo_log` TO 'host_tls_writer'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_at_branch_v1` TO 'host_tls_writer'@'%';
GRANT UPDATE (phase, terminal, commit_authorized, commit_terminal, modified_at, first_phase_committed, undo_sha256) ON `admission`.`seata_rs_at_branch_v1` TO 'host_tls_writer'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_at_commit_attempt` TO 'host_tls_writer'@'%';
GRANT UPDATE (report_started, modified_at) ON `admission`.`seata_rs_at_commit_attempt` TO 'host_tls_writer'@'%';
GRANT EXECUTE ON PROCEDURE `admission`.`seata_rs_at_constraint_flags_v1` TO 'host_tls_writer'@'%';
