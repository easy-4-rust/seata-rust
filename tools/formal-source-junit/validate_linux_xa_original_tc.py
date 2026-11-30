"""Independently join GNU XA identity, original V1 frames, physical SQL and durable journal."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import struct
import zipfile
import zlib
from java_writer_jdbc_profile_tc import ROOT, module, reg, BASE


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def load(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(out):
    catalog = load(out/'catalog.json')
    need(set(catalog)=={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'},'Catalog coverage differs')
    for name,digest in catalog.items():need(sha(out/name)==digest,'Catalog bytes differ')
    result = load(out/'result.json')
    modes=result.get('modes',['normal'])
    need(modes in [['normal'],['normal','duplicate','reconnect'],['normal','restart','crash'],['normal','recover']],'GNU XA fault modes differ')
    need(result['status']=='passed' and result['versions']==['1.99','1.85'] and result['directions']==['commit','rollback'] and result['globals']==4*len(modes) and result['whole_plan_complete'] is False,'GNU XA scope differs')
    need((modes==['normal','recover'])==bool(result.get('normal_host')),'Normal XA host mode selection differs')
    need((modes==['normal','restart','crash'])==bool(result.get('database_faults')),'Database fault selection differs')
    inputs = load(out/'source-inputs.json')
    need(('tools/formal-source-junit/validate_linux_xa_end_trace.py' in inputs)==bool(result.get('typed_end_trace')), 'Typed End trace selection differs')
    with zipfile.ZipFile(out/'source.zip') as archive:
        need(set(archive.namelist())==set(inputs),'Source archive coverage differs')
        for name,digest in inputs.items():
            need(sha(ROOT/name)==digest==hashlib.sha256(archive.read(name)).hexdigest(),'Executed source differs')
    dependencies=load(out/'java-dependencies.json')
    expected_driver,=[r for r in load(BASE/'dependencies.json') if Path(r['path']).name=='mysql-connector-java-8.0.27.jar']
    need(len(dependencies)==2 and dependencies[0]['sha256']==reg.JAR_SHA and dependencies[1]==expected_driver and (out/'java-pin.stdout').read_text().strip()==reg.PIN,'Pinned original Java origin differs')
    for dependency in dependencies:
        need(sha(Path(dependency['path']))==dependency['sha256'],'Original Java dependency differs')
    artifacts = load(out/'artifacts.json')
    if result.get('normal_host'):
        from validate_linux_xa_normal_host import verify_binding_cases
        verify_binding_cases(out)
    wire = module('linux_xa_independent_wire',ROOT/'tools/java-go-at-shared-lock/wire.py')
    cases = []
    for version in result['versions']:
        binary = Path(artifacts[version]['path'])
        need(binary.read_bytes()[:4]==b'\x7fELF' and sha(binary)==artifacts[version]['sha256'],'GNU executable differs')
        features = artifacts[version]['compiler_artifact']['features']
        need('xa' in features and 'experimental_changed_commit' not in features,'XA features differ')
        for mode,direction in itertools.product(modes,result['directions']):
            label=version+'-'+(mode+'-' if mode!='normal' else '')+direction;case=out/label;commit=direction=='commit'
            proof=load(case/('observations/proof/original-java-xa.json' if mode=='normal' else 'observations/proof/original-java-xa-fault.json'))
            checkpoint=load(case/'checkpoint.json')
            xid=proof['xid'];branch=int(proof['branch_id']);resource=proof['resource_id']
            need(checkpoint['branch_type']==3 and checkpoint['phase']==('Commit' if commit else 'Rollback') and checkpoint['xid']==xid and int(checkpoint['branch_id'])==branch and checkpoint['resource_id']==resource,'Prepared identity differs')
            need(proof['journal']==('ExternalHost' if result.get('normal_host') else 'Completed') and proof['prepared_remaining']==0 and proof['phase_one_reports']==0 and proof['branch_type']==3 and proof['lock_key'] is None and proof['application_data'] is None,'XA completion proof differs')
            expected_rows=[[1,42]] if commit else []
            need(proof['business']==expected_rows,'XA terminal proof differs')
            expected='Committed' if commit else 'Rollbacked'
            if mode=='normal':need(proof['global_status']==expected,'XA terminal proof differs')
            else:need(proof['mode']==mode and proof['expected_tc_terminal']==expected and (result.get('typed_end_trace') or proof['initial_global_status'] in [None,expected]) and proof['client_end_requests']==1 and proof['finished_inferred_as_success'] is False,'Unknown initial XA end was treated as terminal success')
            state=load(case/'client-started.json');ended=load(case/'client-ended.json')
            need(state['State']['Running'] and state['State']['Pid']>0 and ended['State']['ExitCode']==0 and not ended['State']['Running'],'Actual GNU process did not complete')
            need(state['Config']['User']=='65532:65532' and state['HostConfig']['ReadonlyRootfs'] and state['HostConfig']['CapDrop']==['ALL'] and 'no-new-privileges' in state['HostConfig']['SecurityOpt'],'GNU process isolation differs')
            network_owner=load(out/('network-anchor.json' if result.get('database_faults') else 'mysql-started.json'))
            need(state['HostConfig']['NetworkMode']=='container:'+network_owner['Id'],'GNU client network namespace differs')
            mounts={m['Destination']:m for m in state['Mounts']}
            need(not mounts['/artifacts']['RW'] and mounts['/seata-owned-runtime/xa']['RW'],'GNU artifact/runtime mounts differ')
            expected_source=str(Path(result['work'])/label).replace('\\','/').lower()
            need(mounts['/seata-owned-runtime/xa']['Source'].replace('\\','/').lower()==expected_source and expected_source.startswith(('d:/codex-builds/linux-xa-','e:/codex-builds/linux-xa-')),'Runtime mount is not the owned D/E directory')
            def fact(name):return (out/(label+'-'+name+'.stdout')).read_bytes().strip().replace(b'\r',b'')
            qualifier=('-'+str(branch)).encode();data=xid.encode()+qualifier
            prepared=f'9752\t{len(xid.encode())}\t{len(qualifier)}\t0x{data.hex()}'.encode()
            need(fact('prepared').lower()==prepared.lower(),'Original Prepared bytes differ')
            need(not fact('held-business') and fact('held-locks')==b'0','Prepared visibility or AT locks differ')
            need(fact('held-branch')==f'{xid}\t{branch}\tXA\t1\t{resource}'.encode(),'Original TC XA branch differs')
            identity=f'{xid.encode().hex().upper()}\t{branch}'.encode()
            need(fact('held-control')==identity+b'\t0\t0','Prepared control identity differs')
            need(fact('business')==(b'1\t42' if commit else b'') and not fact('prepared-after') and fact('tc-after')==b'0\t0\t0','Independent XA terminal state differs')
            need(fact('control')==identity+(b'\t1\t1' if commit else b'\t2\t1'),'Independent XA control differs')
            need(fact('witness')==(identity+b'\t1\t1' if commit else b''),'Independent XA commit witness differs')
            def auxiliary_row(tag,phase,completed):
                return f'{tag}\t{xid.encode().hex().upper()}\t{branch}\t{phase}\t{completed}\t{resource.encode().hex().upper()}\t1\t1\t1'.encode()
            held_auxiliary=b'\n'.join(auxiliary_row(tag,0,0) for tag in ['014','016','017'])
            final_auxiliary=[auxiliary_row('014',1 if commit else 2,1)]
            if commit:final_auxiliary.append(auxiliary_row('015',1,1))
            final_auxiliary += [auxiliary_row('016',0 if commit else 2,0),auxiliary_row('017',0,0)]
            if commit:final_auxiliary.append(auxiliary_row('018',0,0))
            need(fact('held-auxiliary')==held_auxiliary and fact('auxiliary')==b'\n'.join(final_auxiliary),'XA protocol tables or physical binding differ')
            if mode in ['normal','restart','crash','recover']:frames=[wire.decode(row) for row in load(case/'proxy-events.json') if row.get('event')=='wire']
            else:
                from validate_linux_xa_callback_faults import parse
                frames,summaries,events=parse(case,wire,mode)
            from validate_xa_maintenance_frames import maintenance
            maintenance(frames,resource)
            def only(code):
                values=[r for r in frames if r['code']==code]
                need(len(values)==1,'Original wire count differs: '+str(code))
                return values[0]
            need(not any(r['code']==13 for r in frames),'XA sent AT phase-one report')
            registration=only(11);response=only(12)
            need(registration['xid']==xid and registration['branch_type']==3 and registration['resource']==resource and registration['lock_key']=='' and registration['application_data']=='','Original registration fields differ')
            need(response['branch_id']==branch and response['result']==1 and response['error']==0 and response['id']==registration['id'] and response['connection']==registration['connection'],'Original registration receipt differs')
            if mode in ['normal','restart','crash','recover']:
                callbacks=[r for r in frames if r['code']==(3 if commit else 5)]
                replies=[r for r in frames if r['code']==(4 if commit else 6)]
                key=lambda r:(r['connection'],r['id'])
                need(callbacks and replies and len({key(r) for r in callbacks})==len(callbacks)
                    and (mode=='recover' or (len(callbacks)==len(replies) and {key(r) for r in callbacks}=={key(r) for r in replies}))
                    and not any(r['code'] in ([5,6] if commit else [3,4]) for r in frames),'Original callback coverage differs')
                for callback in callbacks:
                    need(callback['xid']==xid and callback['branch_id']==branch and callback['branch_type']==3 and callback['resource']==resource and callback['application_data']=='','Original callback identity differs')
                    matched=[r for r in replies if key(r)==key(callback)]
                    if not matched:
                        need(mode=='recover','Unanswered normal XA callback');continue
                    reply,=matched
                    need(callback['xid']==reply['xid']==xid and callback['branch_id']==reply['branch_id']==branch and callback['branch_type']==3 and callback['resource']==resource and callback['application_data']=='','Original callback identity differs')
                    success=reply['result']==1 and reply['error']==0 and reply['status']==(5 if commit else 8)
                    retry=result.get('xa_access') and mode=='recover' and reply['result']==0 and reply['error']==0 and reply['status']==(6 if commit else 9) and reply.get('message')=='resource action not confirmed'
                    need((success or retry) and registration['sequence']<callback['sequence']<reply['sequence'],'Original callback completion differs')
                need(any(r['result']==1 and r['status']==(5 if commit else 8) for r in replies),'Original callback never completed')
            else:
                from validate_linux_xa_callback_faults import callbacks
                callbacks(out,case,frames,summaries,events,mode,commit,xid,branch,resource)
            if result.get('normal_host'):
                from validate_linux_xa_normal_host import verify_host
                verify_host(out,case,mode,frames,checkpoint,commit)
            if mode in ['restart','crash']:
                from validate_linux_xa_database_fault import verify_database
                verify_database(out,case,mode,checkpoint,frames,commit)
            end=only(7 if commit else 9)
            need(end['xid']==xid,'Original global end differs')
            need(len([r for r in frames if r['code']==1])==1,'Original global Begin repeated')
            if mode=='normal':
                end_reply=only(8 if commit else 10)
                need(end_reply['result']==1 and end_reply['error']==0 and end_reply['status']==(9 if commit else 11) and end_reply['id']==end['id'] and end_reply['connection']==end['connection'],'Original global end differs')
            elif not result.get('typed_end_trace'):
                end_replies=[r for r in frames if r['code']==(8 if commit else 10)]
                need(len(end_replies)<=1 and all(r['id']==end['id'] and r['connection']==end['connection'] for r in end_replies),'Unknown original global reply correlation differs')
            if result.get('typed_end_trace'):
                from validate_linux_xa_end_trace import verify_case
                need('SEATA_XA_TM_REQUEST_TIMEOUT_MS='+str(result['tm_request_timeout_ms']) in state['Config']['Env'],'Actual client TM timeout differs')
                need(result['tm_request_timeout_ms'] in [5000,15000,30000],'Typed TM budget unsupported')
                verify_case(case,frames,'Commit' if commit else 'Rollback',xid,result['tm_request_timeout_ms'])
                trace=load(case/'observations/proof/original-java-xa-end-result.json')['observation']
                initial=proof['global_status'] if mode=='normal' else proof['initial_global_status']
                need(initial==(trace['status'] if trace['kind']=='observed' else None),'Typed observation and original initial status disagree')
            native=[]
            for line in ((fact('native-before-restart')+b'\n') if mode in ['restart','crash'] else b'').decode().splitlines()+fact('native-commands').decode().splitlines():
                _,argument=line.split('\t',1)
                if not argument.startswith('XA RECOVER'):native.append(argument)
            suffix="X'"+xid.encode().hex().upper()+"',X'"+qualifier.hex().upper()+"',9752"
            need(native==['XA '+name+' '+suffix for name in ['START','END','PREPARE','COMMIT' if commit else 'ROLLBACK']],'Original native XA sequence differs')
            journal=(case/('observations/host-journal/branches.log' if result.get('normal_host') else 'observations/java-journal/branches.log')).read_bytes()
            need(journal[:8]==b'SRMJNL01','Original journal header differs')
            payload=struct.pack('>HH',3 if commit else 5,len(xid.encode()))+xid.encode()+struct.pack('>qBH',branch,3,len(resource.encode()))+resource.encode()+b'\x00'*4
            pos=8;states=[]
            while pos<len(journal):
                size=int.from_bytes(journal[pos:pos+4],'big');pos+=4;record=journal[pos:pos+size];pos+=size
                need(len(record)==size and size>=13 and zlib.crc32(record[:-4])==int.from_bytes(record[-4:],'big'),'Original journal CRC differs')
                need(int.from_bytes(record[:8],'big')==len(states)+1 and record[9:-4]==payload,'Original journal identity differs')
                states.append(record[8])
            need(states==[1,3],'Original journal Pending/Completed differs')
            cases.append(label)
    cleanup=load(out/'cleanup.json')
    need(len(cleanup)==2+int(bool(result.get('database_faults')))+result['globals']+result.get('normal_host_containers',0)+result.get('binding_containers',0)+result.get('tls_refusal_containers',0)+result.get('tc_mtls_containers',0)+result.get('tc_refusal_containers',0)+result.get('permission_containers',0)+result.get('access_containers',0)+result.get('credential_refusal_containers',0)+result.get('certificate_refusal_containers',0)+result.get('certificate_probe_containers',0) and all(r['verified_owner']==result['owner'] for r in cleanup),'Owned container cleanup differs')
    if result.get('database_certificates'):
        from validate_linux_xa_certificates import certificates
        certificates(out)
    if result.get('database_credentials'):
        from validate_linux_xa_credentials import credentials
        credentials(out)
    if result.get('xa_access'):
        from validate_linux_xa_access import access
        access(out)
    if result.get('least_privilege'):
        from validate_linux_xa_privileges import privileges
        privileges(out)
    if result.get('tc_mtls'):
        from validate_linux_xa_tc_mtls import tc_mtls
        tc_mtls(out)
    if result.get('database_tls'):
        from validate_linux_xa_database_tls import database_tls
        database_tls(out)
    print(json.dumps(dict(status='verified',globals=len(cases),scope=('GNU/Linux XA explicit test TC retry overlay' if result.get('tc_retry_guard') else 'GNU/Linux original TC XA selected normal/fault modes')+'; production remains open')))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path)
    verify(parser.parse_args().packet)
