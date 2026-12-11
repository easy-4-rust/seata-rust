"""Audit current-source GNU, workspace and actual legacy-report RED/GREEN evidence."""
import hashlib,json,re,subprocess,zipfile
from pathlib import Path
from tc_certificate_auth_audit import source,migration
from java250_rust_tc_tm import ROOT
from java250_rm_wire_verify import rows
E=ROOT/'docs/phase-5/evidence'
G=E/'gnu-tc-legacy-report-20261211_144700_3ce78bbc'
BASE='288e93d3fa17c731f19f02a9e5c4ca737b3343cc'
COORD='server/seata_server/src/service/tc_coordinator.rs'
def load(p):return json.loads(p.read_bytes())
def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(p):return p.read_text(encoding='utf-8')
def historical(out):
    records=load(out/'source-inputs.json')
    with zipfile.ZipFile(out/'source-inputs.zip') as z:
        assert set(z.namelist())=={r['path'] for r in records}
        assert all(sha(z.read(r['path']))==r['sha256'] for r in records)
        assert z.read(COORD)==subprocess.check_output(['git','show',BASE+':'+COORD],cwd=ROOT)
    return len(records)
def verify():
    assert source(G)==604
    result=load(G/'result.json');assert result['status']=='TC_GNU_LEGACY_REPORT_EXECUTED'
    assert len(result['runs'])==32 and len(result['suites'])==44 and all(r['passed'] for r in result['runs']+result['suites'])
    commands={r['label']:r for r in load(G/'commands.json')};artifacts=load(G/'artifacts.json');counts={}
    for v in ['1.99','1.85']:
        assert commands[v+'-build']['exit_code']==commands[v+'-clippy']['exit_code']==0
        assert 'release: '+v+'.0' in read(G/(v+'-rustc.stdout'))
        for a in artifacts[v].values():
            raw=Path(a['path']).read_bytes();assert sha(raw)==a['sha256'] and raw[:6]==b'\x7fELF\x02\x01' and raw[18:20]==b'\x3e\x00'
            assert a['compiler_marker'].startswith('rustc version '+v+'.0 ')
        suites=[r for r in result['suites'] if r['version']==v];assert len(suites)==22
        values=[]
        for r in suites:
            m=re.search(r'test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;',read(G/(r['label']+'.stdout'))+read(G/(r['label']+'.stderr')));assert m;values.append(tuple(map(int,m.groups())))
        counts[v]=dict(passed=sum(x[0] for x in values),ignored=sum(x[1] for x in values))
        cases=[r for r in result['runs'] if r['version']==v];assert len(cases)==len({r['test'] for r in cases})==16
        for r in cases:
            label=r['label'];assert commands[label+'-wait']['exit_code']==0 and read(G/(label+'-wait.stdout')).strip()=='0'
            assert 'test result: ok. 1 passed;' in read(G/(label+'.stdout'))+read(G/(label+'.stderr'))
        assert 'LEGACY_REPORT_GUARDS accepted=6 rejected=16 modes=3' in read(G/(v+'-mysql_tc_legacy_report-live.stdout'))
        migration(G,v,'schema')
        assert all(not rows(G/(v+'-'+n+'.stdout')) for n in ['branches','locks','claims'])
        row,=[r for r in rows(G/(v+'-physical.stdout')) if len(r)==6];raw=bytes.fromhex(row[4]);assert sha(raw)==row[5].lower() and json.loads(raw)['status']==int(row[1])==9
    assert len(result['signals'])==4 and {(r['version'],r['signal']) for r in result['signals']}=={(v,s) for v in ['1.99','1.85'] for s in ['SIGINT','SIGTERM']}
    for r in result['signals']:
        assert r['pid']==1 and r['exit_code']==0 and [e['event'] for e in r['events']]==['ready','stopped']
        assert commands[r['version']+'-'+r['signal']+'-deliver']['argv'][:4]==['docker','kill','--signal',r['signal']]
    c=load(G/'cleanup.json');assert c['all_removed'] and c['created']==c['removed']==81
    for label,r in commands.items():
        if label.startswith('absence-'):assert r['exit_code']!=0 and 'no such object' in read(G/(label+'.stderr')).lower()
    component=load(G/'gnu-185-stdlib.json');assert component['component_sha256']=='285e105d25ebdf501341238d4c0594ecdda50ec9078f45095f793a736b1f1ac2'
    assert all(sha((Path(component['sysroot'])/n).read_bytes())==h for n,h in component['files'].items())
    workspace=[];workspace_versions=set()
    for n in ['tc-legacy-workspace-20261211_144449_181d2900','tc-legacy-workspace-20261211_144449_4f52035d']:
        out=E/n;count=source(out);commands_=load(out/'commands.json');assert len(commands_)==6 and all(r['exit_code']==0 for r in commands_)
        profile=load(out/'profile.json');version=profile['rust_version'];assert version in ['1.99','1.85'] and version not in workspace_versions;workspace_versions.add(version)
        tool='+stable' if version=='1.99' else '+1.85.0'
        assert 'release: '+version+'.0' in read(out/'rustc.stdout') and profile['platform']=='windows'
        assert commands_[0]['argv']==['rustc',tool,'-Vv']
        assert all(r['argv'][0]=='cargo' and r['argv'][1]==tool for r in commands_[1:])
        assert {r['label'] for r in commands_}=={'rustc','default','default-strict','tls','tls-strict','fmt'}
        result_=load(out/'result.json');assert result_['status']=='TC_LEGACY_WORKSPACE_AND_STRICT_PASSED'
        for r in result_['results']:
            raw=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',read(out/(r['mode']+'.stdout')))
            assert [sum(int(x[i]) for x in raw) for i in range(3)]==[r['passed'],0,r['ignored']]
            assert r['passed']==(971 if r['mode']=='default' else 981)
        workspace.append(dict(path=n,source_inputs=count,results=result_['results']))
    assert workspace_versions=={'1.99','1.85'}
    tdd=[]
    for n in ['tc-legacy-report-red-20261211_144046_1bf1d15c','tc-legacy-report-red-20261211_144046_beaa9282','tc-legacy-report-green-20261211_144222_92ac5093','tc-legacy-report-green-20261211_144222_9d358252']:
        out=E/n;profile=load(out/'profile.json');red=profile['phase']=='red';assert (historical(out) if red else source(out))==5
        assert load(out/'result.json')['status']=='TC_LEGACY_REPORT_BEHAVIOR_'+profile['phase'].upper()
        commands_={r['label']:r for r in load(out/'commands.json')};log=read(out/'behavior.stdout')+read(out/'behavior.stderr');assert 'could not compile' not in log
        if red:assert commands_['behavior']['exit_code']!=0 and 'legacy default-AT report must follow the authorized stored branch' in log
        else:assert commands_['behavior']['exit_code']==0 and 'LEGACY_REPORT_GUARDS accepted=6 rejected=16 modes=3' in log
        physical=rows(out/'physical.stdout');bs=[r for r in physical if len(r)==3 and r[1].startswith('7B')];gs=[r for r in physical if len(r)==3 and not r[1].startswith('7B')]
        assert len(bs)==len(gs)==(1 if red else 3) and all(r[:2]==(['1','3'] if red else ['1','4']) for r in gs)
        assert physical[-1]==(['3'] if red else ['12']);modes=set()
        for r in bs:
            raw=bytes.fromhex(r[1]);b=json.loads(raw);assert sha(raw)==r[2].lower() and b['client_id']=='owner' and b['status']==1
            assert b['application_data']==('explicit-context' if red else 'legacy-updated-context');modes.add(b['branch_type'])
        assert modes==({1} if red else {0,1,3}) and load(out/'cleanup.json')['removed']
        assert commands_['mysql-absence']['exit_code']!=0 and 'no such object' in read(out/'mysql-absence.stderr').lower()
        tdd.append(dict(path=n,profile=profile))
    report=dict(status='TC_LEGACY_REPORT_FULL_REGRESSION_AUDITED',gnu_source_inputs=604,gnu_live_cases=32,gnu_suites=counts,pid1_signals=4,workspace=workspace,tdd=tdd,whole_plan_complete=False,auditor_sha256=sha(Path(__file__).read_bytes()))
    (G/'legacy-report-audit.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');return report
if __name__=='__main__':print(json.dumps(verify()))
