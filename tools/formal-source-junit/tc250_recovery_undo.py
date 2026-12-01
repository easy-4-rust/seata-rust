"""Original Java 2.5 parser checks each original Undo from the real recovery matrix."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from tc250_runtime import ROOT,DRIVER,original_profile
from tc250_client_oracle import verify as client_dependencies
from tc250_owned_service import sha,save
from verify_tc250_publication import semantic_json


def run(packet):
    packet=Path(packet).resolve();assert packet.parent==ROOT/'docs/phase-4/evidence/tc-version-matrix'
    audit=packet.parent/('audit-'+packet.name);audit.mkdir(exist_ok=True)
    work=Path('D:/codex-builds')/('tc250-recovery-java-'+packet.name);classes=work/'classes';data=work/'cases';classes.mkdir(parents=True,exist_ok=True);data.mkdir(exist_ok=True)
    profile,prepared=original_profile();stage=Path(profile['path']);jars,client_proof=client_dependencies();save(audit/'java-client-dependencies.json',client_proof)
    inputs=[]
    for case in json.loads((packet/'cases.json').read_bytes()):
        source=packet/case['folder']/'runtime/original.undo.json';target=data/case['folder']/source.name;target.parent.mkdir(exist_ok=True);shutil.copyfile(source,target)
        inputs.append(dict(path=target.relative_to(data).as_posix(),sha256=sha(source),xid=case['phase']['xid'],branch_id=case['phase']['branch_id']))
    assert len(inputs)==4
    java=Path('D:/Java/jdk-17.0.12/bin/java.exe');source=ROOT/'tools/formal-source-junit/SqlMatrixUndoOracle.java'
    cp=os.pathsep.join([str(classes),*map(str,jars),*[str(stage/r['path']) for r in profile['files'] if r['path'].startswith('lib/') and r['path'].endswith('.jar')],str(DRIVER)])
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp')
    for key in ['JAVA_TOOL_OPTIONS','JDK_JAVA_OPTIONS','_JAVA_OPTIONS']:env.pop(key,None)
    commands=[]
    def command(label,args):
        result=subprocess.run(list(map(str,args)),cwd=work,env=env,capture_output=True,timeout=120,creationflags=subprocess.CREATE_NO_WINDOW)
        (audit/(label+'.stdout')).write_bytes(result.stdout);(audit/(label+'.stderr')).write_bytes(result.stderr);commands.append(dict(label=label,argv=list(map(str,args)),exit_code=result.returncode));save(audit/'java-commands.json',commands)
        assert result.returncode==0,(label,result.stderr[-1800:])
    def arguments(name,args):
        path=work/(name+'.args');path.write_text('\n'.join('"'+str(value).replace('\\','/')+'"' for value in args),encoding='utf-8');return path
    command('java-version',[java,'-version'])
    compile_args=arguments('compile',['-encoding','UTF-8','-cp',cp,'-d',classes,source]);command('java-compile',[java.with_name('javac.exe'),'@'+str(compile_args)])
    run_args=arguments('run',['-Duser.timezone=UTC','-Djava.io.tmpdir=D:/Temp','-Duser.home='+str(work),'-Xlog:class+load=info:file='+(work/'class-load.log').as_posix(),'-cp',cp,'SqlMatrixUndoOracle',data]);command('java-run',[java,'@'+str(run_args)])
    oracle=json.loads((data/'java-oracle.json').read_bytes());assert len(oracle['cases'])==4
    for row in inputs:
        path=data/row['path'];assert semantic_json(path.read_bytes())==semantic_json(path.with_name(path.name+'.java.json').read_bytes())
        parsed=next(r for r in oracle['cases'] if r['path']==row['path']);assert parsed['xid']==row['xid'] and parsed['branch_id']==row['branch_id'] and parsed['logs']==1
    loaded=(work/'class-load.log').read_text(encoding='utf-8');parser=[line for line in loaded.splitlines() if 'org.apache.seata.rm.datasource.undo.parser.JacksonUndoLogParser source:' in line];assert len(parser)==1 and '/seata-rm-datasource-2.5.0.jar' in parser[0].replace('\\','/')
    shutil.copytree(data,audit/'java-undo',dirs_exist_ok=True)
    for path,name in [(source,'SqlMatrixUndoOracle.java'),(classes/'SqlMatrixUndoOracle.class','SqlMatrixUndoOracle.class'),(work/'class-load.log','java-class-load.log'),(compile_args,'java-compile.args'),(run_args,'java-run.args')]:shutil.copyfile(path,audit/name)
    result=dict(status='TC250_RECOVERY_JAVA_UNDO_VERIFIED',cases=4,inputs=inputs,source_sha256=sha(source),class_sha256=sha(classes/'SqlMatrixUndoOracle.class'),parser_source=parser[0],libraries=profile['files'],runtime_transactions_repeated=False,full_matrix_complete=False,whole_plan_complete=False);save(audit/'java-undo-validation.json',result)
    return dict(status=result['status'],cases=4)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);args=parser.parse_args();print(json.dumps(run(args.packet)))
