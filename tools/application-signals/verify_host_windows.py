"""Independent early-event, source, binary and cancellation verification."""
import argparse,hashlib,json,struct,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
TEST='signal_before_first_wait_is_retained_and_wait_cancellation_is_safe'


def need(value,reason):
    if not value:raise ValueError(reason)


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):return json.loads(path.read_bytes())


def verify(green,red):
    for packet in [green,red]:
        members=load(packet/'catalog.json')
        need(members=={p.relative_to(packet).as_posix():sha(p) for p in packet.rglob('*') if p.is_file() and p.name!='catalog.json'},'Catalog differs')
        for row in load(packet/'source-inputs.json'):
            need(sha(packet/'source'/row['path'])==row['sha256'],'Archived source differs')
            if packet==green:need(sha(ROOT/row['path'])==row['sha256'],'Current source differs')
    good=load(green/'result.json');bad=load(red/'result.json')
    need(good['status']=='passed' and bad['status']=='expected_red','Run classification differs')
    expected={(version,event) for version in ['1.99','1.85'] for event in [0,1]}
    for packet,result in [(green,good),(red,bad)]:
        need(len(result['cases'])==4 and {(r['version'],r['event']) for r in result['cases']}==expected,'OS case coverage differs')
        need(len({r['pid'] for r in result['cases']})==4,'Owned process identities reused')
        for row in result['cases']:
            folder=packet/(row['version']+'-'+str(row['event']));pid=row['pid'];binary=Path(row['binary'])
            need(load(folder/'observed.json')==row,'Per-process observation differs')
            need(binary.is_absolute() and sha(binary)==row['binary_sha256'],'Test binary differs')
            raw=binary.read_bytes();need(raw[:2]==b'MZ' and len(raw)>=64,'Native PE binary required')
            offset=struct.unpack_from('<I',raw,0x3c)[0]
            need(raw[offset:offset+6]==b'PE\x00\x00\x64\x86','AMD64 PE binary required')
            need(row['command']==[str(binary),'--exact',TEST,'--ignored','--nocapture'],'Actual test command differs')
            ready=dict(pid=pid,first_wait_polled=False)
            need(row['ready']==load(folder/'ready.json')==ready and (folder/'poll').exists(),'Pre-poll identity differs')
            deliveries=row['deliveries']
            # Windows monotonic clock readings can share a tick. The source-bound
            # controller creates the poll gate only after the helper has returned.
            need(deliveries and deliveries[0]['before_ns']<deliveries[0]['after_ns']<=row['poll_release_ns'],
                'First event was not sent before poll')
            for delivery in deliveries:
                need(delivery['pid']==pid and delivery['exit_code']==0 and delivery['before_ns']<delivery['after_ns'],'Owned console delivery differs')
            if packet==green:
                need(row['creationflags']==16 and row['hidden_console'] is True,'Hidden isolated console differs')
                need([d['event'] for d in deliveries]==[row['event'],1-row['event']] and deliveries[1]['before_ns']>row['poll_release_ns'],'Cancel reuse event order differs')
                need(row['exit_code']==0 and row['expected_red'] is False,'Successful process exit missing')
                need(load(folder/'completed.json')==dict(received_before_first_poll=True,cancelled_wait_reused=True),'Completion assertion differs')
                need((folder/'again').read_bytes()==b'cancelled wait; receiver is still owned','Cancelled wait proof differs')
                need(b'test result: ok. 1 passed; 0 failed; 0 ignored;' in (folder/'stdout').read_bytes(),'Target test did not pass')
                need(('rustc '+row['version']+'.0 ').encode() in (green/(row['version']+'-rustc.stdout')).read_bytes(),'Compiler version differs')
                build=load(green/(row['version']+'-build-command.json'))
                need(build['exit_code']==0 and build['argv'][:3]==['cargo','+'+row['version']+'.0','test']
                    and build['argv'][-4:]==['--test','process_signals','--no-run','--message-format=json'],'Native build command differs')
            else:
                need(row['expected_red'] is True and row['exit_code']!=0 and len(deliveries)==1,'Old path did not fail')
                need(row['exit_code'] in [-1073741510,3221225786] or b'signal delivered before first poll must be retained' in (folder/'stdout').read_bytes(),'Unrelated old-path failure')
                need(not (folder/'completed.json').exists(),'Old path unexpectedly completed')
    old=subprocess.check_output(['git','show','b4e11f03b:examples/mysql_rm_host/src/process_control.rs'],cwd=ROOT)
    need(hashlib.sha256(old).hexdigest()==sha(red/'source/examples/mysql_rm_host/src/process_control.rs'),'Old implementation provenance differs')
    need(sha(green/'source/examples/mysql_rm_host/src/process_control.rs')!=sha(red/'source/examples/mysql_rm_host/src/process_control.rs'),'No implementation change')
    return dict(status='passed',windows_versions=['1.99','1.85'],real_successful_processes=4,real_old_path_failures=4,
        received_before_first_poll=True,cancelled_wait_reused=True,database_transactions=0,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('green',type=Path);parser.add_argument('red',type=Path);args=parser.parse_args()
    print(json.dumps(verify(args.green,args.red),indent=2))
