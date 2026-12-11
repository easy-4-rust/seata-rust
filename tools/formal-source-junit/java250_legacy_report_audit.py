"""Verify original Java default-AT source and the two pre-fix rejected TCC reports."""
import hashlib,json,tarfile,zipfile
from pathlib import Path
from tc_legacy_report_audit import E,historical
from java250_rust_tc_tm import ARCHIVE
from java250_rm_wire_verify import frame,rows

def load(p):return json.loads(p.read_bytes())
def main():
    proof=E/'java250-legacy-report-source-20261211_144156_24c43278';record=load(proof/'source-proof.json')
    assert hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()==record['archive_sha256'] and len(record['files'])==6
    with tarfile.open(ARCHIVE,'r:gz') as archive,zipfile.ZipFile(proof/'original-sources.zip') as z:
        for r in record['files']:
            raw=z.read(r['path']);assert raw==archive.extractfile('apache-seata-2.5.0-incubating-src/'+r['path']).read() and hashlib.sha256(raw).hexdigest()==r['sha256']
        manager=z.read('rm/src/main/java/org/apache/seata/rm/AbstractResourceManager.java').decode()
        report=manager.split('void branchReport(',1)[1].split('public ',1)[0]
        assert 'new BranchReportRequest()' in report and 'request.setBranchType' not in report and 'request.setResourceId' not in report
        assert 'BranchType.AT' in z.read('core/src/main/java/org/apache/seata/core/protocol/transaction/BranchReportRequest.java').decode()
    results=[]
    for name in ['java250-tcc-interop-20261211_143048_f4bc2a89','java250-tcc-interop-20261211_143148_237b4704']:
        out=E/name;historical(out);reports=[]
        for p in (out/'actor/wire').glob('*-client-*.bin'):
            v=frame(p)
            if v.get('kind')==59:reports.extend(r for r in v['children'] if r['kind']==13)
        report,=reports;assert report['branch_type']==0 and report['resource']=='' and json.loads(report['application_data'])['actionContext']['receipt']=='原始JavaTCC回执'
        failed=[]
        for p in (out/'actor/wire').glob('*-server-*.bin'):
            raw=p.read_bytes()
            if raw[16:18]!=b'\x00<':continue
            body=raw[18:];assert len(body)==4+int.from_bytes(body[:4],'big')
            if body[6:8]!=b'\x00\x0e':continue
            assert body[4:6]==b'\x00\x01' and body[8]==0
            n=int.from_bytes(body[9:11],'big');assert body[11:11+n]==b'TC request rejected' and body[11+n:]==b'\x0c';failed.append(p.name)
        assert len(failed)==1
        b,=rows(out/'failure-branches.stdout');stored=json.loads(bytes.fromhex(b[2]));assert stored['branch_type']==1 and 'receipt' not in json.loads(stored['application_data'])['actionContext']
        assert stored['branch_id']==report['branch_id'] and stored['xid']==report['xid'] and stored['status']==1
        business=rows(out/'failure-business.stdout');assert ['1','93'] in business and any(r[0]=='fence' and r[-1]=='1' for r in business)
        assert not any(r[0]=='action' and r[3]!='try' for r in business)
        c={r['label']:r for r in load(out/'commands.json')};assert c['tc-absence']['exit_code']!=0 and c['mysql-absence']['exit_code']!=0
        assert load(out/'cleanup.json')['removed'] and load(out/'cleanup.json')['tc_removed']
        results.append(dict(path=name,rust_version=load(out/'profile.json')['rust_version'],default_at_report=report,failed_response=failed[0]))
    result=dict(status='ORIGINAL_JAVA_TCC_DEFAULT_AT_REJECTION_VERIFIED',source_files=6,baseline_failures=results,whole_plan_complete=False,auditor_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (proof/'audit.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(result['status'])
if __name__=='__main__':main()
