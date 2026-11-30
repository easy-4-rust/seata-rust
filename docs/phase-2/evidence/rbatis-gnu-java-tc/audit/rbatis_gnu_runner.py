"""Owned GNU execution backend for the original Java TC rbatis matrix."""
import json
from pathlib import Path
import re

TARGET = 'x86_64-unknown-linux-gnu'
UBUNTU = 'sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'


def build(root, work, version, env, command, put, sha, need):
    previous = env.copy()
    compiler = 'stable' if version == '1.99' else '1.85.0'
    parent = root.parent
    env.update(CARGO_TARGET_DIR=str(parent / ('.seata-linux-runtime-target' if version == '1.99' else '.seata-linux-runtime-target-185')),
        CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER='D:/Temp/seata-linux-cc.cmd',
        CC_x86_64_unknown_linux_gnu='D:/Temp/seata-linux-cc.cmd',
        AR_x86_64_unknown_linux_gnu=str(parent / '.seata-node-linux/zig-ar.cmd'),
        ZIG_GLOBAL_CACHE_DIR=str(parent / '.seata-node-linux/zig-global'),
        ZIG_LOCAL_CACHE_DIR=str(parent / '.seata-node-linux/zig-local'), CARGO_PROFILE_DEV_DEBUG='0')
    if version == '1.85':
        env['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS'] = '--sysroot=' + (parent / '.seata-linux-185-sysroot').as_posix()
    try:
        command('rustc-' + version, ['rustc', '+' + compiler, '--version'])
        args = ['cargo', '+' + compiler, 'test', '--manifest-path', root / 'Cargo.toml', '--offline', '--locked',
            '--target', TARGET, '-p', 'seata-orm-rbatis', '--features', 'experimental_changed_commit', '--test', 'live_rbatis_mysql_java']
        raw = command('build-' + version, [*args, '--no-run', '--message-format=json'], timeout=600)
        rows = [json.loads(line) for line in raw.splitlines() if line.startswith(b'{')]
        binary, = [Path(row['executable']) for row in rows if row.get('executable') and row['target']['name'] == 'live_rbatis_mysql_java']
        data = binary.read_bytes()
        need(data[:6] == b'\x7fELF\x02\x01', 'GNU binary must be ELF64')
        markers = sorted(set(value.decode() for value in re.findall(rb'rustc version[^\x00\n]*', data)))
        need(len(markers) == 1 and markers[0].startswith('rustc version ' + version + '.0 '), 'GNU compiler marker differs')
        target = work / ('rust-' + version + '.elf'); put(target, data)
        command('classify-' + version, ['docker', 'run', '--rm', '--pull=never', '--network', 'none', '--read-only',
            '--pids-limit', '128', '--memory', '512m', '--mount', 'type=bind,source=' + target.as_posix() + ',target=/test,readonly',
            '--entrypoint', '/test', UBUNTU, 'rbatis_generated_writes_are_classified_without_interpolating_bindings', '--exact'])
        command('clippy-' + version, ['cargo', '+' + compiler, 'clippy', '--manifest-path', root / 'Cargo.toml', '--offline', '--locked',
            '--target', TARGET, '-p', 'seata-orm-rbatis', '--features', 'experimental_changed_commit', '--test', 'live_rbatis_mysql_java', '--', '-D', 'warnings'], timeout=600)
        return dict(path=str(target), sha256=sha(target), platform=TARGET, compiler_marker=markers[0])
    finally:
        env.clear(); env.update(previous)


class Runner:
    def __init__(self, stamp, mysql, command, save, need):
        self.stamp, self.mysql, self.command, self.save, self.need = stamp, mysql, command, save, need
        self.owned = []
        self.host = command('gnu-host-address', ['docker', 'run', '--rm', '--pull=never', UBUNTU, 'getent', 'ahostsv4', 'host.docker.internal']).decode().split()[0]

    def prepare(self, label, folder, binary, test, extra, env):
        name = 'rbatis-gnu-' + label.replace('.', '-') + '-' + self.stamp.replace('_', '-')
        values = {key: value for key, value in env.items() if key.startswith('SEATA_RBATIS_')}
        values.update(extra, SEATA_SQL_MATRIX_OUT='/w', SEATA_MYSQL_PORT='3306')
        for key in ['SEATA_RM_ENDPOINT', 'SEATA_TM_ENDPOINT']:
            values[key] = self.host + ':' + extra[key].rsplit(':', 1)[1]
        args = ['docker', 'create', '--pull=never', '--name', name, '--label', 'seata.fixture.owner=' + self.stamp,
            '--network', 'container:' + self.mysql, '--read-only', '--pids-limit', '128', '--memory', '512m',
            '--mount', 'type=bind,source=' + Path(binary['path']).as_posix() + ',target=/test,readonly',
            '--mount', 'type=bind,source=' + folder.as_posix() + ',target=/w']
        for key, value in sorted(values.items()): args += ['-e', key + '=' + value]
        args += ['--entrypoint', '/test', UBUNTU, test, '--ignored', '--exact', '--nocapture']
        container = self.command(label + '-gnu-create', args).decode().strip()
        self.owned.append((name, folder))
        return ['docker', 'start', '-a', container]

    def observe(self, label, folder):
        name, owned_folder = self.owned[-1]
        self.need(owned_folder == folder, 'GNU observation folder differs')
        state = json.loads(self.command(label + '-gnu-inspect', ['docker', 'inspect', name]))[0]
        self.need(state['State']['Running'] and state['State']['Pid'] > 0, 'GNU test is not live')
        self.save(folder / 'gnu-live.json', state)

    def cleanup(self):
        for name, folder in self.owned:
            state = json.loads(self.command(name + '-owned', ['docker', 'inspect', name]))[0]
            self.need(state['Image'] == UBUNTU and state['Config']['Labels']['seata.fixture.owner'] == self.stamp,
                'Refusing cleanup of an unowned GNU container')
            self.command(name + '-remove', ['docker', 'rm', '-f', name])
            self.save(folder / 'gnu-cleanup.json', dict(container=state['Id'], removed=True, image=state['Image']))
