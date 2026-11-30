"""Re-catalog typed End evidence mutations and require semantic rejection."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from linux_xa_evidence_controls import check, load, save


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet',type=Path)
    parser.add_argument('scratch',type=Path)
    args=parser.parse_args()
    assert not args.scratch.exists()
    assert args.scratch.resolve().drive.upper() in ['D:','E:']
    assert args.scratch.resolve().drive==args.packet.resolve().drive
    check(args.packet); args.scratch.mkdir(parents=True)
    paths=sorted(args.packet.glob('*/observations/proof/original-java-xa-end-result.json'))
    assert len(paths)==12
    observed=next(path.relative_to(args.packet) for path in paths if load(path)['observation']['kind']=='observed')
    unsettled=next((path.relative_to(args.packet) for path in paths if load(path)['observation']['kind'] in ['unknown','protocol_failure']),None)
    protocol=next((path.relative_to(args.packet) for path in paths if load(path)['observation']['kind']=='protocol_failure'),None)
    controls=['selection','actual_budget','kind','xid','budget','elapsed','active','opposite','settlement','result_code','exception_code','status_code','message']
    if unsettled: controls+=['request_id','source_unknown']
    if protocol: controls+=['protocol_metric','protocol_uncertainty','protocol_reason']
    rows=[]
    for name in controls:
        packet=args.scratch/name
        shutil.copytree(args.packet,packet,copy_function=os.link)
        relative=protocol if name.startswith('protocol_') else (unsettled if name in ['request_id','source_unknown'] else observed)
        path=packet/relative; value=load(path); observation=value['observation']
        if name=='selection':
            path=packet/'result.json'; value=load(path); value['typed_end_trace']=False
        elif name=='actual_budget':
            path=packet/observed.parents[2]/'client-started.json';value=load(path)
            value['Config']['Env']=[entry for entry in value['Config']['Env'] if not entry.startswith('SEATA_XA_TM_REQUEST_TIMEOUT_MS=')]
        elif name=='kind':observation['kind']='unexpected'
        elif name=='xid':observation['xid']+='-other'
        elif name=='budget':value['request_timeout_ms']+=1
        elif name=='elapsed':value['elapsed_ms']=-1
        elif name=='active':value['metrics_after']['active']=1
        elif name=='opposite':value['opposite_metrics']['observed']=1
        elif name=='settlement':value['metrics_after']['tc_rejected']=1
        elif name=='request_id':observation['request_id']+=1
        elif name=='source_unknown':observation['source_unknown']=False
        elif name in ['result_code','exception_code','status_code']:observation[name]+=1
        elif name=='message':observation['message']='forged-original-message'
        elif name=='protocol_metric':value['metrics_after']['protocol_errors']=0
        elif name=='protocol_uncertainty':observation['may_have_effect']=False
        elif name=='protocol_reason':observation['reason']='fabricated reason'
        save(path,value)
        save(packet/'catalog.json',{path.relative_to(packet).as_posix():hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(packet.rglob('*')) if path.is_file() and path.name!='catalog.json'})
        try:check(packet)
        except ValueError as error:
            rows.append(dict(case=name,rejected=True,reason=str(error)))
        else:raise AssertionError('Typed End weakening accepted: '+name)
    check(args.packet)
    report=dict(status='passed',baseline_before_after=True,controls=rows,whole_plan_complete=False)
    (args.scratch/'result.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',controls=len(rows),report=str(args.scratch/'result.json'))))


if __name__=='__main__':
    main()
