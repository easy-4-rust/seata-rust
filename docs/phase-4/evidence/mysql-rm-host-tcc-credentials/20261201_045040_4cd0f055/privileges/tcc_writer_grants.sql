-- 分离部署的 Try 身份；不用于独立 Confirm/Cancel 回调。
-- LOCK TABLES 保留原锁读门闩，不额外放开协议列 UPDATE/DELETE。
GRANT LOCK TABLES ON `admission`.* TO 'tcc_tls_writer'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE ON `admission`.`tcc_managed` TO 'tcc_tls_writer'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_tcc_fence_v1` TO 'tcc_tls_writer'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_tcc_context_v1` TO 'tcc_tls_writer'@'%';
GRANT EXECUTE ON PROCEDURE `admission`.`seata_rs_at_constraint_flags_v1` TO 'tcc_tls_writer'@'%';
