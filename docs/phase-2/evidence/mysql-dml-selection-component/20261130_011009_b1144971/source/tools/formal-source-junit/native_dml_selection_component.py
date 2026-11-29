"""Real MySQL component selection; no TC or persisted Undo claim."""
import argparse,datetime,json,os,subprocess,uuid
from pathlib import Path
from java_writer_jdbc_profile_tc import ROOT,IMAGE,PASSWORD,need,put,save,sha,port


def run(versions):
    stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]
    out=ROOT/'docs/phase-2/evidence/mysql-dml-selection-component'/stamp;out.mkdir(parents=True)
    work=Path('D:/codex-builds')/('dml-selection-component-'+stamp);work.mkdir(parents=True)
    print('DML_SELECTION_COMPONENT '+str(out),flush=True)
    inputs=[ROOT/'Cargo.toml',ROOT/'Cargo.lock',Path(__file__),ROOT/'docs/phase-2/mysql-dml-selection-contract.md',ROOT/'tools/formal-source-junit/java_writer_jdbc_profile_tc.py']
    for directory in ['crates','third_party']:inputs += [p for p in (ROOT/directory).rglob('*') if p.is_file()]
    frozen={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(inputs))};save(out/'source-inputs.json',frozen)
    for name in frozen:put(out/'source'/name,(ROOT/name).read_bytes())
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp',DOCKER_CONFIG='D:/Temp/seata-docker-config',CARGO_HOME=str(ROOT.parent/'.seata-cargo-cache'),CARGO_PROFILE_TEST_DEBUG='0',CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CARGO_BUILD_JOBS='2')
    commands=[];container=None
    def command(label,argv,extra=None):
        value=subprocess.run(list(map(str,argv)),cwd=work,env=env|(extra or {}),capture_output=True,timeout=240,creationflags=subprocess.CREATE_NO_WINDOW)
        put(out/(label+'.stdout'),value.stdout);put(out/(label+'.stderr'),value.stderr);commands.append(dict(label=label,argv=list(map(str,argv)),exit_code=value.returncode));save(out/'commands.json',commands)
        need(value.returncode==0,label+': '+(value.stdout+value.stderr)[-2500:].decode(errors='replace'));return value.stdout
    binaries={}
    try:
        for version in versions:
            env['CARGO_TARGET_DIR']=str(ROOT.parent/('.seata-target-nodebug' if version=='1.99' else '.seata-target-nodebug-185'))
            raw=command('build-'+version,['cargo','+'+version+'.0','test','--offline','--locked','--manifest-path',ROOT/'Cargo.toml','-p','seata-db-mysql','--test','live_dml_selection','--no-run','--message-format=json'])
            artifacts=[json.loads(line) for line in raw.splitlines() if line.startswith(b'{')];source,=[Path(a['executable']) for a in artifacts if a.get('executable') and a['target']['name']=='live_dml_selection']
            target=work/('dml-'+version+'.exe');put(target,source.read_bytes());binaries[version]=dict(path=str(target),sha256=sha(target))
        save(out/'binaries.json',binaries)
        db_port=port();data=work/'data';data.mkdir()
        container=command('create',['docker','create','--pull=never','--name','dml-selection-'+stamp.replace('_','-'),'--label','seata.fixture.owner='+stamp,'--mount','type=bind,source='+data.as_posix()+',target=/var/lib/mysql','-p','127.0.0.1:'+str(db_port)+':3306','-e','MYSQL_ROOT_PASSWORD='+PASSWORD,'-e','MYSQL_ROOT_HOST=%',IMAGE]).decode().strip()
        command('start',['docker','start',container]);command('ready',['docker','exec',container,'mysqladmin','-h127.0.0.1','-uroot','-p'+PASSWORD,'--wait=60','ping'])
        sql=['docker','exec','-e','MYSQL_PWD='+PASSWORD,container,'mysql','-uroot','-N','-B','-e']
        for version in versions:
            command('schema-'+version,sql+['DROP DATABASE IF EXISTS admission; CREATE DATABASE admission'])
            folder=out/version;folder.mkdir()
            command('native-'+version,[binaries[version]['path'],'ordered_selection_keeps_actual_rows_and_image_identity_order','--ignored','--exact','--nocapture'],dict(SEATA_MYSQL_PORT=str(db_port),SEATA_MYSQL_DATABASE='admission',SEATA_MYSQL_PASSWORD=PASSWORD,SEATA_DML_SELECTION_OUT=str(folder)))
            command('independent-'+version,sql+['SELECT id,v FROM admission.dml_records ORDER BY id; SELECT tenant,id,v FROM admission.dml_composite ORDER BY tenant,id; SELECT id,`order`,`limit` FROM admission.dml_keywords ORDER BY id'])
        need(all(sha(ROOT/name)==digest for name,digest in frozen.items()),'Frozen component source drift')
        save(out/'result.json',dict(status='passed',versions=versions,scope='real DML selection and in-memory Undo images/local rollback only',tc_globals=0,persisted_undo=False))
    except Exception as error:save(out/'result.json',dict(status='incomplete_evidence',reason=str(error)));raise
    finally:
        if container:command('stop',['docker','stop','--time=15',container])
        save(out/'catalog.json',dict(members=[dict(path=p.relative_to(out).as_posix(),sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='catalog.json']))
    print('DML_SELECTION_COMPONENT_PASS '+str(out),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--versions',default='1.99,1.85');run(parser.parse_args().versions.split(','))
