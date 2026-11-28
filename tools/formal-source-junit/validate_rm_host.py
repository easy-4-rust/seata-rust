"""Independently verify normal-feature host process evidence and original native registration frames."""
import argparse
import hashlib
import json
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT, module, need, reg, sha


def verify(out):
    catalog=json.loads((out/'catalog.json').read_bytes())['members']
    names=set()
    for row in catalog:
        name=row['path'];need(not Path(name).is_absolute() and '..' not in Path(name).parts and name not in names,'Invalid member')
        names.add(name);need(sha(out/name)==row['sha256'],'Evidence member differs')
    need(names=={p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'},'Catalog coverage differs')
    result=json.loads((out/'result.json').read_bytes())
    need(result==dict(status='passed',versions=['1.99','1.85'],process_cases=18,tc_sha256=reg.JAR_SHA,mocks=False,
        scope='normal-feature RM host startup, binding admission, HTTP and shutdown with original TC; Pending recovery remains separate'),'Scope differs')
    for name,digest in json.loads((out/'source-inputs.json').read_bytes()).items():need(sha(ROOT/name)==digest,'Executed source differs')
    for row in json.loads((out/'dependencies.json').read_bytes()):need(sha(Path(row['path']))==row['sha256'],'Java dependency differs')
    commands=json.loads((out/'commands.json').read_bytes());need(all(c['exit_code']==0 for c in commands),'Fixture command failed')
    for version in result['versions']:
        build=next(c for c in commands if c['label']=='build-'+version)
        need('--features' not in build['argv'] and '--all-features' not in build['argv'],'Normal host enabled experimental features')
    need((out/'final-counts.stdout').read_bytes().strip()==b'0\t0\t0\t0','Unexpected transaction rows')
    observations=json.loads((out/'observations.json').read_bytes())
    scenarios={'shutdown','eof','invalid','default_stdin','restart','binding','occupied','startup_timeout','reopen'}
    need(len(observations)==18 and {(o['version'],o['scenario']) for o in observations}=={(v,s) for v in result['versions'] for s in scenarios},'Case coverage differs')
    decoder=module('rm_host_wire_audit',ROOT/'tools/java-go-at-shared-lock/wire.py')
    for row in observations:
        folder=out/row['version']/row['scenario']
        command=json.loads((folder/'command.json').read_bytes())
        events=[json.loads(line) for line in (folder/'host.stdout').read_bytes().splitlines()]
        if row['scenario'] in {'binding','occupied','startup_timeout'}:
            need(not events,'Failed startup emitted success')
            error=json.loads((folder/'host.stderr').read_bytes())
            need(error==row['error'] and error['exit_code']==1 and error['event']=='error','Wrong startup error')
            need(not any(error[k] for k in ['client_cleanup_failed','database_cleanup_failed','metrics_cleanup_failed']),'Cleanup failure')
        else:
            need(events[0]==row['start'] and events[0]['pid']==command['pid'] and events[0]['schema_version']==1,'Started event differs')
            need(row['live']==dict(status=200,body='live\n') and row['ready']==dict(status=200,body='ready\n') and row['unauthorized']['status']==401,'Probe result differs')
            if row['scenario']=='invalid':
                need(len(events)==1 and row['exit_code']==64 and json.loads((folder/'host.stderr').read_bytes())['stage']=='usage','Invalid control differs')
            elif row['scenario']=='default_stdin':need(len(events)==1 and row['exit_code']=='owned kill','Default stdin observation differs')
            else:need(events[-1]==dict(schema_version=1,event='stopped',clean=True) and row['exit_code']==0 and not (folder/'host.stderr').read_bytes(),'Clean shutdown differs')
    for observation in observations:
        folder=out/observation['version']/observation['scenario'];proxy=json.loads((folder/'proxy-result.json').read_bytes())
        need(proxy['field_translation'] is False and proxy['fault_injection'] is False,'Proxy altered frames')
        if observation['scenario']=='default_stdin':
            need(all(e.startswith('ConnectionResetError(10054,') for e in proxy['errors']) and len(proxy['errors'])<=1,'Unexpected owned-kill error')
        else:need(not proxy['errors'],'Ordinary scenario lost frames')
        frames=[]
        for row in json.loads((folder/'proxy-events.json').read_bytes()):
            if row['event']!='wire':continue
            if row['payload_type']==111:
                frame=bytes.fromhex(row['frame_hex']);head=int.from_bytes(frame[7:9],'big')
                need(hashlib.sha256(frame).hexdigest()==row['sha256'] and int.from_bytes(frame[3:7],'big')==len(frame) and frame[:3]==b'\xda\xda\x01' and row['kind']==frame[9]==2,'Cleanup frame differs')
                reader=decoder.Reader(frame[head+2:]);need(reader.integer(1)==0 and reader.string().startswith('jdbc:mysql://127.0.0.1:') and reader.integer(2,True)==7,'Cleanup body differs');reader.end();continue
            value=decoder.decode(row);value['direction']=row['direction'];frames.append(value)
        requests=[f for f in frames if f['code']==103]
        expected=0 if observation['scenario'] in ['binding','startup_timeout'] else 1
        need(len(requests)==expected and not any(f['code'] in [1,3,5,7,9,11,13,101] for f in frames),'Host registration/business boundary differs')
        for request in requests:
            need(request['direction']=='sdk-to-tc' and request['resource'].startswith('jdbc:mysql://127.0.0.1:'),'Resource registration differs')
            matches=[f for f in frames if f['code']==104 and f['connection']==request['connection'] and f['id']==request['id']]
            need(len(matches)==1 and matches[0]['identified'] and matches[0]['direction']=='tc-to-sdk','Original TC did not identify host')
    print('RM_HOST_VERIFIED '+str(out),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--evidence',type=Path,required=True);verify(parser.parse_args().evidence.resolve())
