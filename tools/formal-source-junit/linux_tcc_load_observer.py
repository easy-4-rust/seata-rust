"""Compose the pinned load controller with bounded Windows snapshot observation.

Only immutable JSON reads are retried. No registration, Try, report or End is
retried. Keeping the controller unchanged preserves the other live profile.
"""
import argparse
import json
import time
import linux_tcc_load as runtime


def read_snapshot(path,still_running,timeout=20,on_retry=None):
    deadline=time.monotonic()+timeout
    attempts=0
    while True:
        try:return json.loads(path.read_bytes())
        except (FileNotFoundError,PermissionError,json.JSONDecodeError) as error:
            attempts+=1
            if on_retry:on_retry(path,attempts,error)
            if time.monotonic()>=deadline or not still_running():
                raise RuntimeError('Immutable TCC snapshot did not become readable within observation deadline') from error
            time.sleep(.025)


def record_retry(path,attempt,error):
    row=dict(snapshot=path.name,attempt=attempt,error=type(error).__name__,observed_monotonic_ns=time.monotonic_ns())
    with (path.parent/'observer-read-retries.jsonl').open('ab') as stream:
        stream.write(json.dumps(row).encode()+b'\n');stream.flush()


def observed_snapshot(path,still_running,timeout=20):
    return read_snapshot(path,still_running,timeout,record_retry)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--rust',required=True,choices=['199','185']);parser.add_argument('--seconds',type=int,default=3600);parser.add_argument('--maximum',type=int,default=20000);args=parser.parse_args()
    runtime.ready_json=observed_snapshot
    runtime.main(args.rust,args.seconds,args.maximum)
