"""Pinned original 2.5 runtime, schema and launch contract; no replacement classes."""
import json
import tarfile
from pathlib import Path
from verify_tc_250_preparation import verify

ROOT=Path(__file__).resolve().parents[2]
PREPARATION=ROOT/'docs/phase-4/evidence/tc-version-matrix/preparation-20261201'
DRIVER=Path('D:/codex-builds/java-writer-jdbc-profile-20261128_124805_b9ba7380/mysql-connector-java-8.0.27.jar')
DRIVER_SHA='d670e85fa1075a80d91b8f17dbd620d76717bc20c74ab4aea8356e37a8545ffe'
MYSQL='sha256:a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902'
JRE='sha256:541b08fc7f494edf14e436ff6bfb55767e4a115c87bfc547b8c5de957b58737f'
PASSWORD='seata-mysql-fixture-only'


def load(path):return json.loads(path.read_bytes())


def original_profile():
    verification=verify(PREPARATION)
    return load(PREPARATION/'runtime-profile.json'),verification


def java_arguments():
    return ['-XX:ActiveProcessorCount=2','-Xmx512m','-Duser.timezone=UTC',
        '-Djava.io.tmpdir=/runtime/tmp','-Duser.home=/runtime',
        '-Dspring.config.location=file:/runtime/application.yml',
        '-Dloader.path=/original-server/lib,/mysql-driver.jar',
        '-cp','/original-server/target/seata-server.jar',
        'org.springframework.boot.loader.PropertiesLauncher','-h','127.0.0.1']


def validate_schema_path(path):
    if path not in ['script/server/db/mysql.sql','script/client/at/db/mysql.sql']:
        raise ValueError('Only pinned original MySQL schemas are admitted')


def schema_bytes(path):
    validate_schema_path(path)
    preparation=load(PREPARATION/'preparation.json')
    source=next(row for row in preparation['artifacts'] if row['kind']=='src')
    with tarfile.open(source['path'],'r:gz') as archive:
        member=archive.getmember('apache-seata-2.5.0-incubating-src/'+path)
        return archive.extractfile(member).read()
