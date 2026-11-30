-- TCC Confirm/Cancel 执行业务 SQL，不能复用没有业务权限的 XA 宿主模板。
-- 上下文仅可读取；Fence 可插入空回滚行，仅 status 可更新，历史不能删除。
GRANT LOCK TABLES ON `admission`.* TO 'tcc_rm_two'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE ON `admission`.`tcc_managed` TO 'tcc_rm_two'@'%';
GRANT SELECT, INSERT ON `admission`.`seata_rs_tcc_fence_v1` TO 'tcc_rm_two'@'%';
GRANT UPDATE (status) ON `admission`.`seata_rs_tcc_fence_v1` TO 'tcc_rm_two'@'%';
GRANT SELECT ON `admission`.`seata_rs_tcc_context_v1` TO 'tcc_rm_two'@'%';
GRANT EXECUTE ON PROCEDURE `admission`.`seata_rs_at_constraint_flags_v1` TO 'tcc_rm_two'@'%';
