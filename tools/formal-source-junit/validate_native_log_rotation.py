"""Audit the actual GNU filesystem test processes and complete frozen source input."""
import hashlib,json,re,subprocess,sys,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]


def load(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def verify(out):
    assert load(out/'catalog.json')=={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file() and p.name!='catalog.json'}
    frozen=load(out/'source-inputs.json')
    required=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','--','Cargo.toml','Cargo.lock','crates','third_party','examples/mysql_rm_host'],cwd=ROOT).decode().splitlines()
    assert set(required).issubset(frozen)
    with zipfile.ZipFile(out/'source-inputs.zip') as archive:
        assert set(archive.namelist())==set(frozen)
        for name,digest in frozen.items():
            assert hashlib.sha256(archive.read(name)).hexdigest()==digest
            source=out/'runner.py' if name=='tools/formal-source-junit/native_log_rotation.py' else ROOT/name
            assert sha(source)==digest
    result=load(out/'result.json');assert result['status']=='passed' and result['actual_linux_tests']==8 and result['whole_plan_complete'] is False
    version=result['Rust'];assert version in ['1.99','1.85']
    assert (out/'compiler.stdout').read_text().startswith('rustc '+version+'.0 ')
    commands={c['label']:c for c in load(out/'commands.json')};assert all(c['exit_code']==0 for c in commands.values())
    cases=result['cases'];assert len(cases)==2 and {c['case'] for c in cases}=={'integration','original-bytes'}
    owned=set()
    for c in cases:
        case=c['case'];expected=7 if case=='integration' else 1;assert c['passed']==expected
        binary=Path(c['binary']);assert sha(binary)==c['sha256'];raw=binary.read_bytes();assert raw[:6]==b'\x7fELF\x02\x01'
        assert set(m.decode() for m in re.findall(rb'rustc version[^\x00\n]*',raw))=={c['compiler_marker']}
        assert c['compiler_marker'].startswith('rustc version '+version+'.0 ')
        argv=commands[case+'-create']['argv'];assert argv[:3]==['docker','create','--pull=never']
        assert argv[argv.index('--network')+1]=='none' and '--read-only' in argv
        assert argv[argv.index('--entrypoint')+1]=='/b/'+binary.name
        assert argv[argv.index('--entrypoint')+2]=='sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b'
        if case=='original-bytes':assert argv[-3:]==['log_file_worker::tests::rotation_preserves_original_bytes_at_exact_segment_boundary','--exact','--nocapture']
        name=argv[argv.index('--name')+1];owned.add(name)
        initial,=load(out/(case+'-initial.stdout'));stopped,=load(out/(case+'-stopped.stdout'))
        assert initial['Id']==stopped['Id']==c['container_id'] and initial['Image']==stopped['Image']==argv[argv.index('--entrypoint')+2]
        assert not stopped['State']['Running'] and stopped['State']['ExitCode']==0 and not stopped['State']['OOMKilled']
        assert (out/(case+'-wait.stdout')).read_bytes().strip()==b'0'
        assert f'test result: ok. {expected} passed; 0 failed; 0 ignored;'.encode() in (out/(case+'-logs.stdout')).read_bytes()
        assert commands['remove-'+name]['argv']==['docker','rm',name]
        label=argv[argv.index('--label')+1].split('=',1);assert initial['Config']['Labels'][label[0]]==label[1]
        cleanup,=load(out/('cleanup-identity-'+name+'.stdout'));assert cleanup['Id']==initial['Id']
        assert Path(c['data']).drive.upper() in ['D:','E:']
    assert set(load(out/'cleanup.json')['owned_containers_removed'])==owned
    return dict(status='NATIVE_LOG_ROTATION_VERIFIED',Rust=version,actual_linux_tests=8,whole_plan_complete=False)


if __name__=='__main__':print(json.dumps(verify(Path(sys.argv[1]).resolve()),indent=2))
