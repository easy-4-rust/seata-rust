"""Mutate isolated evidence copies to test the shared-registration checker."""
import json
from pathlib import Path
import shutil
import sys
import uuid
from go_rm_shared_wire_verify import verify


def main():
    original=Path(sys.argv[1]).resolve();work=Path('D:/codex-builds')/('go-shared-checker-'+uuid.uuid4().hex[:12]);work.mkdir()
    for name in ['actor','bridge']:shutil.copytree(original/name,work/name)
    for name in ['tc-config.json','go-actor.stdout','go-actor.stderr','go-actor-exit.json','physical.stdout','mysql-query-audit.stdout']:shutil.copyfile(original/name,work/name)
    verify(work);controls=[]
    def rejected(name,path,mutate):
        raw=path.read_bytes()
        try:
            path.write_bytes(mutate(raw))
            try:verify(work)
            except (AssertionError,KeyError):controls.append(name)
            else:raise AssertionError('shared checker accepted corruption: '+name)
        finally:path.write_bytes(raw)
    response=next(p for p in (work/'bridge/wire').glob('*-server-*.bin') if p.read_bytes()[16:18]==b'\x00\x68')
    rejected('rm_identified_false',response,lambda raw:raw[:18]+b'\x00'+raw[19:])
    rejected('rm_response_wrong_id',response,lambda raw:raw[:12]+(900).to_bytes(4,'big')+raw[16:])
    rejected('shared_authorization_not_explicit',work/'tc-config.json',lambda raw:json.dumps(dict(json.loads(raw),credentials=[dict(json.loads(raw)['credentials'][0],allow_tm=False)])).encode())
    rejected('driver_read_changed',work/'actor/shared-read.json',lambda raw:raw.replace(b'100',b'93'))
    verify(work);assert len(controls)==4
    (original/'verifier-negative-controls.json').write_bytes((json.dumps(dict(kind='offline copied evidence only',all_rejected=True,controls=controls),indent=2)+'\n').encode())
    print('GO_SHARED_VERIFIER_CONTROLS_PASS',controls)


if __name__=='__main__':main()
