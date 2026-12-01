"""Read-only provenance checks for the three separate original Java client jars."""
import hashlib
import json
from pathlib import Path
import re
import tarfile
import zipfile
from tc250_client_release import PINS
from tc250_runtime import PREPARATION

WORK=Path('D:/codex-builds/tc250-client-oracle-20261201')


def verify():
    rows=json.loads((WORK/'dependencies.json').read_bytes())
    assert len(rows)==3 and {r['artifact'] for r in rows}=={'seata-rm-datasource','seata-rm','seata-sqlparser-core'}
    prep=json.loads((PREPARATION/'preparation.json').read_bytes());source=next(r['path'] for r in prep['artifacts'] if r['kind']=='src')
    with tarfile.open(source,'r:gz') as archive:
        originals={m.name.removeprefix('apache-seata-2.5.0-incubating-src/'):archive.extractfile(m).read() for m in archive.getmembers() if m.isfile() and '/src/main/java/' in m.name and m.name.endswith('.java')}
    jars=[];seen=set();matching=0
    for row in rows:
        artifact=row['artifact'];assert row['version']=='2.5.0' and len(row['files'])==3
        assert {r['name'] for r in row['files']}=={artifact+'-2.5.0'+suffix for suffix in ['.jar','-sources.jar','.pom']}
        for item in row['files']:
            name=item['name'];path=Path(item['path']);assert path.resolve()==(WORK/name).resolve()
            raw=path.read_bytes();url='https://repo.maven.apache.org/maven2/org/apache/seata/'+artifact+'/2.5.0/'+name
            assert item['url']==url and len(raw)==item['bytes'] and hashlib.sha256(raw).hexdigest()==item['sha256']==PINS[name]
            assert item['checksum_algorithm']=='sha1' and item['checksum_url']==url+'.sha1' and hashlib.sha1(raw).hexdigest()==item['checksum']
            assert re.findall(rb'\b[a-fA-F0-9]{40}\b',(WORK/(name+'.sha1')).read_bytes())==[item['checksum'].encode()]
            seen.add(name)
        with zipfile.ZipFile(WORK/(artifact+'-2.5.0-sources.jar')) as archive:
            names={name for name in archive.namelist() if name.endswith('.java')};prefix=row['source_module']+'/src/main/java/'
            assert names=={p.removeprefix(prefix) for p in originals if p.startswith(prefix)}
            actual=[]
            for name in archive.namelist():
                if not name.endswith('.java'):continue
                raw=archive.read(name);assert originals[prefix+name]==raw
                actual.append(dict(path=name,original_source=prefix+name,sha256=hashlib.sha256(raw).hexdigest()))
            assert actual==row['matching_java_sources'];matching+=len(actual)
        path=WORK/(artifact+'-2.5.0.jar');jars.append(path)
        with zipfile.ZipFile(path) as archive:
            properties=archive.read('META-INF/maven/org.apache.seata/'+artifact+'/pom.properties').decode()
            assert properties==row['binary_properties'] and 'version=2.5.0' in properties and 'artifactId='+artifact in properties
    assert seen==set(PINS) and matching==219
    return jars,dict(status='TC250_ORIGINAL_CLIENT_ORACLE_DEPENDENCIES_VERIFIED',artifacts=rows,matching_java_sources=219,local_signature_verification=False,reproducible_build_claim=False,tc_runtime_classpath_modified=False)
