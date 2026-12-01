-- TC 自有持久调度；显式安装，不自动为旧会话补造任务。
CREATE TABLE IF NOT EXISTS seata_rs_tc_retry_v1 (
    xid VARBINARY(128) PRIMARY KEY,
    kind TINYINT UNSIGNED NOT NULL,
    state TINYINT UNSIGNED NOT NULL,
    attempts INT UNSIGNED NOT NULL,
    next_attempt_ms BIGINT NOT NULL,
    last_revision BIGINT UNSIGNED NOT NULL,
    INDEX idx_due(kind, state, next_attempt_ms, xid)
) ENGINE=InnoDB;
