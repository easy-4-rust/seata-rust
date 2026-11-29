-- 独立二阶段宿主不需要阶段一提交尝试表或修改已持久摘要/见证的能力。
GRANT SELECT, INSERT, UPDATE, DELETE ON `admission`.`rm_host_records` TO 'host_tls_two'@'%';
GRANT SELECT ON `admission`.`seata_rs_at_resource_binding` TO 'host_tls_two'@'%';
GRANT SELECT, INSERT, DELETE ON `admission`.`undo_log` TO 'host_tls_two'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_at_branch_v1` TO 'host_tls_two'@'%';
GRANT UPDATE (phase, terminal, commit_authorized, commit_terminal, modified_at) ON `admission`.`seata_rs_at_branch_v1` TO 'host_tls_two'@'%';
GRANT EXECUTE ON PROCEDURE `admission`.`seata_rs_at_constraint_flags_v1` TO 'host_tls_two'@'%';
