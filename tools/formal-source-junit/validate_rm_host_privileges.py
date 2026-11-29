"""Independent exact grant, account, denial and original-branch recovery verification."""
import argparse
import json
from pathlib import Path
import re
from java_writer_jdbc_profile_tc import ROOT, need, sha
from validate_rm_host_recovery import verify as recovery


def grants(lines):
    scopes = {}
    for line in lines:
        need('WITH GRANT OPTION' not in line and not line.startswith('REVOKE '), 'Runtime grants include delegation or partial revocation')
        match = re.fullmatch(r'GRANT (.+) ON (.+) TO .+', line)
        need(match is not None, 'Unexpected role or unparsed grant')
        permissions, scope = match.groups(); current = scopes.setdefault(scope, set())
        for token in re.split(r',\s*(?![^()]*\))', permissions):
            column = re.fullmatch(r'UPDATE \(([^)]+)\)', token)
            if column:
                current |= {'UPDATE:' + name.strip().strip('`') for name in column[1].split(',')}
            else: current.add(token)
    return scopes


def expected(user):
    binding = '`admission`.`seata_rs_at_resource_binding`'; branch = '`admission`.`seata_rs_at_branch_v1`'
    procedure = 'PROCEDURE `admission`.`seata_rs_at_constraint_flags_v1`'
    if user == 'host_metadata':
        return {'*.*': {'REFERENCES'}, '`admission`.*': {'TRIGGER'}, procedure: {'EXECUTE'}}
    result = {'*.*': {'USAGE'}, '`admission`.`rm_host_records`': {'SELECT','INSERT','UPDATE','DELETE'},
        binding: {'SELECT'}, '`admission`.`undo_log`': {'SELECT','INSERT','DELETE'},
        branch: {'SELECT','INSERT',*('UPDATE:' + c for c in ['phase','terminal','commit_authorized','commit_terminal','modified_at'])},
        procedure: {'EXECUTE'}, 'PROCEDURE `admission`.`host_tls_observe`': {'EXECUTE'}}
    if user == 'host_tls_writer':
        result['`admission`.*'] = {'CREATE TEMPORARY TABLES'}
        result[branch] |= {'UPDATE:first_phase_committed','UPDATE:undo_sha256'}
        result['`admission`.`seata_rs_at_commit_attempt`'] = {'SELECT','INSERT','UPDATE:report_started','UPDATE:modified_at'}
    return result


def verify(out, full=True):
    recovery(out, full)
    result = json.loads((out/'result.json').read_bytes())
    need(result.get('least_privilege') is True and result['database_tls'] is True, 'Separated privilege profile missing')
    frozen = json.loads((out/'source-inputs.json').read_bytes())
    for name, digest in frozen.items(): need(sha(out/'source'/name) == digest == sha(ROOT/name), 'Executed permission/runtime source differs')
    for name in ['at_writer_grants.sql.in','at_rm_grants.sql.in','at_metadata_grants.sql.in']:
        need('deploy/mysql/'+name in frozen, 'Deployment template was not frozen')
    for user in ['host_tls_writer','host_tls_one','host_tls_two','host_metadata']:
        rows=(out/('least-grants-'+user+'.stdout')).read_text(encoding='utf-8').splitlines()
        need(grants(rows) == expected(user), 'Actual exact deployment grants differ: '+user)
        if user == 'host_metadata': continue
        probes=json.loads((out/'privileges'/(user+'-probes.json')).read_bytes())
        expected_names=['identity','permanent_create','permanent_alter','permanent_drop','account_create','grant','global_setting','system_accounts','raw_fk_dictionary','binding_update','undo_rewrite','history_delete','history_identity','attempt_delete','routine_replace']
        if user != 'host_tls_writer': expected_names += ['checksum_rewrite','witness_rewrite','attempt_read','temporary_create']
        need([p['name'] for p in probes] == expected_names, 'Runtime denial coverage differs')
        need(probes[0]['exit_code'] == 0 and probes[0]['stdout'].splitlines()==[user+'@%\tTLSv1.3','1'], 'Runtime authenticated connection/binding differs')
        need(all(p['exit_code'] != 0 and re.search(r'ERROR (1044|1142|1143|1227|1370)\b',p['stderr']) for p in probes[1:]), 'Runtime forbidden command succeeded or failed for unrelated reason')
    need((out/'least-account-facts.stdout').read_text().splitlines()==['host_metadata\t%\t\tY','host_tls_one\t%\tX509\tN','host_tls_two\t%\tX509\tN','host_tls_writer\t%\tX509\tN'], 'Actual account TLS/locked-login facts differ')
    definition=(out/'privileges/metadata-procedure.sql').read_text(encoding='utf-8')
    need("CREATE DEFINER='host_metadata'@'%' PROCEDURE seata_rs_at_constraint_flags_v1" in definition and 'READS SQL DATA' in definition and 'SQL SECURITY DEFINER' in definition, 'Constraint procedure deployment differs')
    for v in result['versions']:
        for d in result['directions']:
            label=v+'-'+d;folder=out/label;phase=json.loads((folder/'phase-held.json').read_bytes())
            value=json.loads((folder/'producer-privileges.json').read_bytes())
            need(value == dict(affected=[1,1,1],read_own_rows=[dict(id=1,v=10),dict(id=2,v=21)],independent_before_rollback=[1,10],final_rows=[1,10],hidden_trigger_rejected=True,trigger_effects=0,cross_schema_inbound_fk_rejected=True,child_rows_preserved=1), 'Restricted original CRUD/hidden metadata checks differ')
            sessions=(out/(label+'-writer-mysql-sessions.stdout')).read_text().splitlines()
            need(sessions and all(line.split('\t')[1:3]==['host_tls_writer','TLSv1.3'] for line in sessions), 'Actual producer account/TLS sessions missing')
            denied=json.loads((folder/'permission-denied.json').read_bytes());host=json.loads((folder/'host-two-command.json').read_bytes())
            need(denied['pid']==host['pid'] and denied['ready']==('not ready\n' if result.get('access_health') else 'ready\n') and denied['live']=='live\n' and denied['business_value']==11 and denied['original_undo_preserved'] is True
                and denied['control'][1:4]==['0','0','1'] and denied['control'][4].lower()==phase['checksum'] and denied['errors']
                and all(e[:4]==[1142,'42000',0,'host_tls_two'] and isinstance(e[4],int) for e in denied['errors']), 'Real revoked callback atomicity/Pending differs')
            normal=grants((out/'least-grants-host_tls_two.stdout').read_text().splitlines())
            if result.get('access_health'):
                normal['`admission`.`access_health_records`']={'SELECT','INSERT','DELETE','UPDATE:v'}
                settings=json.loads((folder/'host-one-host.json').read_bytes())
                need(settings['at_permissions']==dict(business_tables=['rm_host_records','access_health_records'],check_timeout_ms=2000),'Permission manifest differs')
                checks=json.loads((folder/'access-health.json').read_bytes());first=json.loads((folder/'host-one-command.json').read_bytes())
                need([c['name'] for c in checks]==['undo_delete','second_table_update','terminal_update','metadata_execute','second_table_select','current_trigger','current_inbound_fk'],'HTTP access matrix incomplete')
                need(all(c['denied']==dict(pid=first['pid'],status=503,body='not ready\n') and c['restored']==dict(pid=first['pid'],status=200,body='ready\n') for c in checks),'Same-PID actual readiness matrix differs')
                need((out/(label+'-access-before.stdout')).read_bytes()==(out/(label+'-access-after.stdout')).read_bytes(),'Access probes changed data/sequence/controls')
                progress=json.loads((folder/'permission-callback-progress.json').read_bytes())
                need(progress['after']>progress['before'] and progress['original_bytes_restored'] and progress['missing_permission']=='undo_log DELETE','Actual restored-byte callback failure progress missing')
                restored_health=json.loads((folder/'permission-readiness-restored.json').read_bytes())
                need(restored_health==dict(pid=host['pid'],status=200,body='ready\n'),'Original host did not regain readiness')
            revoked=grants((out/(label+'-permission-revoked-grants.stdout')).read_text().splitlines())
            restored=grants((out/(label+'-permission-restored-grants.stdout')).read_text().splitlines())
            expected_revoked={scope:set(values) for scope,values in normal.items()};expected_revoked['`admission`.`undo_log`'].remove('DELETE')
            need(revoked==expected_revoked and restored==normal, 'Actual revoke/restore changed more than original Undo DELETE')
            undo=(out/(label+'-permission-undo.stdout')).read_text().strip()
            need(bytes.fromhex(undo)==(folder/'original.undo.json').read_bytes() and (out/(label+'-permission-business.stdout')).read_bytes().strip()==b'11', 'Independent denied callback snapshot differs')
    print('HOST_PRIVILEGES_VERIFIED globals='+str(result['globals'])+' '+sha(out/'catalog.json'))


if __name__ == '__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--evidence',type=Path,required=True);parser.add_argument('--partial',action='store_true')
    args=parser.parse_args();verify(args.evidence.resolve(),not args.partial)
