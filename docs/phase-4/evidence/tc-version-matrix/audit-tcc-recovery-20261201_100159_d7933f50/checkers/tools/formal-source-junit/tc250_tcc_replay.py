"""Reopen actual TCC journal copies with the formal Rust FileBranchStore."""
import json
import shutil
from tc250_owned_service import save,sha
from verify_tcc_host import journal


def reopen(service,case,evidence,version,state,direction):
    source=case/'host.log';records=journal(source.read_bytes());expected=1 if state=='Pending' else 3;latest={}
    for row in records:latest[(row['xid'],row['branch_id'])]=row
    assert latest and len(latest)<=2 and all(r['state']==expected and r['branch_type']==1 and r['kind']==(3 if direction=='commit' else 5) and r['data'] is not None for r in latest.values())
    folder=case/('replay-'+state.lower());folder.mkdir();shutil.copyfile(source,folder/'journal.bin')
    ledger=[dict(xid=r['xid'],branch_id=r['branch_id'],resource=r['resource'],application_data=r['data']) for r in latest.values()];save(folder/'identities.json',ledger)
    artifact=service.artifacts[version+'-live_tcc_journal_replay'];argv=[artifact['path'],'formal_store_reopens_original_tcc_identities_without_writes','--ignored','--exact','--nocapture']
    result=service.command(evidence.name+'-formal-'+state.lower(),argv,extra=dict(SEATA_TCC_REPLAY_OUT=str(folder),SEATA_TCC_REPLAY_STATE=state,SEATA_TCC_REPLAY_PHASE='Commit' if direction=='commit' else 'Rollback'))
    assert b'test result: ok. 1 passed;' in result.stdout and sha(source)==sha(folder/'journal.bin')
    proof=json.loads((folder/'reopened.json').read_bytes());assert proof['state']==state and proof['branches']==len(ledger) and proof['bytes_unchanged'] is True
    save(evidence/('formal-'+state.lower()+'.json'),dict(argv=argv,sha256=artifact['sha256'],journal_sha256=sha(source),identities=ledger,result=proof,exit_code=result.returncode))
    return proof
