"""Retain causal frame classification and check actual absence of owned containers."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[5]
AUDIT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'tools/formal-source-junit'))
from java_writer_jdbc_profile_tc import module
from validate_linux_xa_callback_faults import parse

wire=module('postrun_typed_wire',ROOT/'tools/java-go-at-shared-lock/wire.py')
matrix=json.loads((AUDIT/'matrix-verification.json').read_bytes())
rows=[]
for item in matrix['observations']:
    case=AUDIT.parent/item['packet']/item['case']
    if '-duplicate-' in case.name or '-reconnect-' in case.name:
        frames,_,_=parse(case,wire,'duplicate' if '-duplicate-' in case.name else 'reconnect')
    else:
        frames=[wire.decode(row) for row in json.loads((case/'proxy-events.json').read_bytes()) if row.get('event')=='wire']
    end,=[row for row in frames if row['code'] in [7,9]]
    responses=[];consumed=False
    for frame in frames:
        if frame['code'] not in [8,10]:continue
        if frame['sequence']<end['sequence']:relation='before_request'
        elif frame['connection']!=end['connection'] or frame['id']!=end['id']:relation='uncorrelated'
        elif consumed:relation='after_first_response'
        else:relation='first_matching_response';consumed=True
        responses.append(dict(relation=relation,code=frame['code'],connection=frame['connection'],
            id=frame['id'],sequence=frame['sequence'],result=frame['result'],error=frame['error'],status=frame['status']))
    rows.append(dict(packet=item['packet'],case=item['case'],kind=item['kind'],xid=end['xid'],
        original_request=dict(code=end['code'],connection=end['connection'],id=end['id'],sequence=end['sequence']),responses=responses))
(AUDIT/'causal-wire-observations.json').write_text(json.dumps(rows,indent=2)+'\n',encoding='utf-8')
containers=[]
for packet in sorted(AUDIT.parent.iterdir()):
    if not packet.is_dir() or not (packet/'result.json').is_file():continue
    result=json.loads((packet/'result.json').read_bytes())
    command=['docker','ps','-a','--filter','label=seata.xa-linux.owner='+result['owner'],'--format','{{json .}}']
    completed=subprocess.run(command,env=os.environ|dict(DOCKER_CONFIG='D:/Temp/seata-docker-config'),capture_output=True,timeout=20)
    assert completed.returncode==0 and not completed.stdout.strip(), (packet.name,completed.stdout,completed.stderr)
    containers.append(dict(packet=packet.name,command=command,exit_code=completed.returncode,stdout=completed.stdout.decode(),stderr=completed.stderr.decode()))
(AUDIT/'actual-container-cleanup.json').write_text(json.dumps(dict(status='verified_absent',packets=containers),indent=2)+'\n',encoding='utf-8')
print(json.dumps(dict(status='passed',causal_cases=len(rows),owned_packet_containers_absent=len(containers),postrun_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())))
