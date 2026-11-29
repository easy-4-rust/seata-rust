"""Require the requested sustained workload plus same-process OS resource samples."""
import argparse,json,subprocess
from pathlib import Path
import validate_at_concurrent as base
from inventory_rebuilt import need,sha


def resources(folder,version,concurrency,rounds,minimum_seconds):
    root=folder/(version+'-c'+str(concurrency))
    proof=base.load(root/'observations/result.json');txs=proof['transactions']
    active=max(t['finished_us'] for t in txs)-min(t['started_us'] for t in txs)
    need(active>=minimum_seconds*1_000_000,'Insufficient actual transaction activity')
    groups=[txs[i*concurrency:(i+1)*concurrency] for i in range(rounds)]
    gaps=[min(t['started_us'] for t in groups[i+1])-max(t['finished_us'] for t in groups[i]) for i in range(rounds-1)]
    need(all(0<=gap<=5_000_000 for gap in gaps),'Load stopped between rounds')
    owned=base.load(root/'owned-client.json');end=base.load(root/'owned-client-exit.json')
    command=base.load(root/'client-command.json')
    binary=Path(command['path'])
    need(sha(binary)==command['sha256'],'Executed native artifact drift')
    raw=binary.read_bytes()
    need(raw.startswith(b'MZ'),'Native load artifact is not a Windows PE')
    # Windows PE 不保证嵌入 ELF 的 rustc .comment；核对显式工具链与原构建调用。
    compiler=(folder/(version+'-compiler.stdout')).read_text(encoding='utf-8')
    need(compiler.startswith('rustc '+version+'.0 '),'Compiler observation differs')
    build,=[r for r in base.load(folder/'commands.json') if r['label']==version+'-build']
    need(build['argv'][:3]==['cargo','+'+version+'.0','test'],'Build toolchain invocation differs')
    builds=[json.loads(line) for line in (folder/(version+'-build.stdout')).read_bytes().splitlines() if line.startswith(b'{')]
    artifacts=[row for row in builds if row.get('reason')=='compiler-artifact' and row['target']['name']=='live_at_load_java' and row.get('executable')]
    need(len(artifacts)==1 and Path(artifacts[0]['executable'])==binary,'Build executable differs')
    need(owned['argv']==command['argv'] and owned['pid']==end['pid'] and owned['tc_pid']==end['tc_pid'], 'Owned process identity changed')
    need(end['exit_code']==0 and owned['pid']!=owned['tc_pid'],'Native client did not exit successfully')
    need(owned['tc_pid'] in base.load(root/'process-cleanup.json')['pids'],'Observed TC is not the owned TC')
    samples=base.load(root/'resource-samples.json')
    need(len(samples)==end['samples'] and len(samples)>=20,'Missing sustained resource samples')
    need(samples[0]['monotonic_ns']>=owned['started_monotonic_ns'] and samples[-1]['monotonic_ns']<end['finished_monotonic_ns'],'Resource sampling outside owned lifetime')
    need(samples[-1]['monotonic_ns']-samples[0]['monotonic_ns']>=minimum_seconds*800_000_000,'Resource sampling did not cover sustained lifetime')
    need(all(0<b['monotonic_ns']-a['monotonic_ns']<=30_000_000_000 for a,b in zip(samples,samples[1:])),'Resource sampling gap or reversed clock')
    counts=[s['completed_rounds'] for s in samples]
    need(counts==sorted(counts) and 0<=counts[0]<counts[-1]<=rounds and counts[-1]>=rounds-16,'Observed load progress missing')
    measures={}
    for pid in [owned['pid'],owned['tc_pid']]:
        rows=[]
        for sample in samples:
            need({p['Id'] for p in sample['processes']}=={owned['pid'],owned['tc_pid']},'Sampled PID set differs')
            row,=[p for p in sample['processes'] if p['Id']==pid];rows.append(row)
            need(all(type(row[k]) is int and row[k]>0 for k in ['WorkingSet64','PrivateMemorySize64','HandleCount','ThreadCount']),'Invalid OS resource sample')
        need(len({row['StartTime'] for row in rows})==1,'PID recycled during load')
        need(all(b['CpuMs']>=a['CpuMs'] for a,b in zip(rows,rows[1:])) and rows[-1]['CpuMs']>rows[0]['CpuMs'],'CPU observation did not advance')
        measures['native' if pid==owned['pid'] else 'original_tc']=dict(pid=pid,start_time=rows[0]['StartTime'],
            **{key:dict(first=rows[0][key],last=rows[-1][key],peak=max(r[key] for r in rows))
               for key in ['WorkingSet64','PrivateMemorySize64','HandleCount','ThreadCount','CpuMs']})
    return dict(Rust=version,rounds=rounds,transactions=len(txs),active_us=active,
                maximum_round_gap_us=max(gaps),samples=len(samples),resources=measures)


def verify(folder,digest,rounds=256,minimum_seconds=300):
    need(rounds==256 and minimum_seconds==300,'Sustained acceptance scope cannot be weakened')
    required=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','--',
        'Cargo.toml','Cargo.lock','crates','third_party'],cwd=base.ROOT).decode().splitlines()
    need(set(required).issubset({r['path'] for r in base.load(folder/'source-inputs.json')}),'Executed product/dependency input inventory is incomplete')
    measurements=base.verify(folder,digest,expected_rounds=rounds)
    scope=base.load(folder/'result.json')
    need(scope['concurrency_levels']==[8] and scope['minimum_active_seconds']==minimum_seconds,'Incorrect sustained matrix')
    observed=[resources(folder,v,8,rounds,minimum_seconds) for v in scope['Rust_versions']]
    return dict(status='SUSTAINED_AT_PROFILE_VERIFIED',measurements=measurements,observations=observed,
                production_capacity_certified=False,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path);args=parser.parse_args()
    print(json.dumps(verify(args.folder,sha(args.folder/'catalog.json')),indent=2))
