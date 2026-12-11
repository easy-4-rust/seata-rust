"""Use exact pinned Java TCC fence DDL alongside an owned business action journal."""
import hashlib
from pathlib import Path
import tarfile
from tc250_runtime import schema_bytes

ARCHIVE=Path('D:/codex-builds/seata-official-250-preparation-20261201/apache-seata-2.5.0-incubating-src.tar.gz')


def schema():
    assert hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()=='65a6495a6f17aae8f7219dcc96ffd3303d9df33aec2fe55cc33d3e9656a15aa1'
    with tarfile.open(ARCHIVE,'r:gz') as archive:
        fence=archive.extractfile('apache-seata-2.5.0-incubating-src/script/client/tcc/db/mysql.sql').read()
    return (b'CREATE DATABASE business; USE business; CREATE TABLE orders(id BIGINT PRIMARY KEY,amount INT NOT NULL) ENGINE=InnoDB; INSERT INTO orders VALUES(1,100),(2,200);\n'
        +schema_bytes('script/client/at/db/mysql.sql')+b'\n'+fence+b'\n'
        +b'CREATE TABLE tcc_actions(xid VARCHAR(128) NOT NULL,branch_id BIGINT NOT NULL,phase VARCHAR(16) NOT NULL,order_id BIGINT NOT NULL,amount_delta INT NOT NULL,PRIMARY KEY(xid,branch_id,phase)) ENGINE=InnoDB;\n')
