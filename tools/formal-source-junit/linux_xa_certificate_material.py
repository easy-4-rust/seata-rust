"""Pre-stage public server trust overlap and compile a pinned-driver JDBC observer."""
import hashlib
import json
import shutil
import ssl
import re
from pathlib import Path


def prepare(root, work, out, tls, command, prior, save):
    material = tls.material
    shutil.copyfile(material / 'trust.p12', material / 'trust-old.p12')
    (material / 'ca-bundle.pem').write_bytes((material / 'ca.pem').read_bytes() + (material / 'other-ca.pem').read_bytes())
    command('certificate-jdbc-trust-overlap', [prior.reg.JAVA.with_name('keytool.exe'), '-importcert', '-noprompt',
            '-alias', 'mysql-rollover-root-b', '-file', material / 'other-ca.pem', '-keystore', material / 'trust.p12',
            '-storetype', 'PKCS12', '-storepass', prior.PASSWORD])
    for name in ['trust.p12', 'trust-old.p12']:
        command('certificate-trust-list-' + name, [prior.reg.JAVA.with_name('keytool.exe'), '-list', '-rfc',
                '-keystore', material / name, '-storetype', 'PKCS12', '-storepass', prior.PASSWORD])
    issuer = ssl._ssl._test_decode_cert(str(material / 'client.pem'))['issuer']
    assert len(issuer) == len(issuer[0]) == 1 and issuer[0][0][0] == 'commonName'
    assert re.fullmatch(r'[A-Za-z0-9 ._-]+', issuer[0][0][1])
    client_issuer = '/CN=' + issuer[0][0][1]
    driver = Path(json.loads((out / 'java-dependencies.json').read_bytes())[1]['path'])
    source = root / 'tools/formal-source-junit/XaCertificateJdbcProbe.java'
    target = work / 'runtime/certificate-probe'
    target.mkdir()
    command('certificate-javac-version', [prior.reg.JAVA.with_name('javac.exe'), '-version'])
    command('certificate-jdbc-compile', [prior.reg.JAVA.with_name('javac.exe'), '-encoding', 'UTF-8', '--release', '8',
            '-cp', driver, '-d', target, source])
    binary = target / 'XaCertificateJdbcProbe.class'
    data = binary.read_bytes()
    assert data[:4] == b'\xca\xfe\xba\xbe' and int.from_bytes(data[6:8], 'big') == 52
    save(out / 'certificate-jdbc-artifact.json', dict(source=str(source), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
         path=str(binary), sha256=hashlib.sha256(data).hexdigest(), driver=str(driver), driver_sha256=hashlib.sha256(driver.read_bytes()).hexdigest(),
         java_class_major=52, client_issuer=client_issuer, root_a_sha256=hashlib.sha256((material / 'ca.der').read_bytes()).hexdigest(),
         root_b_sha256=hashlib.sha256((material / 'other-ca.der').read_bytes()).hexdigest(),
         server_a_sha256=hashlib.sha256((material / 'server.der').read_bytes()).hexdigest(),
         server_b_sha256=hashlib.sha256((material / 'other-server.der').read_bytes()).hexdigest()))
