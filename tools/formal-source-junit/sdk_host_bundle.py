"""Read verified immutable SDK assets for an owned Linux acceptance fixture."""
import hashlib,importlib.util,json,subprocess
from pathlib import Path
from validate_host_deployment_sdk import verify
ROOT=Path(__file__).resolve().parents[2]


class SdkHostBundle:
    def __init__(self,evidence,version,out):
        verify(evidence)
        result=json.loads((evidence/'result.json').read_bytes())
        self.evidence=evidence.resolve();self.bundle=Path(result['relocated']);self.root=self.bundle/'sdk'
        self.commit=result['source_commit'];self.out=out;self.assets={}
        self.host,=[row for row in result['observations'] if row['platform']=='gnu' and row['version']==version]
        self.binary=Path(self.host['binary'])
        spec=importlib.util.spec_from_file_location('sdk_host_asset_verifier',ROOT/'tools/export_sdk.py')
        self.exporter=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.exporter)
        self.exporter.verify(self.bundle)

    def read(self,name):
        path=self.root/name
        self.exporter.relative(name);self.exporter.plain(self.root,path)
        raw=path.read_bytes();original=subprocess.check_output(['git','-C',str(ROOT),'show',self.commit+':'+name])
        if raw!=original:raise ValueError('SDK runtime asset differs from source commit')
        self.assets[name]=dict(path=str(path),sha256=hashlib.sha256(raw).hexdigest())
        self.record()
        return raw

    def host_binary(self,artifact):
        if Path(artifact['manifest_path'])!=self.root/'examples/mysql_rm_host/Cargo.toml':
            raise ValueError('SDK host artifact was not built in the verified relocated package')
        raw=self.binary.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=self.host['sha256'] or raw[:6]!=b'\x7fELF\x02\x01':
            raise ValueError('SDK retained host binary differs')
        if Path(artifact['executable']).read_bytes()!=raw:
            raise ValueError('SDK compiler artifact and retained host differ')
        self.record()
        return self.binary

    def record(self):
        (self.out/'sdk-deployment.json').write_text(json.dumps(dict(evidence=str(self.evidence),bundle=str(self.bundle),
            source_commit=self.commit,host=self.host,used_assets=self.assets),indent=2)+'\n',encoding='utf-8')

    def finish(self):
        self.exporter.verify(self.bundle)
        for row in self.assets.values():
            if hashlib.sha256(Path(row['path']).read_bytes()).hexdigest()!=row['sha256']:
                raise ValueError('SDK asset changed during runtime acceptance')
        if hashlib.sha256(self.binary.read_bytes()).hexdigest()!=self.host['sha256']:
            raise ValueError('SDK binary changed during runtime acceptance')
        self.record()
