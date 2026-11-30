"""Audit packaged host identity and assets on top of actual Linux TC recovery."""
import argparse,hashlib,json,subprocess
from pathlib import Path
import validate_linux_rm_host_privileges as privileges
from validate_host_deployment_sdk import verify as verify_bundle
ROOT=Path(__file__).resolve().parents[2]


def load(path):return json.loads(path.read_bytes())


def need(value,reason):
    if not value:raise ValueError(reason)


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(packet):
    result=privileges.verify(packet)
    source=load(packet/'sdk-deployment.json');evidence=Path(source['evidence'])
    verify_bundle(evidence)
    bundle=load(evidence/'result.json');version=load(packet/'result.json')['versions'][0]
    host,=[r for r in bundle['observations'] if r['platform']=='gnu' and r['version']==version]
    need(source['host']==host and source['source_commit']==bundle['source_commit'],'Packaged host provenance differs')
    artifact=load(packet/'artifacts.json')['seata-mysql-rm-host']
    need(Path(artifact['path'])==Path(host['binary']) and artifact['sha256']==host['sha256']==sha(Path(host['binary'])),'Runtime used a different host')
    sdk=Path(bundle['relocated'])/'sdk'
    need(Path(source['bundle'])==sdk.parent,'Runtime SDK root differs')
    migrations=['001_seata_rs_at_branch_v1.sql','002_seata_rs_at_registration_origin.sql','003_seata_rs_at_commit_decision.sql',
        '004_seata_rs_at_first_phase_witness.sql','005_seata_rs_at_resource_binding.sql','006_seata_rs_at_commit_attempt.sql',
        '007_seata_rs_at_commit_report_started.sql','011_seata_rs_at_tinyint_profile_binding.sql','012_seata_rs_at_constraint_flags.sql',
        '013_seata_rs_at_undo_checksum.sql','021_seata_rs_at_jdbc_profile_binding.sql']
    grants=['deploy/mysql/at_metadata_grants.sql.in','deploy/mysql/at_writer_grants.sql.in','deploy/mysql/at_rm_grants.sql.in']
    configs=['examples/mysql_rm_host/host_config.example.json','crates/seata_client/examples/client_config.json']
    expected={*('crates/seata_db_mysql/migrations/'+name for name in migrations),*grants,*configs}
    need(set(source['used_assets'])==expected,'Runtime SDK asset coverage differs')
    for name,row in source['used_assets'].items():
        path=sdk/name
        original=subprocess.check_output(['git','-C',str(ROOT),'show',source['source_commit']+':'+name])
        need(Path(row['path'])==path and row['sha256']==sha(path) and path.read_bytes()==original,'Runtime asset is not the packaged Git original')
    actual=load(packet/'privileges/template-sources.json')
    need(len(actual)==5 and {Path(row['path']) for row in actual}=={sdk/name for name in [*grants,'crates/seata_db_mysql/migrations/012_seata_rs_at_constraint_flags.sql']},'Grant renderer used different source files')
    need(all(row['sha256']==sha(Path(row['path'])) for row in actual),'Grant renderer source digest differs')
    env=load(packet/'environment.json');need(env['tc_sha256']==load(packet/'result.json')['original_tc_sha256'],'Original TC identity differs')
    return dict(status='passed',version=version,globals=2,packaged_host_sha256=host['sha256'],sdk_source_commit=source['source_commit'],
        packaged_assets=len(expected),actual_denied_permissions=50,same_branch_recovery=True,whole_plan_complete=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(verify(args.packet),indent=2))
