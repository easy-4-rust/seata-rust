"""Independently hash actual owned actor credentials without retaining raw inspect."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
from tc250_runtime import ROOT
from tc250_owned_service import save,sha


def observe(packet,output):
    packet=Path(packet).resolve();output=Path(output).resolve();assert packet.parent==(ROOT/'docs/phase-4/evidence/tc-version-matrix').resolve() and packet.name.startswith('gnu-tcc-security-');owner=packet.name.removeprefix('gnu-tcc-security-');assert output==Path('D:/codex-builds').resolve()/('tc250-gnu-tcc-security-observer-'+owner);output.mkdir()
    rows={};commands=[];seen=False;deadline=time.monotonic()+1800;prefix=['docker','--config','D:/Temp/seata-docker-config']
    def command(args):
        try:
            result=subprocess.run(prefix+args,capture_output=True,timeout=15);commands.append(dict(argv=prefix+args,exit_code=result.returncode,stdout_sha256=hashlib.sha256(result.stdout).hexdigest(),stderr_sha256=hashlib.sha256(result.stderr).hexdigest(),stdout_retained=False));save(output/'commands.json',commands);return result
        except subprocess.TimeoutExpired:commands.append(dict(argv=prefix+args,exit_code=None,timeout_seconds=15,stdout_retained=False));save(output/'commands.json',commands);return None
    while True:
        assert time.monotonic()<deadline,'Independent credential observer deadline'
        result=command(['ps','-a','--filter','label=seata.tc250.recovery.owner='+owner,'--format','{{.ID}}'])
        if result is None or result.returncode:continue
        ids=result.stdout.decode().splitlines()
        if not ids and seen and (packet/'cleanup.json').is_file():break
        seen|=bool(ids)
        for identity in ids:
            assert re.fullmatch('[a-f0-9]{12,64}',identity)
            if identity in rows:continue
            inspected=command(['inspect',identity])
            if inspected is None or inspected.returncode:continue
            state,=json.loads(inspected.stdout);assert state['Config']['Labels']['seata.tc250.recovery.owner']==owner
            env=dict(v.split('=',1) for v in state['Config']['Env']);selected={key:hashlib.sha256(env[key].encode()).hexdigest() for key in ['SEATA_MYSQL_PASSWORD','SEATA_TCC_WRITER_PASSWORD'] if key in env}
            rows[identity]=dict(id=state['Id'],name=state['Name'],image=state['Image'],credential_environment_sha256=selected,environment_keys=sorted(env),owner=owner)
            save(output/'actors.json',list(rows.values()))
        time.sleep(.4)
    actors=list(rows.values());credential_actors=[r for r in actors if r['credential_environment_sha256']];result=dict(status='TC250_GNU_TCC_SECURITY_ACTUAL_ENVIRONMENT_OBSERVED',packet=packet.relative_to(ROOT).as_posix(),owner=owner,source_sha256=sha(Path(__file__)),raw_inspect_retained=False,actors=actors,credential_actors=len(credential_actors),actual_final_owner_absence=True)
    save(output/'result.json',result);assert len(credential_actors)==50,'Independent observer missed an original credential-bearing actor';print(json.dumps(dict(status=result['status'],credential_actors=50)),flush=True);return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('output',type=Path);args=parser.parse_args();observe(args.packet,args.output)
