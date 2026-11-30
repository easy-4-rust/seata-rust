"""Semantic tampering controls for GNU TCC proof, with every catalog recomputed."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import struct
import uuid
import zlib
from verify_linux_tcc_host import verify


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def run(out):
    root = Path('E:/codex-builds') / ('linux-tcc-controls-' + uuid.uuid4().hex[:12])
    root.mkdir()
    baseline = verify(out)
    normal, recovered = '199-commit-normal', '199-commit-recover'

    def change(folder, filename, mutate):
        path = folder / filename
        data = json.loads(path.read_bytes()); mutate(data); save(path, data)

    def callback(folder):
        path = folder / 'proxy-events.json'; rows = json.loads(path.read_bytes())
        row = next(r for r in rows if r.get('direction') == 'tc-to-sdk' and r.get('payload_type') == 3)
        raw = bytearray.fromhex(row['frame_hex']); head = int.from_bytes(raw[7:9],'big')
        length = int.from_bytes(raw[head+2:head+4],'big'); raw[head+4+length+8] = 2
        row.update(frame_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest()); save(path,rows)

    def replay(folder):
        path = folder / 'proxy-events.json'; rows = json.loads(path.read_bytes())
        row = copy.deepcopy(next(r for r in rows if r.get('direction') == 'sdk-to-tc' and r.get('payload_type') == 1))
        row['sequence'] = len(rows)+1; rows.append(row); save(path,rows)

    def journal(folder):
        path = folder / 'host.log'; raw = bytearray(path.read_bytes()); at = 8
        while at < len(raw):
            size = struct.unpack('>I',raw[at:at+4])[0]; start = at+4
            if raw[start+8] == 3:
                raw[start+8] = 1; raw[start+size-4:start+size] = struct.pack('>I',zlib.crc32(raw[start:start+size-4]))
                path.write_bytes(raw); return
            at = start+size
        raise RuntimeError('No completed journal record')

    def checksum(folder):
        path = folder / (normal+'-context.stdout'); rows = path.read_text().splitlines()
        fields = rows[0].split('\t'); fields[-1] = ('0' if fields[-1][0] != '0' else '1')+fields[-1][1:]
        rows[0] = '\t'.join(fields); path.write_text('\n'.join(rows)+'\n')

    def pid(folder):
        first = json.loads((folder/'host-container-started.json').read_bytes())['State']['Pid']
        change(folder,'recovered-container-started.json',lambda v:v['State'].update(Pid=first))

    def abandoned_commit(folder):
        identity=json.loads((folder/recovered/'abandoned-mysql-session.json').read_bytes())['connection_id']
        path=folder/(recovered+'-queries.stdout')
        with path.open('a') as stream:stream.write(str(identity)+'\tQuery\t'+b'COMMIT'.hex()+'\n')

    def missing_probe_event(folder, kind, sql):
        failed=json.loads((folder/'199-binding-retirement.json').read_bytes())
        exclude={failed['cancelled_connection'],failed['timed_out_connection']}
        path=folder/'199-component-queries.stdout';rows=[line.split('\t') for line in path.read_text().splitlines()]
        thread=next(t for t,k,s in rows if int(t) not in exclude and k=='Execute' and bytes.fromhex(s)==b'SELECT 1 FROM seata_rs_tcc_fence_v1 LIMIT 0 FOR UPDATE')
        rows=[r for r in rows if not(r[0]==thread and r[1]==kind and bytes.fromhex(r[2])==sql)]
        path.write_text('\n'.join('\t'.join(r) for r in rows)+'\n')

    variants = [
        ('root-actor',lambda p:change(p/normal,'host-container-started.json',lambda v:v['Config'].update(User='0:0')),'Actor sandbox differs'),
        ('capabilities',lambda p:change(p/normal,'host-container-started.json',lambda v:v['HostConfig'].update(CapDrop=[])),'Actor sandbox differs'),
        ('nonlinux-tc',lambda p:change(p,'tc-started.json',lambda v:v['Config'].update(Entrypoint=['bash'])),'Actual Linux original TC missing'),
        ('not-killed',lambda p:change(p/recovered,'host-killed.json',lambda v:v['State'].update(ExitCode=0)),'Actual SIGKILL not observed'),
        ('same-kernel-pid',lambda p:pid(p/recovered),'Kernel process takeover missing'),
        ('replaced-pending',lambda p:(p/recovered/'pending-journal.bin').write_bytes((p/recovered/'host.log').read_bytes()),'Original Pending journal replaced'),
        ('wrong-journal-valid-crc',lambda p:journal(p/normal),'GNU durable original branch history differs'),
        ('callback-mode',lambda p:callback(p/normal),'Original callback data changed'),
        ('changed-receipt',lambda p:change(p/normal,'completed.json',lambda v:v['branches'][0].update(branch_id='1')),'Original namespace producer/receipts differ'),
        ('physical-business',lambda p:(p/(normal+'-business.stdout')).write_text(''),'Physical business terminal differs'),
        ('health-not-restored',lambda p:change(p/normal,'health.json',lambda v:v['checks'][2]['observations'][-1].update(status=503)),'Same GNU host schema health did not recover'),
        ('context-checksum',checksum,'Reporting context checksum differs'),
        ('replayed-begin',lambda p:replay(p/normal),'Global/branch replay observed'),
        ('component-failed',lambda p:change(p,'199-components.json',lambda v:v[0]['stopped']['State'].update(ExitCode=1)),'GNU component did not complete in owned image'),
        ('binding-mutation-admitted',lambda p:change(p,'199-binding-schema.json',lambda v:v['cases'][0].update(reporting_rejected=False)),'Schema mutation admitted or restoration missing'),
        ('scope-overstated',lambda p:change(p,'result.json',lambda v:v.update(full_host_gate=True)),'Runtime scope overstated'),
        ('runtime-not-cleaned',lambda p:change(p,'cleanup.json',lambda v:v[0].update(removed=False)),'Owned Linux runtime remains'),
        ('abandoned-attempt-committed',abandoned_commit,'Try or committed business terminal replayed'),
        ('missing-probe-rollback',lambda p:missing_probe_event(p,'Query',b'ROLLBACK'),'Original probe did not roll back'),
        ('missing-normal-quit',lambda p:missing_probe_event(p,'Quit',b''),'Normal probe did not retire gracefully'),
        ('failed-probe-still-active',lambda p:(p/'199-component-retired-sessions.stdout').write_text('1\n'),'Original failed probe sessions remain active'),
        ('killed-business-changed',lambda p:(p/(recovered+'-killed-business.stdout')).write_text('1\t14\n2\t7\n'),'Killed attempt changed committed business/Fence'),
        ('killed-sql-still-active',lambda p:(p/(recovered+'-abandoned-session-count.stdout')).write_text('1\n'),'Killed host SQL session remains'),
    ]
    results = []
    for name, mutate, expected in variants:
        case = root / name; shutil.copytree(out,case); mutate(case)
        save(case/'catalog.json',[dict(path=p.relative_to(case).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
                                 for p in sorted(case.rglob('*')) if p.is_file() and p.name!='catalog.json'])
        try:
            verify(case)
        except ValueError as error:
            if str(error) != expected:
                raise RuntimeError(name+' failed for unexpected reason: '+str(error)) from error
            results.append(dict(name=name,rejected=True,reason=str(error),catalog_recomputed=True))
        else:
            raise RuntimeError('Corrupt GNU evidence accepted: '+name)
    result = dict(baseline=baseline,controls=results,rejected=len(results),retained_work=str(root))
    save(root/'result.json',result);return result


if __name__ == '__main__':
    parser=argparse.ArgumentParser();parser.add_argument('evidence',type=Path)
    print(json.dumps(run(parser.parse_args().evidence),sort_keys=True))
