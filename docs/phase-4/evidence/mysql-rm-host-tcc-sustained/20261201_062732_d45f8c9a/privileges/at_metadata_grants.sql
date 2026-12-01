-- 定义者必须 ACCOUNT LOCK；不能将这些权限授予运行账号。
GRANT TRIGGER ON `admission`.* TO 'tcc_metadata'@'%';
GRANT REFERENCES ON *.* TO 'tcc_metadata'@'%';
GRANT EXECUTE ON PROCEDURE `admission`.`seata_rs_at_constraint_flags_v1` TO 'tcc_metadata'@'%';
