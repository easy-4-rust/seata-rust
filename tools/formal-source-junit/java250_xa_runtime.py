"""Prepare the same pinned original Java client/runtime cohort for XA verification."""
from pathlib import Path
import shutil
import tarfile
import zipfile
from java250_rust_tc_tm import ROOT, LIB, ARCHIVE, sha, save
from java250_rust_tc_rm import CAFFEINE, CAFFEINE_SHA
from tc250_client_oracle import verify as client_dependencies
from tc250_runtime import DRIVER, DRIVER_SHA


def prepare(out,work):
    jars,report=client_dependencies();save(out/'original-client-dependencies.json',report)
    assert sha(ARCHIVE)=='65a6495a6f17aae8f7219dcc96ffd3303d9df33aec2fe55cc33d3e9656a15aa1'
    assert sha(DRIVER)==DRIVER_SHA and sha(CAFFEINE)==CAFFEINE_SHA
    shutil.copyfile(CAFFEINE.with_name('caffeine.json'),out/'caffeine.json')
    sources=[];records=[]
    with tarfile.open(ARCHIVE,'r:gz') as archive,zipfile.ZipFile(out/'original-module-sources.zip','w',zipfile.ZIP_DEFLATED) as snapshot:
        for member in archive:
            if not member.isfile():continue
            name=member.name.removeprefix('apache-seata-2.5.0-incubating-src/')
            if name=='tm/src/main/java/org/apache/seata/tm/DefaultTransactionManager.java':destination=work/'original-sources/DefaultTransactionManager.java'
            elif name.startswith('sqlparser/seata-sqlparser-druid/src/main/java/'):destination=work/'original-sources'/name.split('/src/main/java/',1)[1]
            elif name.startswith('sqlparser/seata-sqlparser-druid/src/main/resources/'):destination=work/'classes'/name.split('/src/main/resources/',1)[1]
            else:continue
            assert destination.resolve().is_relative_to(work.resolve())
            destination.parent.mkdir(parents=True,exist_ok=True);raw=archive.extractfile(member).read();destination.write_bytes(raw);snapshot.writestr(name,raw)
            records.append(dict(original=name,path=str(destination),sha256=sha(destination)))
            if destination.suffix=='.java':sources.append(destination)
    save(out/'original-module-sources.json',records)
    dependencies=[*sorted(LIB.glob('*.jar')),*jars,DRIVER,CAFFEINE];assert len(dependencies)==217
    save(out/'java-dependencies.json',[dict(path=str(p),sha256=sha(p)) for p in dependencies])
    return ';'.join(map(str,[work/'classes',*jars,DRIVER,CAFFEINE,LIB/'*'])),sources
