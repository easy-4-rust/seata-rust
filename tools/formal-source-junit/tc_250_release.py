"""Fixed Apache release and Git provenance observed on 2026-12-01."""
import hashlib
import json
BASE='https://archive.apache.org/dist/incubator/seata/2.5.0/'
COMMIT='989db47c77fcfdc60879821962be619ecbe6b70a'
TAG='e8a402b6d77196581713d2df49524073b3ef0cfe'
TREE='28033ea3b5697dddb4e8e98b127830d938fa4af3'
CHECKSUMS={
    'src':'f35b2353257caa7b797867603dff1a7618568bb8fec0e8627bcdb974ce2e215945fd846a48d39ff28b7ce4c276a5d84e6b698e6f200e5db549649c9f0969e758',
    'bin':'44052638019e19dc7cf530a83ffdb0284972db5a69d1224c9ba4bc77fde4545f330545f414278977e5d8390b289c106401d29631d43576d1665cf7df94f52ac7',
}


def catalog(folder):
    rows=[dict(path=p.relative_to(folder).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(folder.rglob('*')) if p.is_file() and p.name!='catalog.json']
    (folder/'catalog.json').write_text(json.dumps(rows,indent=2)+'\n',encoding='utf-8')
