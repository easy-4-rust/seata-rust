import urllib.request,hashlib,json,tarfile,zipfile,re,io
from pathlib import Path
from tc250_runtime import ROOT as root
from tc250_client_release import PINS
work=Path('D:/codex-builds/tc250-client-oracle-20261201');work.mkdir(exist_ok=True)
prep=json.loads((root/'docs/phase-4/evidence/tc-version-matrix/preparation-20261201/preparation.json').read_bytes())
source=next(r['path'] for r in prep['artifacts'] if r['kind']=='src')
with tarfile.open(source,'r:gz') as archive:
 originals={m.name.removeprefix('apache-seata-2.5.0-incubating-src/'):archive.extractfile(m).read() for m in archive.getmembers() if m.isfile() and '/src/main/java/' in m.name and m.name.endswith('.java')}
rows=[]
for artifact in ['seata-rm-datasource','seata-rm','seata-sqlparser-core']:
 row={'artifact':artifact,'version':'2.5.0','files':[]}
 for suffix in ['.jar','-sources.jar','.pom']:
  name=artifact+'-2.5.0'+suffix;url='https://repo.maven.apache.org/maven2/org/apache/seata/'+artifact+'/2.5.0/'+name;path=work/name
  if not path.exists():
   with urllib.request.urlopen(url,timeout=30) as r:raw=r.read()
   path.write_bytes(raw)
  raw=path.read_bytes()
  assert hashlib.sha256(raw).hexdigest()==PINS[name],'Fixed Maven client bytes changed'
  checksum_url=url+'.sha512'
  try:
   with urllib.request.urlopen(checksum_url,timeout=30) as r:checksum=r.read()
   algorithm='sha512'
  except urllib.error.HTTPError as error:
   if error.code!=404:raise
   checksum_url=url+'.sha1'
   with urllib.request.urlopen(checksum_url,timeout=30) as r:checksum=r.read()
   algorithm='sha1'
  expected=re.findall(rb'\b[a-fA-F0-9]{'+str(hashlib.new(algorithm).digest_size*2).encode()+rb'}\b',checksum)
  assert len(expected)==1 and hashlib.new(algorithm,raw).hexdigest()==expected[0].decode().lower()
  (work/(name+'.'+algorithm)).write_bytes(checksum)
  item=dict(path=str(path),name=name,url=url,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),checksum_url=checksum_url,checksum_algorithm=algorithm,checksum=expected[0].decode().lower());row['files'].append(item)
  print(name,len(raw),item['sha256'],algorithm,flush=True)
 sourcejar=work/(artifact+'-2.5.0-sources.jar');matches=[];prefixes=set()
 with zipfile.ZipFile(sourcejar) as z:
  names=[n for n in z.namelist() if n.endswith('.java')]
  for name in names:
   candidates=[p for p in originals if p.endswith('/src/main/java/'+name)];assert len(candidates)==1,(name,candidates)
   original=candidates[0];assert originals[original]==z.read(name),original
   prefixes.add(original.split('/src/main/java/')[0]);matches.append(dict(path=name,original_source=original,sha256=hashlib.sha256(z.read(name)).hexdigest()))
  assert len(prefixes)==1
  prefix=next(iter(prefixes))+'/src/main/java/';assert set(names)=={p.removeprefix(prefix) for p in originals if p.startswith(prefix)}
 row['matching_java_sources']=matches;row['source_module']=next(iter(prefixes));rows.append(row)
 with zipfile.ZipFile(work/(artifact+'-2.5.0.jar')) as z:
  props=z.read('META-INF/maven/org.apache.seata/'+artifact+'/pom.properties').decode();assert 'version=2.5.0' in props and 'artifactId='+artifact in props
  row['binary_properties']=props
(work/'dependencies.json').write_text(json.dumps(rows,indent=2)+'\n',encoding='utf-8')
print('COMPLETE',sum(len(r['matching_java_sources']) for r in rows),flush=True)
