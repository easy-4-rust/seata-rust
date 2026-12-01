-- 显式升级 TC 自有表；不触碰 Java lock_table 或业务表。
CREATE TABLE IF NOT EXISTS seata_rs_tc_row_lock_v1 (
    row_key BINARY(32) PRIMARY KEY,
    resource_id VARBINARY(1024) NOT NULL,
    table_name VARBINARY(256) NOT NULL,
    primary_key VARBINARY(512) NOT NULL,
    owner_xid VARBINARY(128) NOT NULL,
    INDEX idx_owner(owner_xid)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS seata_rs_tc_lock_claim_v1 (
    row_key BINARY(32) NOT NULL,
    branch_id BIGINT NOT NULL,
    owner_xid VARBINARY(128) NOT NULL,
    PRIMARY KEY(row_key, branch_id),
    INDEX idx_branch(branch_id),
    INDEX idx_owner(owner_xid)
) ENGINE=InnoDB;
