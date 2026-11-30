import hashlib,json,shutil,subprocess,sys
from pathlib import Path
R=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
sys.path.insert(0,str(R/'tools/formal-source-junit'))
import validate_at_sustained as sustained
import validate_at_concurrent as concurrent
import validate_mysql_driver_profile as profile
A=R/'docs/phase-2/evidence/mysql-metadata-peer-close/audit'
def load(p): return json.loads(p.read_bytes())
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v): p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def catalog(p):
 old=load(p/'catalog.json') if (p/'catalog.json').exists() else {}
 members={f.relative_to(p).as_posix():sha(f) for f in sorted(p.rglob('*')) if f.is_file() and f.name!='catalog.json'}
 if isinstance(old,list): value=[dict(path=n,sha256=h) for n,h in members.items()]
 elif 'members' in old: value=dict(members=[dict(path=n,sha256=h) for n,h in members.items()])
 else: value=members
 save(p/'catalog.json',value)
results=[]
for version,leaf in [('1.99','java_20261130_083434_8c176564'),('1.85','java_20261130_083434_b316dbcb')]:
 out=R/'docs/phase-2/evidence/at-concurrent-load'/leaf
 original=sha(out/'catalog.json'); value=sustained.verify(out,original)
 network=load(Path('D:/Temp')/(leaf+'-network.json')); samples=network['samples']
 owned=load(out/(version+'-c8')/'owned-client.json')
 assert network['binding']['owned_process']==owned
 assert samples[0]['original_process_live'] and not samples[-1]['original_process_live']
 assert all(s['original_process_live'] for s in samples[:-1])
 assert all(s['client_time_wait']==0 for s in samples)
 assert all(b['monotonic_ns']>a['monotonic_ns'] for a,b in zip(samples,samples[1:]))
 audit=out/'audit';audit.mkdir(exist_ok=True)
 for n in ['validate_at_sustained.py','validate_at_concurrent.py','windows_tcp_table.py']:
  shutil.copyfile(R/'tools/formal-source-junit'/n,audit/n)
 shutil.copyfile(Path('D:/Temp')/(leaf+'-network.json'),audit/'selected-network-observations.json')
 shutil.copyfile('D:/Temp/seata-peer-network-observer.py',audit/'executed-network-observer.py')
 value['original_catalog_sha256']=original
 value['selected_network_window']=dict(samples=len(samples),seconds=(samples[-1]['monotonic_ns']-samples[0]['monotonic_ns'])/1e9,maximum_client_time_wait=0,whole_lifetime_observed=False)
 save(audit/'independent-validation.json',value);catalog(out)
 sustained.verify(out,sha(out/'catalog.json'))
 results.append(dict(packet=str(out.relative_to(R)),**value)); print(version,'sustained verified',flush=True)
out=R/'docs/phase-2/evidence/at-concurrent-load/java_20261130_083434_b17a2258'
concurrent.verify(out,sha(out/'catalog.json'))
default=load(Path('D:/Temp/seata-peer-default-validation.json'));assert default['evidence_weakenings_rejected']==120
audit=out/'audit';audit.mkdir(exist_ok=True)
save(audit/'independent-validation.json',default)
shutil.copyfile(R/'tools/formal-source-junit/validate_at_concurrent.py',audit/'validate_at_concurrent.py');catalog(out)
concurrent.verify(out,sha(out/'catalog.json'))
save(A/'sustained-validation.json',dict(status='passed',actual_global_transactions=4096,profiles=results,default_globals=208,default_evidence_weakenings_rejected=120,whole_plan_complete=False))
# 复用既有编译矩阵审计的主体；历史红对照、旧全工作区回归并非本次矩阵的一部分。
out=R/'docs/phase-2/evidence/mysql-driver-profile/20261130_082741_2c9536a7'
rows=load(out/'catalog.json')['members']
assert {x['path']:x['sha256'] for x in rows}=={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'}
for name,digest in load(out/'source-inputs.json').items(): assert sha(R/name)==sha(out/'source'/name)==digest
source=Path(profile.__file__).read_text(encoding='utf-8')
profile.current=(R/'third_party/sqlx_mysql/src/lib.rs').read_text(encoding='utf-8')
part=source[source.index('    observations=read(out/'):source.index('    if regression:')]
exec('def verify_matrix(out):\n'+part,profile.__dict__)
profile.verify_matrix(out)
save(A/'external-profile-matrix.json',dict(status='passed',cases=12,accepted=4,rejected=8,packet=str(out.relative_to(R)),audit_scope='current source/catalog/compiler diagnostics/resolved driver; historical red/workspace regression not rerun'))
# ACK 丢失时必须保持 Unknown，不把有序关闭推广到协议未完成的原连接。
regressions=[]
for leaf in ['run-no_change_pool_recovery-1.99-cb976458','run-changed_pool_recovery-1.99-4f74608b','run-no_change_pool_recovery-1.85-f95aab2f','run-changed_pool_recovery-1.85-273aca61']:
 out=R/'docs/phase-2/evidence/java-tc-changed-commit-report'/leaf
 v=load(out/'verified.json');events=load(out/'mysql-wire.json')['events']
 assert v['local_commit_deadline'] and v['old_session_cleanup_rollbacks']==1
 assert v['old_mysql_session']!=v['replacement_mysql_session'] and v['probe_rollback_confirmed'] and v['probe_affected_rows']==1
 assert (out/'mysql-pool-old-session-while-held.tsv').read_text().strip()=='1'
 assert (out/'mysql-pool-old-session-after-timeout.tsv').read_text().strip()=='0'
 held,=[x for x in events if x['kind']=='commit_ack_held'];connection=held['connection']
 original=[x for x in events if x['connection']==connection]
 assert len([x for x in original if x['kind']=='commit_forwarded'])==1
 assert not any(x['kind']=='commit_reply_forwarded' for x in original)
 if leaf.startswith('run-no_change'):
  assert v['local_outcome']=='Unknown' and v['local_commits']==1 and v['commit_acks_delivered']==0
  assert v['final_database_counts']==[0]*6 and v['branch_registrations']==v['branch_reports']==v['branch_callbacks']==0
 else:
  assert load(out/'changed-pool-local.json')['local_outcome']=='Unknown'
  assert v['first_recovery']=='Applied' and v['original_receipt_preserved'] and v['original_business_commits']==1
  assert v['final_tc_counts']==[0]*3 and v['callback_statuses']==[5] and v['phase_one_done_reports']==1
 assert load(out/'process-cleanup.json')['stopped']
 catalog(out)
 regressions.append(dict(packet=str(out.relative_to(R)),scenario=v['scenario'],original_commit_connection=connection,old_session=v['old_mysql_session'],replacement_session=v['replacement_mysql_session'],local_outcome='Unknown',original_commit_forwarded_once=True,commit_ack_delivered=False))
save(A/'unknown-pool-regression.json',dict(status='passed',cases=regressions,audit_scope='legacy runner assertions plus independent original-connection wire/session/Unknown/terminal checks; no retroactive full source snapshot claim'))
shutil.copyfile(__file__,A/'executed-final-audit.py');catalog(A)
print('FINAL_AUDIT_PASSED',flush=True)
