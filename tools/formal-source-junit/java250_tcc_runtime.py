"""Prepare fixed original TCC modules and the original Spring fence implementation."""
import json
from pathlib import Path
import tarfile
import zipfile
from java250_rust_tc_tm import ROOT, ARCHIVE, sha, save
from java250_xa_runtime import prepare as prepare_base


def prepare(out,work):
    cp,sources=prepare_base(out,work)
    manifest=json.loads((ROOT/'tools/formal-source-junit/java250_tcc_dependencies.json').read_bytes())
    additions=[]
    with tarfile.open(ARCHIVE,'r:gz') as archive:
        originals={m.name.removeprefix('apache-seata-2.5.0-incubating-src/'):archive.extractfile(m).read() for m in archive if m.isfile()}
    for artifact in manifest['artifacts']:
        for item in artifact['files']:assert sha(Path(item['path']))==item['sha256']
        jar=next(Path(r['path']) for r in artifact['files'] if r['name']==artifact['artifact']+'-'+artifact['version']+'.jar');additions.append(jar)
        if artifact['module'] is not None:
            source_jar=next(Path(r['path']) for r in artifact['files'] if r['name'].endswith('-sources.jar'))
            with zipfile.ZipFile(source_jar) as snapshot:
                assert {n for n in snapshot.namelist() if n.endswith('.java')}=={r['path'] for r in artifact['matching_java_sources']}
                for row in artifact['matching_java_sources']:assert snapshot.read(row['path'])==originals[row['original']]
    name='spring/src/main/java/org/apache/seata/rm/fence/SpringFenceHandler.java';raw=originals[name]
    destination=work/'original-sources/org/apache/seata/rm/fence/SpringFenceHandler.java';destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes(raw);sources.append(destination)
    records=json.loads((out/'original-module-sources.json').read_bytes());records.append(dict(original=name,path=str(destination),sha256=sha(destination)));save(out/'original-module-sources.json',records)
    with zipfile.ZipFile(out/'original-module-sources.zip','a',zipfile.ZIP_DEFLATED) as snapshot:snapshot.writestr(name,raw)
    dependencies=json.loads((out/'java-dependencies.json').read_bytes());dependencies.extend(dict(path=str(p),sha256=sha(p)) for p in additions);save(out/'java-dependencies.json',dependencies)
    save(out/'additional-dependencies.json',manifest)
    parts=cp.split(';');return ';'.join([parts[0],*map(str,additions),*parts[1:]]),sources
