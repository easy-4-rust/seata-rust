"""Coherently rehashed evidence counterexamples for the exact separated privilege audit."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
from java_writer_jdbc_profile_tc import need, save, sha
from validate_rm_host_privileges import verify


def run(packet, out):
    candidate=Path('D:/codex-builds')/('rm-host-privilege-controls-'+packet.name)
    shutil.copytree(packet,candidate,ignore=lambda directory,names: ['regression'] if Path(directory)==packet else [])
    verify(candidate)
    folder='1.99-rollback/'
    definitions=[
        ('permanent-create','privileges/host_tls_one-probes.json','Runtime forbidden command succeeded'),
        ('extra-checksum-grant','least-grants-host_tls_two.stdout','Actual exact deployment grants differ'),
        ('metadata-login','least-account-facts.stdout','Actual account TLS/locked-login facts differ'),
        ('wrong-pid',folder+'permission-denied.json','Real revoked callback atomicity/Pending differs'),
        ('wrong-account',folder+'permission-denied.json','Real revoked callback atomicity/Pending differs'),
        ('half-compensation',folder+'permission-denied.json','Real revoked callback atomicity/Pending differs'),
        ('missing-restored-delete','1.99-rollback-permission-restored-grants.stdout','Actual revoke/restore changed more'),
        ('hidden-trigger',folder+'producer-privileges.json','Restricted original CRUD/hidden metadata checks differ'),
        ('uncommitted-visible',folder+'producer-privileges.json','Restricted original CRUD/hidden metadata checks differ'),
        ('runtime-process','least-grants-host_tls_one.stdout','Actual exact deployment grants differ'),
        ('socket-owner',folder+'proxy-events.json','Owned TCP origin process differs'),
        ('published-test-key','source/third_party/rbdc/tests/fixtures/test_server_key.pem','Published vendored test key differs'),
    ]
    results=[]
    for name,relative,reason in definitions:
        path=candidate/relative;original=path.read_bytes()
        if relative.endswith('.json'):
            value=json.loads(original)
            if name=='permanent-create':value[1].update(exit_code=0,stderr='')
            elif name=='wrong-pid':value['pid']+=1
            elif name=='wrong-account':value['errors'][0][3]='host_tls_one'
            elif name=='half-compensation':value['business_value']=10
            elif name=='hidden-trigger':value['hidden_trigger_rejected']=False
            elif name=='uncommitted-visible':value['independent_before_rollback']=[2,31]
            elif name=='socket-owner':
                next(row for row in value if row['event']=='connected')['client_pid']+=123456
            altered=(json.dumps(value,indent=2)+'\n').encode()
        else:
            text=original.decode()
            if name=='extra-checksum-grant':text+="GRANT UPDATE (`undo_sha256`) ON `admission`.`seata_rs_at_branch_v1` TO `host_tls_two`@`%`\n"
            elif name=='metadata-login':
                need('host_metadata\t%\t\tY' in text,'Metadata mutation location differs')
                text=text.replace('host_metadata\t%\t\tY','host_metadata\t%\t\tN')
            elif name=='missing-restored-delete':
                need('GRANT SELECT, INSERT, DELETE ON `admission`.`undo_log`' in text,'Undo grant mutation location differs')
                text=text.replace('GRANT SELECT, INSERT, DELETE ON `admission`.`undo_log`','GRANT SELECT, INSERT ON `admission`.`undo_log`')
            elif name=='runtime-process':text+="GRANT PROCESS ON *.* TO `host_tls_one`@`%`\n"
            elif name=='published-test-key':text+='\n# changed published test bytes\n'
            altered=text.encode()
        path.write_bytes(altered)
        save(candidate/'catalog.json',dict(members=[dict(path=p.relative_to(candidate).as_posix(),sha256=sha(p)) for p in sorted(candidate.rglob('*')) if p.is_file() and p.name!='catalog.json']))
        transcript=io.StringIO();error=None
        try:
            with contextlib.redirect_stdout(transcript):verify(candidate)
        except ValueError as caught:error=str(caught)
        need(error is not None and reason in error,'Privilege evidence mutation was accepted or failed for wrong reason: '+name+' '+str(error))
        target=out/'evidence-controls'/name;target.mkdir(parents=True)
        (target/'original.bin').write_bytes(original);(target/'altered.bin').write_bytes(altered)
        (target/'stdout.log').write_text(transcript.getvalue(),encoding='utf-8')
        results.append(dict(name=name,path=relative,original_sha256=hashlib.sha256(original).hexdigest(),altered_sha256=hashlib.sha256(altered).hexdigest(),rejected=True,reason=error,catalog_rehashed=True))
        save(out/'evidence-controls.json',results)
        path.write_bytes(original)
    need(len(results)==12,'Privilege control coverage differs')
    print('HOST_PRIVILEGE_EVIDENCE_CONTROLS_PASS 12',flush=True)
