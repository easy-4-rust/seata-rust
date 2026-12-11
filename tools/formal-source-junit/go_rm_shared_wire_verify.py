"""Verify explicit shared identity registration and a real original Go AT driver read."""
import json
from pathlib import Path
from go_rm_registration_wire_verify import decode


def verify(directory):
    directory=Path(directory); requests={};responses={}
    for path in sorted((directory/'bridge/wire').glob('*.bin')):
        row=decode(path)
        if 'kind' not in row:continue
        key=row['connection'],row['id']
        if '-client-' in path.name:
            assert row['envelope'] in (0,2) and key not in requests;requests[key]=row
        else:
            assert row['envelope']==1 and key not in responses;responses[key]=row
    assert len(requests)==len(responses)==2 and requests.keys()==responses.keys()
    tm=[(key,row) for key,row in requests.items() if row['kind']==101]
    rm=[(key,row) for key,row in requests.items() if row['kind']==103]
    assert len(tm)==len(rm)==1
    tm_key,tm_request=tm[0];rm_key,rm_request=rm[0]
    assert tm_key[0]==rm_key[0] and tm_key[1]<rm_key[1]
    assert tm_request['version']=='1.1.0' and tm_request['envelope']==2
    assert rm_request['version']=='1.5.2' and rm_request['envelope']==0
    for key,request in requests.items():
        assert request['application']=='go-sdk' and request['group']=='go_interop'
        assert responses[key]['kind']==request['kind']+1 and responses[key]['identified']==1
    config=json.loads((directory/'tc-config.json').read_bytes());credentials=config['credentials']
    assert len(credentials)==1
    credential=credentials[0]
    assert credential['role']=='rm' and credential['allow_tm'] is True and credential['client_id']=='go-shared-instance'
    assert credential['resources']==[dict(branch_type='at',resource_id=rm_request['resource'])]
    assert json.loads((directory/'actor/open-result.json').read_bytes())==dict(sql_open_returned_nil=True,database_opened=True)
    assert json.loads((directory/'actor/shared-read.json').read_bytes())==dict(value=100,actual_original_at_driver=True)
    assert 'ORIGINAL_GO_SHARED_IDENTITY_REGISTRATION_AND_DRIVER_READ_VERIFIED' in (directory/'go-actor.stdout').read_text()
    assert (directory/'go-actor.stderr').read_bytes()==b''
    assert json.loads((directory/'go-actor-exit.json').read_bytes())['exit_code']==0
    assert (directory/'physical.stdout').read_text().splitlines()==['0','0','0','0','0','100']
    queries=(directory/'mysql-query-audit.stdout').read_text()
    assert 'SELECT VERSION()' in queries and 'SELECT value FROM probe WHERE id=1' in queries
    report=dict(status='ORIGINAL_GO_SHARED_REGISTRATION_AND_DRIVER_READ_VERIFIED',same_connection=tm_key[0],
        tm_identified=True,rm_identified=True,original_driver_read=100,global_transactions=0,
        go_rm_at_complete=False,whole_plan_complete=False,tm=tm_request,rm=rm_request)
    (directory/'wire-sql-verification.json').write_bytes((json.dumps(report,indent=2)+'\n').encode())
    return report
