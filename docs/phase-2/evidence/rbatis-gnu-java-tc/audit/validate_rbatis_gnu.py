"""Independent container/binary identity checks before the original TC audit."""
import json
from pathlib import Path
import re

UBUNTU = 'sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


def verify_stream(out, folder, binary, version, direction, command, need, sha):
    raw = Path(binary['path']).read_bytes()
    need(raw[:6] == b'\x7fELF\x02\x01' and binary['platform'] == 'x86_64-unknown-linux-gnu', 'GNU binary type differs')
    markers = sorted(set(value.decode() for value in re.findall(rb'rustc version[^\x00\n]*', raw)))
    need(len(markers) == 1 and markers[0] == binary['compiler_marker'] and markers[0].startswith('rustc version ' + version + '.0 '), 'GNU compiler identity differs')
    state = json.loads((folder / 'gnu-live.json').read_bytes())
    cleanup = json.loads((folder / 'gnu-cleanup.json').read_bytes())
    need(state['Image'] == UBUNTU and state['State']['Running'] and state['State']['Pid'] > 0, 'GNU runtime identity differs')
    need(command['argv'] == ['docker', 'start', '-a', state['Id']], 'GNU attached command differs')
    need(cleanup == dict(container=state['Id'], removed=True, image=UBUNTU), 'GNU owned cleanup differs')
    need(state['Config']['Entrypoint'] == ['/test'] and state['Config']['Cmd'] == [
        'native::original_java_tc_executes_rbatis_mysql', '--ignored', '--exact', '--nocapture'], 'GNU test entry differs')
    host = state['HostConfig']
    need(host['ReadonlyRootfs'] and host['Memory'] == 512 * 1024 * 1024 and host['PidsLimit'] == 128, 'GNU isolation differs')
    mysql = json.loads((out / 'inspect-owned-mysql.stdout').read_bytes())[0]
    need(host['NetworkMode'] == 'container:' + mysql['Id'], 'GNU original MySQL namespace differs')
    need(state['Config']['Labels']['seata.fixture.owner'] == mysql['Config']['Labels']['seata.fixture.owner'], 'GNU fixture owner differs')
    mounts = {mount['Destination']: mount for mount in state['Mounts']}
    need(set(mounts) == {'/test', '/w'} and not mounts['/test']['RW'] and mounts['/w']['RW'], 'GNU mounts differ')
    # Docker Desktop canonicalizes drive paths. Compare the complete suffix after its drive prefix.
    def same_path(actual, expected):
        actual = actual.replace('\\', '/').lower()
        expected = str(expected).replace('\\', '/').lower()
        return actual == expected or actual.endswith('/' + expected.replace(':/', '/'))
    need(same_path(mounts['/test']['Source'], binary['path']) and same_path(mounts['/w']['Source'], folder), 'GNU mounted source differs')
    need(sha(Path(binary['path'])) == command['sha256'] == binary['sha256'], 'GNU mounted bytes differ')
    environment = dict(value.split('=', 1) for value in state['Config']['Env'])
    for key, value in dict(SEATA_SQL_MATRIX_OUT='/w', SEATA_SQL_MATRIX_DIRECTION=direction,
        SEATA_MYSQL_PORT='3306', SEATA_MYSQL_DATABASE='admission', SEATA_RBATIS_NATIVE_PAGE='1',
        SEATA_RBATIS_HTML_PAGE='1', SEATA_RBATIS_DERIVED_PAGE='1').items():
        need(environment.get(key) == value, 'GNU test environment differs: ' + key)
    address = (out / 'gnu-host-address.stdout').read_text().split()[0]
    need(environment['SEATA_RM_ENDPOINT'] == environment['SEATA_TM_ENDPOINT'] and environment['SEATA_RM_ENDPOINT'].startswith(address + ':'), 'GNU original TC relay differs')
    commands = json.loads((out / 'commands.json').read_bytes())
    need(any(row['argv'] == ['docker', 'rm', '-f', state['Name'].lstrip('/')] and row['exit_code'] == 0 for row in commands), 'GNU removal command missing')
    build = next(row for row in commands if row['label'] == 'build-' + version)
    need('--target' in build['argv'] and 'x86_64-unknown-linux-gnu' in build['argv'] and '--no-run' in build['argv'], 'GNU build target missing')
