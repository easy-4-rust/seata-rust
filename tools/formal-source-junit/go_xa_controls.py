"""Reject corrupted copies of XA evidence without touching a live SDK or database."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import uuid
from go_xa_wire_verify import verify
from java250_rm_wire_verify import frame


def main():
    original=Path(sys.argv[1]).resolve();work=Path('D:/codex-builds')/('go-xa-checker-'+uuid.uuid4().hex[:12]);work.mkdir()
    for name in ['actor','bridge']:shutil.copytree(original/name,work/name)
    for pattern in ['*.json','*.stdout']:
        for path in original.glob(pattern):shutil.copyfile(path,work/path.name)
    verify(work);controls=[]

    def rejected(name,changes):
        before={p:p.read_bytes() for p in changes}
        try:
            for p,raw in changes.items():p.write_bytes(raw)
            try:verify(work)
            except (AssertionError,KeyError,ValueError):controls.append(name)
            else:raise AssertionError('accepted corrupt XA evidence: '+name)
        finally:
            for p,raw in before.items():p.write_bytes(raw)

    def group_change(label,group,transform):
        path=work/(label+'-'+group+'.stdout');changed=[b'\t'.join(transform(r.split(b'\t'))) for r in path.read_bytes().splitlines()]
        snapshot=work/(label+'-snapshot.stdout');iterator=iter(changed);raw=[]
        for line in snapshot.read_bytes().splitlines():
            key,value=line.split(b'\t',1);raw.append(key+b'\t'+(next(iterator) if key.decode()==group else value))
        return {path:b''.join(r+b'\n' for r in changed),snapshot:b''.join(r+b'\n' for r in raw)}

    def branch_change(field,value):
        def transform(r):
            body=json.loads(bytes.fromhex(r[2].decode()));body[field]=value;raw=json.dumps(body,separators=(',',':')).encode()
            return r[:2]+[raw.hex().upper().encode(),hashlib.sha256(raw).hexdigest().upper().encode()]
        return group_change('commit-prepared','branches',transform)
    rejected('xa_branch_changed_to_at',branch_change('branch_type',0))
    rejected('wrong_branch_owner',branch_change('client_id','other-owner'))
    rejected('invented_application_data',branch_change('application_data','{}'))
    path=work/'commit-xa-prepared.stdout';raw=path.read_bytes();fields=raw.strip().split(b'\t');fields[3]=fields[3][:-2]+b'FF'
    rejected('wrong_prepared_xa_id',{path:b'\t'.join(fields)+b'\n'})
    rejected('extra_prepared_xa',{path:raw+raw})
    rejected('business_visible_before_xa_commit',group_change('commit-prepared','business',lambda r:[b'1',b'93'] if r[0]==b'1' else r))
    rejected('rollback_business_left_changed',group_change('rollback-final','business',lambda r:[b'2',b'193'] if r[0]==b'2' else r))
    path=work/'commit-final-globals.stdout';rejected('derived_snapshot_mismatch',{path:path.read_bytes().replace(b'\t9\t',b'\t11\t',1)})
    query=work/'mysql-query-audit.stdout';lines=query.read_bytes().splitlines()

    def sql_change(predicate,transform):
        changed=[];count=0
        for line in lines:
            row=line.split(b'\t');statement=bytes.fromhex(row[2].decode())
            if row[1]!=b'Prepare' and predicate(statement):row=transform(row,statement);count+=1
            changed.append(b'\t'.join(row))
        assert count==1
        return {query:b'\n'.join(changed)+b'\n'}
    xid=json.loads((work/'actor/commit-prepared.json').read_bytes())['xid'].encode()
    rejected('missing_xa_prepare',sql_change(lambda s:s.startswith(b'XA PREPARE ') and xid in s,lambda r,s:r[:2]+[b'SELECT 1'.hex().encode()]))
    rejected('ordinary_commit_instead_of_xa',sql_change(lambda s:s.startswith(b'XA COMMIT '),lambda r,s:r[:2]+[b'COMMIT'.hex().encode()]))
    rejected('wrong_xa_terminal_decision',sql_change(lambda s:s.startswith(b'XA ROLLBACK '),lambda r,s:r[:2]+[s.replace(b'ROLLBACK',b'COMMIT',1).hex().encode()]))
    rejected('split_xa_prepare_connection',sql_change(lambda s:s.startswith(b'XA PREPARE ') and xid in s,lambda r,s:[b'999999']+r[1:]))
    update=next(line for line in lines if bytes.fromhex(line.split(b'\t')[2].decode())==b'UPDATE orders SET amount=amount-7 WHERE id=1')
    rejected('business_update_replayed',{query:query.read_bytes()+update+b'\n'})
    callback=next(p for p in (work/'bridge/wire').glob('*-server-*.bin') if frame(p).get('kind')==3)
    value=frame(callback);raw=callback.read_bytes();at=28+len(value['xid'].encode());assert raw[at]==3
    changed=raw[:at]+b'\x00'+raw[at+1:]
    rejected('callback_changed_to_at',{callback:changed,callback.parent/'delivered'/callback.name:changed})
    response=next(p for p in (work/'bridge/wire').glob('*-client-*.bin') if frame(p).get('kind')==6)
    value=frame(response);raw=response.read_bytes();at=22+len(value['xid'].encode());changed=raw[:at]+(value['branch_id']+1).to_bytes(8,'big')+raw[at+8:]
    rejected('wrong_callback_branch',{response:changed,response.parent/'delivered'/response.name:changed})
    path=work/'actor/commit-finished.json';value=json.loads(path.read_bytes());value['status']=11
    rejected('wrong_terminal_status',{path:json.dumps(value).encode()})
    verify(work);assert len(controls)==16
    report=dict(kind='offline copied evidence only',all_rejected=True,controls=controls,tool_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (original/'verifier-negative-controls.json').write_bytes((json.dumps(report,indent=2)+'\n').encode());print(json.dumps(report))


if __name__=='__main__':main()
