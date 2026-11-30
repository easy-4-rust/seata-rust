"""Packaging invariants with an isolated filesystem and mocked read-only Git inventory."""
import hashlib,importlib.util,json,shutil,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch

REPO=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('export_sdk',REPO/'tools/export_sdk.py')
sdk=importlib.util.module_from_spec(spec);spec.loader.exec_module(sdk)

class ExportSdkTests(unittest.TestCase):
    def test_axum_adapter_is_optional_and_excluded_from_default_features(self):
        import tomllib
        out=self.export();manifest=tomllib.loads((out/'app/Cargo.toml').read_text())
        self.assertEqual(manifest['features']['default'],[])
        self.assertEqual(manifest['features']['axum'],['dep:seata-axum'])
        self.assertEqual(manifest['dependencies']['seata-axum'],dict(path='../sdk/crates/seata_axum',optional=True))

    def setUp(self):
        base=REPO.parent/'.seata-export-tests';base.mkdir(exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=base);self.work=Path(self.temp.name);self.root=self.work/'source';self.root.mkdir()
        import tomllib
        manifest=(REPO/'Cargo.toml').read_bytes();document=tomllib.loads(manifest.decode())
        self.files={'Cargo.toml':manifest,'Cargo.lock':b'version = 4\n','LICENSE':b'original\x00license\r\n'}
        for relative in [*document['workspace']['members'],*[v['path'] for v in document['patch']['crates-io'].values()]]:
            self.files[relative+'/Cargo.toml']=b'[package]\nname="fixture"\nversion="0.1.0"\n'
            self.files[relative+'/src/lib.rs']=b'pub struct ExportFixture;\r\n';self.files[relative+'/LICENSE']=b'vendor fixture license\n'
        for name,raw in self.files.items():
            path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        self.dirty=b'';self.mode='100644'
        def git(root,*args):
            if args[0]=='rev-parse':return (str(self.root) if args[-1]=='--show-toplevel' else '1'*40).encode()+b'\n'
            if args[0]=='status':return self.dirty
            if args[0]=='ls-files':return b''.join((self.mode+' '+'2'*40+' 0\t'+name).encode()+b'\0' for name in self.files)
            raise AssertionError(args)
        self.git=patch.object(sdk,'git',side_effect=git);self.git.start()
    def tearDown(self):self.git.stop();self.temp.cleanup()
    def export(self,name='bundle'):return sdk.export(self.root,self.work/name)

    def host_assets(self):
        paths=['deploy/mysql/README.md','deploy/mysql/at_metadata_grants.sql.in',
            'deploy/mysql/at_writer_grants.sql.in','deploy/mysql/at_rm_grants.sql.in',
            'examples/mysql_rm_host/host_config.example.json','crates/seata_client/examples/client_config.json']
        for name in paths:
            raw=('tracked deployment asset '+name+'\r\n').encode()
            self.files[name]=raw;path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        return paths

    def test_default_export_does_not_claim_deployment_profile(self):
        out=self.export()
        self.assertNotIn('host_deployment',json.loads((out/'bundle.json').read_bytes()))
        self.assertFalse((out/'DEPLOYMENT.md').exists())

    def test_optin_preserves_fixed_host_materials_without_scanning_secrets(self):
        paths=self.host_assets()
        (self.root/'deploy/mysql/private.pem').write_bytes(b'do not export')
        out=sdk.export(self.root,self.work/'host',with_host_deployment=True)
        self.assertTrue(sdk.verify(out)['host_deployment'])
        for name in paths:self.assertEqual((out/'sdk'/name).read_bytes(),self.files[name])
        self.assertFalse((out/'sdk/deploy/mysql/private.pem').exists())
        self.assertIn('1'*40,(out/'DEPLOYMENT.md').read_text())
        second=sdk.export(self.root,self.work/'second',with_host_deployment=True)
        self.assertEqual((out/'sdk-bundle.zip').read_bytes(),(second/'sdk-bundle.zip').read_bytes())

    def test_missing_tracked_deployment_material_fails_before_output(self):
        paths=self.host_assets();name=paths[2];self.files.pop(name);(self.root/name).unlink()
        with self.assertRaisesRegex(ValueError,'Required tracked source'):
            sdk.export(self.root,self.work/'host',with_host_deployment=True)
        self.assertFalse((self.work/'host').exists())

    def test_stripping_profile_flag_cannot_hide_deployment_material(self):
        self.host_assets();out=sdk.export(self.root,self.work/'host',with_host_deployment=True)
        document=json.loads((out/'bundle.json').read_bytes());document.pop('host_deployment')
        (out/'bundle.json').write_text(json.dumps(document));(out/'sdk-bundle.zip').unlink()
        with self.assertRaisesRegex(ValueError,'Deployment profile'):
            sdk.verify(out)

    def test_rehashed_incomplete_profile_is_rejected(self):
        self.host_assets()
        for index,name in enumerate(['sdk/deploy/mysql/at_rm_grants.sql.in','sdk/examples/mysql_rm_host/Cargo.toml']):
            out=sdk.export(self.root,self.work/('host'+str(index)),with_host_deployment=True)
            (out/name).unlink();(out/'sdk-bundle.zip').unlink()
            document=json.loads((out/'bundle.json').read_bytes());document['members']=[r for r in document['members'] if r['path']!=name]
            source=sorted((r for r in document['members'] if r['path'].startswith('sdk/')),key=lambda r:r['path'])
            document['source_tree_sha256']=sdk.sha(b''.join((r['path']+'\0'+r['sha256']+'\n').encode() for r in source))
            (out/'bundle.json').write_text(json.dumps(document))
            with self.assertRaisesRegex(ValueError,'Deployment profile'):
                sdk.verify(out)

    def test_source_becoming_dirty_during_export_preserves_output_boundary(self):
        self.host_assets();original=sdk.plain
        def inspect(root,path):
            original(root,path)
            if path.name=='at_rm_grants.sql.in':self.dirty=b' M deploy/mysql/at_rm_grants.sql.in\n'
        with patch.object(sdk,'plain',side_effect=inspect):
            with self.assertRaisesRegex(ValueError,'changed during export'):
                sdk.export(self.root,self.work/'host',with_host_deployment=True)
        self.assertFalse((self.work/'host').exists())

    def test_head_moving_during_export_rejects_mixed_provenance(self):
        original=sdk.git;calls=0
        def git(root,*args):
            nonlocal calls
            if args==('rev-parse','HEAD'):
                calls+=1
                return (('1' if calls==1 else '3')*40+'\n').encode()
            return original(root,*args)
        with patch.object(sdk,'git',side_effect=git):
            with self.assertRaisesRegex(ValueError,'changed during export'):
                self.export()
        self.assertFalse((self.work/'bundle').exists())
    def test_source_bytes_licenses_and_explicit_application_root_patches(self):
        out=self.export();sdk.verify(out)
        for name,raw in self.files.items():self.assertEqual((out/'sdk'/name).read_bytes(),raw)
        import tomllib
        app=tomllib.loads((out/'app/Cargo.toml').read_text());self.assertIn('workspace',app)
        self.assertEqual(app['patch']['crates-io']['sqlx-mysql']['path'],'../sdk/third_party/sqlx_mysql')
        self.assertEqual(app['features']['default'],[])
    def test_identical_inputs_produce_identical_zip_after_relocation(self):
        left=self.export('left');right=self.export('right')
        self.assertEqual((left/'sdk-bundle.zip').read_bytes(),(right/'sdk-bundle.zip').read_bytes())
        moved=self.work/'moved';shutil.copytree(left,moved);sdk.verify(moved)
    def test_existing_output_is_preserved_and_source_output_rejected(self):
        out=self.work/'existing';out.mkdir();(out/'keep').write_bytes(b'keep')
        with self.assertRaises(ValueError):sdk.export(self.root,out)
        self.assertEqual((out/'keep').read_bytes(),b'keep')
        with self.assertRaises(ValueError):sdk.export(self.root,self.root/'nested')
        self.assertFalse((self.root/'nested').exists())
    def test_dirty_sdk_and_link_inventory_rejected_before_output(self):
        self.dirty=b' M crates/a/src/lib.rs\n'
        with self.assertRaises(ValueError):self.export()
        self.assertFalse((self.work/'bundle').exists());self.dirty=b'';self.mode='120000'
        with self.assertRaises(ValueError):self.export()
        self.assertFalse((self.work/'bundle').exists())
    def test_file_change_and_extra_member_rejected(self):
        out=self.export();(out/'sdk/LICENSE').write_bytes(b'changed')
        with self.assertRaises(ValueError):sdk.verify(out)
        (out/'sdk/LICENSE').write_bytes(self.files['LICENSE']);(out/'extra').write_bytes(b'extra')
        with self.assertRaises(ValueError):sdk.verify(out)
    def test_rehashed_traversal_and_zip_payload_change_rejected(self):
        out=self.export();manifest=json.loads((out/'bundle.json').read_bytes());manifest['members'][0]['path']='../escape'
        (out/'bundle.json').write_text(json.dumps(manifest),encoding='utf-8')
        with self.assertRaises(ValueError):sdk.verify(out)
    def test_zip_member_mode_must_match_descriptor(self):
        import io
        out=self.export();raw=io.BytesIO()
        with zipfile.ZipFile(out/'sdk-bundle.zip') as source,zipfile.ZipFile(raw,'w') as target:
            for member in source.infolist():
                payload=source.read(member)
                if member.filename=='README.md':member.external_attr=0o100755<<16
                target.writestr(member,payload)
        (out/'sdk-bundle.zip').write_bytes(raw.getvalue())
        with self.assertRaises(ValueError):sdk.verify(out)
    def test_extracted_directory_without_transport_zip_is_verifiable(self):
        out=self.export();moved=self.work/'extracted';moved.mkdir()
        with zipfile.ZipFile(out/'sdk-bundle.zip') as archive:archive.extractall(moved)
        sdk.verify(moved)
    def test_bundle_carries_a_runnable_standalone_verifier(self):
        import subprocess,sys
        out=self.export();verifier=out/'verify_bundle.py'
        self.assertEqual(verifier.read_bytes(),(REPO/'tools/export_sdk.py').read_bytes())
        value=subprocess.run([sys.executable,'-B',str(verifier),'--verify',str(out)],capture_output=True)
        self.assertEqual(value.returncode,0,value.stderr.decode(errors='replace'))
        self.assertIn(b'SDK_BUNDLE_VERIFIED',value.stdout)
        out=self.export('other')
        with zipfile.ZipFile(out/'sdk-bundle.zip','a') as archive:archive.writestr('unexpected',b'payload')
        with self.assertRaises(ValueError):sdk.verify(out)

if __name__=='__main__':unittest.main()
