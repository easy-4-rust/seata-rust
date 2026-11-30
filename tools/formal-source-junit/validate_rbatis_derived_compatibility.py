"""Independent audit of native pagination overlap and compiled source controls."""
import argparse,hashlib,json,re,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]


def verify(packet,source_current=True):
    def load(path):return json.loads(path.read_bytes())
    def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
    def need(condition,reason):
        if not condition:raise ValueError(reason)
    def mount_path(value):
        value=str(value).replace('\\','/').lower()
        if re.match(r'^[a-z]:/',value):return '/'+value[0]+value[2:]
        for prefix in ['/run/desktop/mnt/host','/host_mnt']:
            if value.startswith(prefix+'/'):return value[len(prefix):]
        return value
    catalog=load(packet/'catalog.json');need(set(catalog)=={p.relative_to(packet).as_posix() for p in packet.rglob('*') if p.is_file() and p.name!='catalog.json'},'Sequence catalog coverage differs')
    for name,digest in catalog.items():need(not Path(name).is_absolute() and '..' not in Path(name).parts and sha(packet/name)==digest,'Sequence member differs')
    frozen=load(packet/'source-inputs.json')
    with zipfile.ZipFile(packet/'source-inputs.zip') as archive:
        need(len(archive.namelist())==len(set(archive.namelist())) and set(archive.namelist())==set(frozen),'Sequence source ZIP coverage differs')
        for name,digest in frozen.items():
            need(hashlib.sha256(archive.read(name)).hexdigest()==digest and (not source_current or sha(ROOT/name)==digest),'Sequence source differs')
        need((not source_current or (ROOT/'tools/formal-source-junit/rbatis_derived_compatibility.py').read_bytes()==(packet/'executed-runner.py').read_bytes()),'Executed sequence runner differs')
    result=load(packet/'result.json');need(result['status']=='passed' and result['compiled_source_controls_rejected']==8 and result['windows_root_tests']==result['windows_isolated_baseline_tests']==result['gnu_tests']==10 and result['original_tc_transactions_executed']==0 and result['root_source_unchanged'],'Sequence result scope differs')
    commands=load(packet/'commands.json');by_label={c['label']:c for c in commands};need(len(commands)==len(by_label),'Repeated sequence command labels')
    token=Path(result['mysql_data_retained']).parent.name.removeprefix('seata-page-sequence-')
    need(re.fullmatch(r'\d{8}_\d{6}_[0-9a-f]{8}',token) is not None,'Sequence run identity differs')
    original_packet=Path(by_label['create-mysql']['cwd'])/'docs/phase-2/evidence/rbatis-derived-pagination'/('compatibility_'+token)
    rows=load(packet/'observations.json');need(len(rows)==26 and len({r['label'] for r in rows})==26,'Sequence case coverage differs')
    controls=['reuse_sequence','revive_rejected','skip_bounds','allow_extra_interceptor']
    rejected={version+'-'+control for version in ['1.99.0','1.85.0'] for control in controls}
    need({r['label'] for r in rows if r['rejected']}==rejected,'Compiled sequence control matrix differs')
    need(all(c['exit_code']==(101 if c['label'] in rejected else 0) for c in commands),'Unexpected sequence command failure')
    root_passed=isolated_passed=gnu_passed=0
    def witnesses(label,linux):
        folder=packet/(label+'-witness');overlap=load(folder/'overlap.json');markers=load(folder/'markers.json')
        need(overlap['mysql_waiters']>=1 and overlap['physical_rows']==2 and all(overlap[k] is True for k in ['second_rejected_before_unlock','first_rejected_after_unlock','sequence_stays_rejected','original_transaction_usable']),'Real overlap/transaction proof differs')
        need(overlap['executor_id']>0 and overlap['pid']==markers['pid'] and (overlap['pid']==1 if linux else overlap['pid']>1),'Native sequence process differs')
        need(markers['rejected']==['wrong_request','both_markers','deep_unpolled'] and markers['deep_unpolled_depth']==40000 and markers['original_transactions_rolled_back']==3,'Marker/deep-value proof differs')
    def html_witness(label,linux):
        need(int((packet/(label+'-derived-independent-rows.stdout')).read_bytes().strip())==4,'Independent derived physical rows differ')
        report=load(packet/(label+'-witness')/'html-pages.json')
        need(report['pid']==1 if linux else report['pid']>1,'HTML native process differs')
        need(report['executor_id']>0 and report['literal_predicate_total']==1 and report['count_column_rejected'] is True and report['external_committed_rows']==4,'HTML literal/count/original scope differs')
        scenarios=[(3,1,True,3,[dict(id=3,note=None)]),(2,0,True,3,[dict(id=2,note='中文?')]),(4,1,True,3,[]),(1,100,True,0,[]),(1,1,False,0,[dict(id=1,note='literal from order by ? limit ?,?')])]
        expected=[dict(mode=mode,page_no=page,minimum=minimum,do_count=count,total=total,rows=rows) for page,minimum,count,total,rows in scenarios for mode in ['auto_html','manual_html','manual_python']]
        need(report['cases']==expected,'HTML/template parameter order/RR/page cases differ')
        derived=load(packet/(label+'-witness')/'derived-pages.json')
        need(derived['pid']==report['pid'] and derived['executor_id']>0 and derived['external_committed_rows']==4,'Derived scope/native process differs')
        scenarios=[(3,1,True,1,[dict(id=3,note=None)]),(2,1,True,1,[dict(id=2,note='中文?')]),(4,1,True,0,[]),(1,100,True,0,[]),(3,1,False,0,[dict(id=3,note=None)])]
        expected=[dict(page_no=page,minimum=minimum,do_count=count,total=total,rows=rows) for page,minimum,count,total,rows in scenarios]
        need(derived['cases']==expected,'Derived inner window/bind order/RR differs')

    for row in rows:
        label=row['label'];binary=Path(row['binary']);need(sha(binary)==row['sha256'],'Retained native binary differs')
        need(int((packet/(label+'-independent-rows.stdout')).read_bytes().strip())==row['physical_rows'],'Independent MySQL rows differ')
        schema=by_label[label+'-schema'];need(schema['argv'][-1]=='CREATE DATABASE '+row['schema'],'Native test schema differs')
        if row['platform']=='Windows':
            need(binary.read_bytes().startswith(b'MZ') and by_label[label]['argv'][0]==str(binary),'Native Windows artifact differs')
            output=(packet/(label+'.stdout')).read_bytes();errors=(packet/(label+'.stderr')).read_bytes()
            if row['rejected']:
                need(b'test result: FAILED. 0 passed; 1 failed;' in output and b'panicked at' in output+errors,'Control was not rejected by a runtime assertion')
                if label.endswith('revive_rejected'):need(b'completed count revived a rejected pagination sequence' in output+errors,'Revival control did not reach the target assertion')
                else:need(b'assertion failed' in output+errors,'Control did not fail the target test')
                version,control=label.split('-',1);need((packet/(label+'.rs')).is_file(),'Faulty source absent')
                build=by_label[label+'-build'];need(build['argv'][:2]==['cargo','+'+version] and build['exit_code']==0,'Faulty native source was not compiled')
                target='live_page_sequence' if control=='revive_rejected' else 'live_native_pagination'
                baseline,=[r for r in rows if r['label']==version+'-isolated-'+target]
                need(row['sha256']!=baseline['sha256'],'Control reused the baseline artifact')
            else:
                need(('test result: ok. '+str(row['passed_tests'])+' passed; 0 failed;').encode() in output,'Native Windows tests did not pass')
                if '-isolated-' in label:isolated_passed+=row['passed_tests']
                else:root_passed+=row['passed_tests']
                if row['passed_tests']==2 and ('sequence' in label or 'live_page_sequence' in label):witnesses(label,False)
        else:
            need(row['platform']=='GNU/Linux' and binary.read_bytes().startswith(b'\x7fELF\x02\x01'),'Native GNU artifact differs')
            markers={value.decode() for value in re.findall(rb'rustc version[^\x00\n]*',binary.read_bytes())}
            need(markers=={row['compiler_marker']},'Actual GNU compiler marker differs')
            need(row['compiler_marker'].startswith('rustc version '+row['Rust']+' '),'Native GNU compiler differs')
            initial=load(packet/(label+'-initial.stdout'))[0];stopped=load(packet/(label+'-stopped.stdout'))[0]
            need(initial['Id']==stopped['Id']==row['container_id'] and initial['Image']=='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b','GNU container identity differs')
            mysql_id=(packet/'create-mysql.stdout').read_text().strip()
            need(initial['HostConfig']['NetworkMode']=='container:'+mysql_id and initial['HostConfig']['ReadonlyRootfs'] and initial['Config']['Entrypoint']==['/b/test-native'],'GNU execution/network boundary differs')
            need(initial['Config']['Cmd']==['--ignored','--nocapture'],'GNU native arguments differ')
            binaries=[m for m in initial['Mounts'] if m['Destination']=='/b']
            witness=[m for m in initial['Mounts'] if m['Destination']=='/w']
            need(len(binaries)==len(witness)==1 and not binaries[0]['RW'] and witness[0]['RW']
                 and mount_path(binaries[0]['Source'])==mount_path(binary.parent)
                 and mount_path(witness[0]['Source'])==mount_path(original_packet/(label+'-witness')),'GNU binary/witness mounts differ')
            need('SEATA_MYSQL_PORT=3306' in initial['Config']['Env'] and 'SEATA_MYSQL_DATABASE='+row['schema'] in initial['Config']['Env'],'GNU database target differs')
            need(stopped['State']['ExitCode']==0 and not stopped['State']['OOMKilled'] and (packet/(label+'-wait.stdout')).read_bytes().strip()==b'0','GNU native process failed')
            output=(packet/(label+'-logs.stdout')).read_bytes();need(('test result: ok. '+str(row['passed_tests'])+' passed; 0 failed;').encode() in output,'GNU original tests did not pass')
            need(by_label['remove-'+row['container_id']]['exit_code']==0,'GNU container cleanup missing')
            gnu_passed+=row['passed_tests']
            if row['passed_tests']==2 and 'live_page_sequence' in label:witnesses(label,True)
    for row in rows:
        if not row['rejected'] and (row['label'].endswith('-html') or 'live_html_pagination' in row['label']):html_witness(row['label'],row['platform']=='GNU/Linux')
    need(root_passed==isolated_passed==gnu_passed==10,'Native baseline test totals differ')
    need(by_label['stop-mysql']['exit_code']==by_label['remove-mysql']['exit_code']==0,'Owned MySQL cleanup missing')
    print('RBATIS_PAGE_SEQUENCE_VERIFIED Windows=10 isolated=10 GNU=10 rejected=8 '+sha(packet/'catalog.json'))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('--historical',action='store_true');args=parser.parse_args();verify(args.packet.resolve(),not args.historical)
