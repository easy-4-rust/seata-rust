"""Exercise the AT evidence checker against isolated copies; no live SDK changes."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import uuid
from go_at_rm_pending_undo_wire_verify import verify
from java250_rm_wire_verify import frame


def main():
    original=Path(sys.argv[1]).resolve();work=Path('D:/codex-builds')/('go-at-checker-'+uuid.uuid4().hex[:12]);work.mkdir()
    for name in ['actor','bridge']:shutil.copytree(original/name,work/name)
    for path in original.glob('*.json'):shutil.copyfile(path,work/path.name)
    for path in original.glob('*.stdout'):shutil.copyfile(path,work/path.name)
    verify(work);controls=[]
    def rejected(name,changes):
        originals={path:path.read_bytes() for path in changes}
        try:
            for path,raw in changes.items():path.write_bytes(raw)
            try:verify(work)
            except (AssertionError,KeyError):controls.append(name)
            else:raise AssertionError('AT checker accepted corruption: '+name)
        finally:
            for path,raw in originals.items():path.write_bytes(raw)
    callback=next(p for p in (work/'bridge/wire').glob('*-client-*.bin') if frame(p).get('kind')==6)
    raw=callback.read_bytes();value=frame(callback);offset=22+len(value['xid'].encode())
    rejected('wrong_callback_branch', {callback:raw[:offset]+(value['branch_id']+1).to_bytes(8,'big')+raw[offset+8:]})
    physical=work/'commit-phase-one-globals.stdout';lines=physical.read_bytes().splitlines();row=lines[0].split(b'\t');row[-1]=b'0'*64;lines[0]=b'\t'.join(row)
    rejected('physical_checksum',{physical:b'\n'.join(lines)+b'\n'})
    actor=work/'actor/commit-phase-one.json';phase=json.loads(actor.read_bytes());undo=json.loads(bytes.fromhex(phase['undo_hex']))
    fields=undo['sqlUndoLogs'][0]['beforeImage']['rows'][0]['fields']
    next(field for field in fields if field['name']=='amount')['value']=101
    changed=json.dumps(undo,separators=(',',':')).encode();phase['undo_hex']=changed.hex();phase['undo_sha256']=hashlib.sha256(changed).hexdigest()
    business=work/'commit-phase-one-business.stdout';lines=business.read_bytes().splitlines()
    for index,line in enumerate(lines):
        row=line.split(b'\t')
        if len(row)==5:row[3]=changed.hex().upper().encode();lines[index]=b'\t'.join(row)
    rejected('coherent_undo_before_image',{actor:json.dumps(phase).encode(),business:b'\n'.join(lines)+b'\n'})
    phase=json.loads(actor.read_bytes());phase['undo_context']='serializerKey=json&serializerKey=json'
    lines=business.read_bytes().splitlines()
    for index,line in enumerate(lines):
        row=line.split(b'\t')
        if len(row)==5:row[2]=phase['undo_context'].encode().hex().upper().encode();lines[index]=b'\t'.join(row)
    rejected('duplicate_undo_context_key',{actor:json.dumps(phase).encode(),business:b'\n'.join(lines)+b'\n'})
    query=work/'mysql-query-audit.stdout';lines=query.read_bytes().splitlines();split=list(lines);reverse=list(lines);moved=False;removed=False
    xid=phase['xid'].encode()
    for index,line in enumerate(lines):
        row=line.split(b'\t');sql=bytes.fromhex(row[2].decode())
        if row[1]!=b'Prepare' and sql.upper().startswith(b'INSERT INTO UNDO_LOG(') and xid in sql:
            assert not moved;changed_row=list(row);changed_row[0]=b'999999';split[index]=b'\t'.join(changed_row);moved=True
        if row[1]!=b'Prepare' and sql.startswith(b'UPDATE `business`.`orders` SET amount = 200'):
            assert not removed;changed_row=list(row);changed_row[2]=b'SELECT 1'.hex().upper().encode();reverse[index]=b'\t'.join(changed_row);removed=True
    assert moved and removed
    rejected('undo_on_different_mysql_thread',{query:b'\n'.join(split)+b'\n'})
    rejected('missing_reverse_update',{query:b'\n'.join(reverse)+b'\n'})
    gate=json.loads((work/'bridge/wire/fault/commit-hit.json').read_bytes())
    old=work/'bridge/wire'/gate['frame'];delivered=work/'bridge/wire/delivered'/old.name
    assert not delivered.exists()
    try:
        delivered.write_bytes(old.read_bytes())
        try:verify(work)
        except AssertionError:controls.append('held_request_falsely_delivered')
        else:raise AssertionError('checker accepted delivered held callback')
    finally:delivered.unlink()
    rm=sorted([p for p in (work/'bridge/wire').glob('*-client-*.bin') if frame(p).get('kind')==103],key=lambda p:int(p.name.split('-')[0]))[-1]
    rejected('missing_reconnect_resource_registration',{rm:bytes.fromhex('dada0100000010001003010000000001')})
    gate_path=work/'bridge/wire/fault/commit-hit.json';gate=json.loads(gate_path.read_bytes());gate['kind']=4
    rejected('wrong_gate_kind',{gate_path:json.dumps(gate).encode()})
    query=work/'mysql-query-audit.stdout';lines=query.read_bytes().splitlines()
    index=next(i for i,line in enumerate(lines) if line.split(b'\t')[1]!=b'Prepare' and bytes.fromhex(line.split(b'\t')[2].decode()).startswith(b'UPDATE `business`.`orders` SET amount = 200'))
    duplicate=lines[:index+1]+[lines[index]]+lines[index+1:]
    rejected('duplicate_compensation',{query:b'\n'.join(duplicate)+b'\n'})
    business=work/'rollback-final-business.stdout';raw=business.read_bytes()
    phase=json.loads((work/'actor/rollback-phase-one.json').read_bytes())
    fence=str(phase['branch_id'])+'\t'+phase['xid'].encode().hex()+'\t'+phase['undo_context'].encode().hex()+'\t7B7D\t1\n'
    rejected('unexpected_global_finished',{business:raw+fence.encode()})
    processes_path=work/'sdk-processes.json';processes=json.loads(processes_path.read_bytes());processes[1]['pid']=processes[0]['pid']
    rejected('same_old_new_pid',{processes_path:json.dumps(processes).encode()})
    recovered=next(p for p in json.loads(processes_path.read_bytes()) if p['mode']=='recover')
    registration=json.loads((work/(recovered['label']+'-102.json')).read_bytes())
    connection=int(registration['response_files'][0].split('-')[0])
    wire=work/'bridge/wire'
    begin=next(p for p in wire.glob('*-client-*.bin') if frame(p).get('kind')==1)
    begin_frame=frame(begin)
    response=next(p for p in wire.glob('*-server-*.bin') if frame(p).get('kind')==2 and frame(p)['id']==begin_frame['id'] and p.name.split('-')[0]==begin.name.split('-')[0])
    added=[]
    try:
        for origin,path in [('client',begin),('server',response)]:
            raw=path.read_bytes();raw=raw[:12]+(65000).to_bytes(4,'big')+raw[16:]
            for parent in [wire,wire/'delivered']:
                target=parent/(str(connection)+'-'+origin+'-999991.bin');assert not target.exists()
                target.write_bytes(raw);added.append(target)
        try:verify(work)
        except AssertionError:controls.append('recover_process_begin')
        else:raise AssertionError('checker accepted Begin on recovered RM connection')
    finally:
        for path in added:path.unlink()
    recovers=[p for p in json.loads(processes_path.read_bytes()) if p['mode']=='recover']
    swapped={};reused={}
    for kind in [102,104]:
        a=work/(recovers[0]['label']+'-'+str(kind)+'.json');b=work/(recovers[1]['label']+'-'+str(kind)+'.json')
        first=json.loads(a.read_bytes());second=json.loads(b.read_bytes())
        first['response_files'],second['response_files']=second['response_files'],first['response_files']
        swapped[a]=json.dumps(first).encode();swapped[b]=json.dumps(second).encode()
        second=json.loads(b.read_bytes());second['response_files']=json.loads(a.read_bytes())['response_files']
        reused[b]=json.dumps(second).encode()
    rejected('swapped_recover_connections',swapped)
    rejected('reused_recover_connection',reused)
    query=work/'mysql-query-audit.stdout';lines=query.read_bytes().splitlines();changed=list(lines)
    phase=json.loads((work/'actor/rollback-phase-one.json').read_bytes());found=False
    for i,line in enumerate(lines):
        row=line.split(b'\t');sql=bytes.fromhex(row[2].decode())
        if row[1]!=b'Prepare' and sql.upper().startswith(b'SELECT `BRANCH_ID`,`XID`,`CONTEXT`,`ROLLBACK_INFO`,`LOG_STATUS` FROM UNDO_LOG ') and phase['xid'].encode() in sql:
            assert not found;row[2]=sql.removesuffix(b' FOR UPDATE').hex().upper().encode();changed[i]=b'\t'.join(row);found=True
    assert found
    rejected('missing_locked_undo_read',{query:b'\n'.join(changed)+b'\n'})
    changed=list(lines);found=False
    for i,line in enumerate(lines):
        row=line.split(b'\t');sql=bytes.fromhex(row[2].decode())
        if row[1]!=b'Prepare' and sql.upper().startswith(b'DELETE FROM UNDO_LOG ') and phase['xid'].encode() in sql:
            assert not found;row[0]=b'999998';changed[i]=b'\t'.join(row);found=True
    assert found
    rejected('undo_delete_separate_transaction',{query:b'\n'.join(changed)+b'\n'})
    verify(work);assert len(controls)==17
    (original/'verifier-negative-controls.json').write_bytes((json.dumps(dict(kind='offline copied evidence only',all_rejected=True,controls=controls,tool_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()),indent=2)+'\n').encode())
    print('GO_AT_RM_PENDING_UNDO_CONTROLS_PASS',controls)


if __name__=='__main__':main()
