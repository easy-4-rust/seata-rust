-- Rust TC 自有持久化；由部署管理员显式安装，不改 Java TC/RM 表。
CREATE TABLE IF NOT EXISTS seata_rs_tc_revision_v1 (
    xid VARBINARY(128) PRIMARY KEY,
    transaction_id BIGINT NOT NULL UNIQUE,
    revision BIGINT UNSIGNED NOT NULL
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS seata_rs_tc_global_v1 (
    xid VARBINARY(128) PRIMARY KEY,
    transaction_id BIGINT NOT NULL UNIQUE,
    status TINYINT UNSIGNED NOT NULL,
    begin_time BIGINT NOT NULL,
    timeout INT NOT NULL,
    payload LONGBLOB NOT NULL,
    checksum BINARY(32) NOT NULL,
    INDEX idx_status_time(status, begin_time, transaction_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS seata_rs_tc_branch_v1 (
    branch_id BIGINT PRIMARY KEY,
    xid VARBINARY(128) NOT NULL,
    payload LONGBLOB NOT NULL,
    checksum BINARY(32) NOT NULL,
    INDEX idx_xid(xid, branch_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS seata_rs_tc_receipt_v1 (
    operation_id VARBINARY(128) PRIMARY KEY,
    xid VARBINARY(128) NOT NULL,
    digest BINARY(32) NOT NULL,
    revision BIGINT UNSIGNED NOT NULL,
    INDEX idx_xid(xid)
) ENGINE=InnoDB;
