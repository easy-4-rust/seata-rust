-- 仅用于经审计的全新编号域；不能据当前表的 MAX 猜测已删除历史编号。
CREATE TABLE IF NOT EXISTS seata_rs_tc_id_v1 (
    slot TINYINT UNSIGNED PRIMARY KEY,
    next_id BIGINT NOT NULL
) ENGINE=InnoDB;
INSERT INTO seata_rs_tc_id_v1(slot,next_id) VALUES(1,1)
    ON DUPLICATE KEY UPDATE slot=slot;
CREATE TABLE IF NOT EXISTS seata_rs_tc_id_receipt_v1 (
    operation_id VARBINARY(128) PRIMARY KEY,
    request_hash BINARY(32) NOT NULL,
    allocated_id BIGINT NOT NULL UNIQUE
) ENGINE=InnoDB;
