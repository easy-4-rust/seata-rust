"""Verify all three actual TM wait budgets without manufacturing an error category."""
import argparse
from collections import Counter
import json
from pathlib import Path
from linux_xa_evidence_controls import check, load


def verify(packets):
    assert len(packets)==3, 'Three independent runtime packets required'
    budgets=set(); observations=[]; inputs=None
    for packet in packets:
        check(packet)
        result=load(packet/'result.json')
        assert result['typed_end_trace'] is True and result['globals']==12
        budget=result['tm_request_timeout_ms']
        assert budget not in budgets, 'Duplicate TM wait budget'
        budgets.add(budget)
        current=load(packet/'source-inputs.json')
        assert inputs is None or inputs==current, 'Matrix executed different source bytes'
        inputs=current
        cases=sorted(packet.glob('*/observations/proof/original-java-xa-end-result.json'))
        assert len(cases)==12, 'Typed runtime coverage differs'
        kinds=Counter()
        for path in cases:
            trace=load(path); kind=trace['observation']['kind']; kinds[kind]+=1
            observations.append(dict(packet=packet.name,case=path.parents[2].name,
                request_timeout_ms=budget,kind=kind,elapsed_ms=trace['elapsed_ms'],
                observation=trace['observation'],metrics_after=trace['metrics_after']))
        print(json.dumps(dict(packet=packet.name,request_timeout_ms=budget,kinds=dict(kinds))))
    assert budgets=={5000,15000,30000}, 'TM wait budget matrix incomplete'
    return dict(status='verified',globals=len(observations),request_budgets_ms=sorted(budgets),
        kinds=dict(Counter(row['kind'] for row in observations)),observations=observations,
        whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packets',type=Path,nargs=3)
    parser.add_argument('--report',type=Path)
    args=parser.parse_args(); report=verify(args.packets)
    if args.report:
        assert args.report.resolve().drive.upper() in ['D:','E:']
        assert not args.report.exists(), 'Preserve previous evidence'
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({key:value for key,value in report.items() if key!='observations'}))
