"""Owned MySQL TLS material, real host refusal cases and independent live session facts."""
import base64
import json
from pathlib import Path
import socket
import ssl
import subprocess
from java_writer_jdbc_profile_tc import ROOT, PASSWORD, need, put, reg, save, sha


def prepare(work,out,env,command):
    material=work/'mysql-tls'
    command('generate-mysql-pki',['cargo','+1.99.0','test','--offline','--locked','--manifest-path',ROOT/'Cargo.toml',
        '-p','seata-transport','--features','tls','--test','tls_transport','export_mysql_host_tls_material','--','--ignored','--exact'],
        extra_env=dict(SEATA_TRANSPORT_TLS_MATERIAL=str(material),CARGO_TARGET_DIR=str(ROOT.parent/'.seata-target-nodebug')))
    for path in material.glob('*.der'):
        if '.key.' in path.name:
            encoded=base64.b64encode(path.read_bytes()).decode()
            pem='-----BEGIN PRIVATE KEY-----\n'+'\n'.join(encoded[i:i+64] for i in range(0,len(encoded),64))+'\n-----END PRIVATE KEY-----\n'
        else:
            pem=ssl.DER_cert_to_PEM_cert(path.read_bytes());put(out/'mysql-certificates'/path.name,path.read_bytes())
        path.with_suffix('.pem').write_text(pem,encoding='ascii')
    save(out/'mysql-tls-material.json',dict(path=str(material),private_keys_only_in_D=True,
        certificates=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted((out/'mysql-certificates').iterdir())]))
    command('mysql-java-truststore',[reg.JAVA.with_name('keytool.exe'),'-importcert','-noprompt','-alias','mysql-host-fixture',
        '-file',material/'ca.pem','-keystore',material/'trust.p12','-storetype','PKCS12','-storepass',PASSWORD])
    return material


def tls_settings(material):
    return dict(mode='verify_identity',ca_pem=str(material/'ca.pem'),
        client_certificate_pem=str(material/'client.pem'),client_private_key_pem=str(material/'client.key.pem'))


def server_args(material):
    return ['--mount','type=bind,source='+material.as_posix()+',target=/seata-tls,readonly']


def server_options():
    return ['--ssl-ca=/seata-tls/ca.pem','--ssl-cert=/seata-tls/server.pem','--ssl-key=/seata-tls/server.key.pem',
        '--require-secure-transport=ON','--tls-version=TLSv1.3']


def jdbc(config,material):
    need('useSSL=false' in config,'Expected explicit original JDBC SSL policy')
    return config.replace('useSSL=false','useSSL=true&sslMode=VERIFY_IDENTITY&trustCertificateKeyStoreType=PKCS12'
        '&trustCertificateKeyStoreUrl='+ (material/'trust.p12').as_uri()+'&trustCertificateKeyStorePassword='+PASSWORD)


def configure(command,sql,out):
    statements=["CREATE TABLE admission.host_tls_sessions(id BIGINT UNSIGNED PRIMARY KEY,account VARCHAR(64),tls VARCHAR(32),cipher VARCHAR(128)) ENGINE=InnoDB",
        "CREATE PROCEDURE admission.host_tls_observe() SQL SECURITY DEFINER INSERT INTO admission.host_tls_sessions SELECT CONNECTION_ID(),SUBSTRING_INDEX(USER(),'@',1),(SELECT VARIABLE_VALUE FROM performance_schema.session_status WHERE VARIABLE_NAME='Ssl_version'),(SELECT VARIABLE_VALUE FROM performance_schema.session_status WHERE VARIABLE_NAME='Ssl_cipher')",
        "SET GLOBAL init_connect='CALL admission.host_tls_observe()'"]
    for user in ['host_tls_one','host_tls_two']:
        statements += ["CREATE USER '"+user+"'@'%' IDENTIFIED BY '"+PASSWORD+"' REQUIRE X509",
            "GRANT ALL PRIVILEGES ON admission.* TO '"+user+"'@'%'", "GRANT PROCESS ON *.* TO '"+user+"'@'%'"]
    command('mysql-host-accounts',sql+[';'.join(statements)])
    facts=command('mysql-tls-policy',sql+["SELECT @@require_secure_transport,@@tls_version; SELECT user,ssl_type FROM mysql.user WHERE user IN ('host_tls_one','host_tls_two') ORDER BY user"]).decode().splitlines()
    need(facts==['1\tTLSv1.3','host_tls_one\tX509','host_tls_two\tX509'],'Actual server TLS/account enforcement differs')
    command('mysql-tls-observer',sql+["SELECT @@init_connect; SHOW CREATE PROCEDURE admission.host_tls_observe"])


def sessions(command,sql,label,user,present=True):
    query=("SELECT id,account,tls,cipher FROM admission.host_tls_sessions WHERE account='"+user+"' ORDER BY id" if present else
        "SELECT PROCESSLIST_ID,PROCESSLIST_USER FROM performance_schema.threads WHERE PROCESSLIST_USER='"+user+"' ORDER BY PROCESSLIST_ID")
    lines=command(label,sql+[query]).decode().splitlines()
    need(bool(lines)==present,'Owned MySQL sessions presence differs: '+label)
    for line in lines:
        fields=line.split('\t');need(len(fields)==4 and fields[1]==user and fields[2]=='TLSv1.3' and fields[3] not in ['', 'NULL'],'Actual MySQL session lacks TLS: '+label)


def rejections(version,binary,material,work,out,env,command,sql,db_port):
    for scenario in ['wrong_root','wrong_san','missing_client','wrong_client','wrong_password']:
        folder=out/'mysql-rejections'/version/scenario;folder.mkdir(parents=True)
        client=json.loads((ROOT/'crates/seata_client/tests/data/client_config.json').read_bytes());client.update(roles='rm',startup_timeout_ms=5000)
        settings=dict(schema_version=1,database=dict(host='127.0.0.1',port=db_port,user='host_tls_one',password_env='SEATA_HOST_PASSWORD',database='admission',jdbc_profile=1,
            maximum_connections=2,acquire_timeout_ms=2000,operation_timeout_ms=5000,no_auto_value_on_zero=False,tls=tls_settings(material)),
            journal=dict(path=str(folder/'branches.log'),max_branches=128,max_file_bytes=8388608,max_record_bytes=65536,max_leases=16),
            metrics=dict(address='127.0.0.1:0',token_env='SEATA_HOST_TOKEN'))
        tls=settings['database']['tls']
        if scenario=='wrong_root':tls['ca_pem']=str(material/'other-ca.pem')
        if scenario=='missing_client':tls.pop('client_certificate_pem');tls.pop('client_private_key_pem')
        if scenario=='wrong_client':tls.update(client_certificate_pem=str(material/'other-client.pem'),client_private_key_pem=str(material/'other-client.key.pem'))
        if scenario=='wrong_san':command(version+'-wrong-san-install',sql+["SET GLOBAL ssl_cert='/seata-tls/wrong-san.pem'; SET GLOBAL ssl_key='/seata-tls/wrong-san.key.pem'; ALTER INSTANCE RELOAD TLS"])
        try:
            with socket.socket() as trap:
                trap.bind(('127.0.0.1',0));trap.listen(4);trap.settimeout(.2)
                client['network']['endpoint']='127.0.0.1:'+str(trap.getsockname()[1])
                save(folder/'client.json',client);save(folder/'host.json',settings)
                args=[binary,'--client-config',str(folder/'client.json'),'--host-config',str(folder/'host.json')]
                process=subprocess.Popen(args,cwd=work,env=env|dict(SEATA_HOST_PASSWORD='wrong-host-fixture-password' if scenario=='wrong_password' else PASSWORD,
                    SEATA_HOST_TOKEN='rm-host-recovery-test-token-1234567890'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
                try:stdout,stderr=process.communicate(timeout=20)
                except BaseException:process.kill();process.communicate();raise
                put(folder/'host.stdout',stdout);put(folder/'host.stderr',stderr)
                accepted=False
                try:
                    stream,_=trap.accept();stream.close();accepted=True
                except socket.timeout:pass
                save(folder/'result.json',dict(pid=process.pid,argv=args,exit_code=process.returncode,tc_connected=accepted,journal_exists=(folder/'branches.log').exists()))
                need(process.returncode==1 and stdout==b'' and not accepted and not (folder/'branches.log').exists(),'Invalid MySQL identity reached startup or TC')
                diagnostic=json.loads(stderr);need(diagnostic==dict(schema_version=1,event='error',stage='database_connect',exit_code=1,
                    client_cleanup_failed=False,database_cleanup_failed=False,metrics_cleanup_failed=False),'MySQL refusal diagnostic differs')
        finally:
            if scenario=='wrong_san':command(version+'-correct-san-restore',sql+["SET GLOBAL ssl_cert='/seata-tls/server.pem'; SET GLOBAL ssl_key='/seata-tls/server.key.pem'; ALTER INSTANCE RELOAD TLS"])
