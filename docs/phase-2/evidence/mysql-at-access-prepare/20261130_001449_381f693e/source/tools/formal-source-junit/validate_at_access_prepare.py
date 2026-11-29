"""Independent original MySQL packet audit: every prepared DML remains unexecuted."""
import argparse,hashlib,json,re
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,need,sha


def verify(out,full=True):
    names=set()
    for row in json.loads((out/'catalog.json').read_bytes())['members']:
        name=row['path'];need(name not in names and not Path(name).is_absolute() and '..' not in Path(name).parts,'Invalid member');names.add(name);need(sha(out/name)==row['sha256'],'Catalog changed')
    need(names=={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'},'Catalog incomplete')
    result=json.loads((out/'result.json').read_bytes());need(result['status']=='passed' and result['globals']==0 and result['mocks'] is False,'Probe result differs')
    if full:need(result['versions']==['1.99','1.85'],'Dual access prepare matrix missing')
    for name,digest in json.loads((out/'source-inputs.json').read_bytes()).items():need(sha(ROOT/name)==digest==sha(out/'source'/name),'Executed access source differs')
    commands=json.loads((out/'commands.json').read_bytes());need(all(row['exit_code']==0 for row in commands),'Native command failed')
    binaries=json.loads((out/'rust-binaries.json').read_bytes())
    for version in result['versions']:
        folder=out/version;observation=json.loads((folder/'access-probe.json').read_bytes())
        need(observation['bound_tables']==64 and observation['cancelled_wait_drained'] and observation['deadline_wait_drained'] and observation['fresh_probe_succeeded']
             and observation['rows']==[[1,10]] and observation['sequence']==1000 and observation['control_counts']==[0,0,0,0,0],'Actual access probe outcome differs')
        need([v['label'] for v in observation['revoked']]==['undo_delete','business_insert','business_update_column','second_table_select','terminal_update_column'],'Revocation coverage differs')
        need((out/(version+'-independent.stdout')).read_text().splitlines()==['1\t10','1000','0\t0\t0\t0\t0'],'Independent business/sequence/control changed')
        need(b'test result: ok. 1 passed;' in (out/(version+'-native.stdout')).read_bytes() and sha(Path(binaries[version]['path']))==binaries[version]['sha256'],'Actual binary/assertions missing')
        proxy=json.loads((folder/'mysql-proxy.json').read_bytes());need(proxy['stopped'] and not proxy['errors'] and not proxy['field_translation'] and proxy['active_handlers']==0 and not proxy['captures'],'Raw proxy changed or remained active')
        prepared={};pending={};dml=set();failed=[];executes=0
        for event in proxy['events']:
            frame=bytes.fromhex(event['frame_hex']);need(len(frame)>=5 and int.from_bytes(frame[:3],'little')==len(frame)-4 and hashlib.sha256(frame).hexdigest()==event['sha256'],'Original MySQL packet differs')
            payload=frame[4:];connection=event['connection']
            if 'command' in event:
                code=event['command'];need(frame[3]==0 and payload[0]==code and event['forwarded_sha256']==event['sha256'],'MySQL command was translated or reordered')
                if code==0x16:
                    sql=payload[1:].decode();need(sql==event['sql'] and connection not in pending,'Ambiguous prepare request');pending[connection]=sql
                    if re.match(r'^(INSERT|UPDATE|DELETE)\b',sql):dml.add(sql)
                elif code==0x17:
                    identifier=int.from_bytes(payload[1:5],'little');sql=prepared.get((connection,identifier));need(sql is not None and sql==event['prepared_sql'],'Execute lacks original prepare ID');executes+=1
                    need(not re.match(r'^\s*(INSERT|UPDATE|DELETE)\b',sql,re.I),'Access probe executed business/control DML')
                elif code==0x03:need(not re.match(rb'^\s*(INSERT|UPDATE|DELETE)\b',payload[1:],re.I),'Access probe issued raw DML')
            else:
                need(event['reply_to']=='prepare' and pending.pop(connection,None)==event['sql'],'Prepare response lacks original request')
                if event['ok']:
                    identifier=int.from_bytes(payload[1:5],'little');need(payload[0]==0 and identifier==event['statement_id'],'Original prepare ID differs');prepared[connection,identifier]=event['sql']
                else:
                    need(payload[0]==255 and int.from_bytes(payload[1:3],'little')==event['error_code'],'Original prepare error differs');failed.append(event)
        need(executes>0 and len(pending)<=2 and sum(e['error_code'] in [1142,1143] for e in failed)>=5,'Actual metadata execution/revocation/cancellation proof missing')
        need('DELETE FROM undo_log WHERE 0' in dml and 'INSERT INTO undo_log SELECT * FROM undo_log WHERE 0' in dml and any(s.startswith('UPDATE seata_rs_at_branch_v1 SET ') for s in dml),'Control permission prepares missing')
        need('UPDATE `access_items` SET `v`=`v` WHERE 0' in dml and not any(s.startswith('UPDATE `access_other`') or s.startswith('UPDATE `access_bound_') for s in dml),'Non-primary-column permission boundary differs')
        need({int(m[1]) for sql in dml if (m:=re.match(r'^INSERT INTO `access_bound_(\d+)` ',sql))}==set(range(64)),'64-table actual prepare coverage missing')
    print('AT_ACCESS_PREPARE_VERIFIED '+sha(out/'catalog.json'))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('--partial',action='store_true');args=parser.parse_args();verify(args.packet.resolve(),not args.partial)
