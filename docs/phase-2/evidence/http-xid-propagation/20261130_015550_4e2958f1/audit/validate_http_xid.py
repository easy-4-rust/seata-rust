"""Independently audit current propagation sources, HTTP transcripts, Java origins and executed mutations."""
import argparse,hashlib,json,re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def need(value,message):
    if not value:raise AssertionError(message)
def read(path):return json.loads(path.read_bytes())
def catalog(path):
    members=read(path/'catalog.json')['members'];names=[r['path'] for r in members]
    need(len(set(names))==len(names),'Duplicate catalog member')
    need(set(names)=={p.relative_to(path).as_posix() for p in path.rglob('*') if p.is_file() and p.name!='catalog.json'},'Catalog scope differs')
    for row in members:need(sha(path/row['path'])==row['sha256'],'Catalog SHA differs: '+row['path'])

def verify(packet):
    catalog(packet);result=read(packet/'result.json');need(result['status']=='passed' and result['production_runtime_changed'] and result['tc_or_database_executed'] is False,'Native result scope differs')
    audit=read(packet/'audit/inputs.json')
    need(sha(Path(__file__))==sha(packet/'audit/validate_http_xid.py')==audit['verifier_sha256'],'Current audit implementation differs')
    need(sha(packet/'audit/original-build-pom.xml')==audit['original_build_bom_sha256'] and b'<spring-framework-bom.version>5.3.39</spring-framework-bom.version>' in (packet/'audit/original-build-pom.xml').read_bytes(),'Original Spring BOM differs')
    for name,digest in audit['extra_workspace_inputs'].items():need(sha(ROOT/name)==sha(packet/'audit/source'/name)==digest,'Extra workspace snapshot differs')
    for name,digest in read(packet/'source-inputs.json').items():
        need(sha(ROOT/name)==sha(packet/'source'/name)==digest,'Current/snapshot source differs: '+name)
    need(b'E0432' in (packet/'tdd-red.log').read_bytes() and b'unresolved imports' in (packet/'tdd-red.log').read_bytes(),'Missing API TDD red evidence')
    commands=read(packet/'commands.json');need(all(c['exit_code']==0 for c in commands),'Gate command failed')
    labels={c['label']:c for c in commands};need(len(labels)==len(commands),'Duplicate command label')
    need((packet/'java-pin.stdout').read_text().strip()==result['original_java_pin']=='cba73e180fd8896a99df6415b859d275122feaa7','Original Java pin differs')
    for name,row in read(packet/'oracle-inputs.json').items():
        need(sha(packet/row['snapshot'])==row['sha256'],'Pinned interceptor snapshot changed')
        label=Path(row['snapshot']).name.removesuffix('.stdout')
        need(labels[label]['argv'][-1]==result['original_java_pin']+':'+name,'Oracle source command provenance differs')
    for row in read(packet/'dependencies.json'):need(sha(Path(row['path']))==row['sha256'],'Executed dependency differs')
    expected=['127.0.0.1:8091:9007199254740993','Opaque%3AIdentity:CaseSensitive',None,'final:identity']
    need([r['version'] for r in result['native']]==['1.99','1.85'],'Native toolchain scope differs')
    for case in result['native']:
        version=case['version'];folder=packet/version;events=read(folder/'java-events.json')
        need(case['cases']==len(events)==4 and case['java_pid']>0,'Actual HTTP scope differs')
        need(sha(Path(case['binary']))==case['binary_sha256'],'Executed Rust binary changed')
        need(labels[version+'-native']['argv'][0]==case['binary'],'Executed binary path differs')
        need(b'HTTP_XID_NATIVE_PASS cases=4' in (packet/(version+'-native.stdout')).read_bytes(),'Native Rust assertion did not finish')
        for index,(event,xid) in enumerate(zip(events,expected)):
            need(event['pid']==case['java_pid'] and event['before'] is None and event['after'] is None and event['incoming']==event['bound']==xid and event['callback']=='rust:'+(xid or '-') and 'error' not in event and 'cleanup_error' not in event,'Java binding/cleanup differs')
            for writer in ['rust','java']:
                raw=(folder/(str(index)+'-'+writer+'-request.http')).read_bytes();head=raw.split(b'\r\n\r\n',1)[0].split(b'\r\n')
                need(head[0].startswith(b'GET ') and b' HTTP/1.1' in head[0],'Not an actual HTTP request transcript')
                values=[line.split(b':',1)[1].removeprefix(b' ') for line in head[1:] if line.split(b':',1)[0].lower()==b'tx_xid']
                need(values==([] if xid is None else [xid.encode()]),'HTTP identity changed, duplicated or stale')
                need(b'stale-must-disappear' not in raw,'Stale identity was transmitted')
            response=(folder/(str(index)+'-java-response.http')).read_bytes();need(response.startswith(b'HTTP/1.1 200 OK\r\n'),'Native Java request failed')
            need(response.split(b'\r\n\r\n',1)[1]==('java:'+(xid or '-')+'\nrust:'+(xid or '-')).encode(),'Actual roundtrip value differs')
        load=(folder/'java-class-load.log').read_text(encoding='utf-8').splitlines()
        for symbol,origin in [('org.apache.seata.integration.http.TransactionPropagationInterceptor',case['classes']),('org.apache.seata.integration.http.XidResource',case['classes']),('org.apache.seata.core.context.RootContext','seata-core-2.8.0-SNAPSHOT.jar')]:
            need(any(' '+symbol+' source: ' in line and origin.replace('\\','/') in line.replace('file:/D:','D:') for line in load),'Original HTTP class origin differs')
        for path in (packet/'classes').rglob('*.class'):need(sha(path)==sha(Path(case['classes'])/path.relative_to(packet/'classes')),'Executed Java class differs')
        raw=(packet/(version+'-workspace.stdout')).read_bytes();counts=re.findall(rb'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;',raw);totals=[sum(int(r[i]) for r in counts) for i in range(3)]
        need(totals==result['workspace'][version]==[927,0,432] and b'test result: FAILED' not in raw,'Workspace result differs')
        for label in ['tm-clippy','tm-default','workspace']:need(version+'-'+label in labels,'Missing toolchain regression')
    mutants=packet/'mutants';catalog(mutants);mutation=read(mutants/'result.json')
    need(mutation['status']=='passed' and mutation['production_root_modified'] is False and len(mutation['actual_product_mutants'])==6,'Actual product mutant scope differs')
    for name,digest in read(mutants/'extra-workspace-inputs.json').items():need(sha(ROOT/name)==digest,'Extra workspace input differs')
    driver=read(mutants/'driver-input.json');need(sha(ROOT/driver['path'])==sha(mutants/'http_xid_mutants.py')==driver['sha256'],'Mutation driver differs')
    rows=read(mutants/'commands.json');by_label={c['label']:c for c in rows}
    need(len(rows)==len(by_label)==10,'Mutation execution scope differs')
    for item in mutation['actual_product_mutants']:
        prefix=item['version']+'-'+item['mutation'];raw=(mutants/(prefix+'.stdout')).read_bytes();err=(mutants/(prefix+'.stderr')).read_bytes()
        need(by_label[prefix]['exit_code']==item['exit_code']==101 and item['test'] in by_label[prefix]['argv'] and (item['test']+' ... FAILED').encode() in raw and b'test result: FAILED. 0 passed; 1 failed;' in raw and b'could not compile' not in err,'Mutant did not fail target runtime assertion')
        need(sha(mutants/(prefix+'.rs'))==item['source_sha256'],'Executed mutation source differs')
    for version in ['1.99','1.85']:
        for suffix in ['baseline','restored']:
            label=version+'-'+suffix;need(by_label[label]['exit_code']==0 and b'6 passed; 0 failed' in (mutants/(label+'.stdout')).read_bytes(),'Isolated before/after baseline failed')
    print('HTTP_XID_VERIFIED native_roundtrips=8 product_mutants=6 '+sha(packet/'catalog.json'))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);verify(parser.parse_args().packet.resolve())
