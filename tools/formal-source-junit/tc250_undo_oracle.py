"""Run the unchanged Java Undo semantic oracle against original 2.5.0 libraries."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tc250_runtime as runtime
from tc250_client_oracle import verify as verify_client_dependencies


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def run(packet,audit):
    packet=Path(packet).resolve();audit=Path(audit).resolve()
    assert packet.is_relative_to(runtime.ROOT/'docs/phase-4/evidence/tc-version-matrix')
    assert audit.parent==packet.parent and audit.name=='audit-'+packet.name
    audit.mkdir(exist_ok=True)
    work=Path('D:/codex-builds')/('tc250-java-undo-'+packet.name)
    (work/'classes').mkdir(parents=True,exist_ok=True);data=work/'cases';data.mkdir(exist_ok=True)
    profile,verified=runtime.original_profile();stage=Path(profile['path'])
    source=runtime.ROOT/'tools/formal-source-junit/SqlMatrixUndoOracle.java'
    java=Path('D:/Java/jdk-17.0.12/bin/java.exe')
    env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp')
    for key in ['JAVA_TOOL_OPTIONS','JDK_JAVA_OPTIONS','_JAVA_OPTIONS']:env.pop(key,None)
    commands=[]
    def command(label,argv):
        result=subprocess.run(list(map(str,argv)),cwd=work,env=env,capture_output=True,timeout=120,creationflags=subprocess.CREATE_NO_WINDOW)
        (audit/(label+'.stdout')).write_bytes(result.stdout);(audit/(label+'.stderr')).write_bytes(result.stderr)
        commands.append(dict(label=label,argv=list(map(str,argv)),exit_code=result.returncode))
        (audit/'java-undo-commands.json').write_text(json.dumps(commands,indent=2)+'\n',encoding='utf-8')
        assert result.returncode==0,(label,result.stderr[-2000:])
    command('java-version',[java,'-version'])
    inputs=[]
    for case in json.loads((packet/'cases.json').read_bytes()):
        if case['branch_type']!='at':continue
        folder=packet/case['folder']/'observations';dest=data/case['folder'];dest.mkdir(exist_ok=True)
        for path in folder.glob('*.undo.json'):
            shutil.copyfile(path,dest/path.name);inputs.append(dict(path=(dest/path.name).relative_to(data).as_posix(),sha256=sha(path)))
    assert len(inputs)==12
    client_jars,client_proof=verify_client_dependencies()
    (audit/'java-client-dependencies.json').write_text(json.dumps(client_proof,indent=2)+'\n',encoding='utf-8')
    cp=os.pathsep.join([str(work/'classes'),*map(str,client_jars),*[str(stage/row['path']) for row in profile['files'] if row['path'].endswith('.jar') and row['path'].startswith('lib/')],str(runtime.DRIVER)])
    argfile=work/'compile.args'
    argfile.write_text('\n'.join('"'+str(value).replace('\\','/')+'"' for value in ['-encoding','UTF-8','-cp',cp,'-d',work/'classes',source]),encoding='utf-8')
    command('java-undo-compile',[java.with_name('javac.exe'),'@'+str(argfile)])
    runfile=work/'run.args'
    runfile.write_text('\n'.join('"'+str(value).replace('\\','/')+'"' for value in ['-Duser.timezone=UTC','-Djava.io.tmpdir=D:/Temp','-Duser.home='+str(work),'-Xlog:class+load=info:file='+(work/'class-load.log').as_posix(),'-cp',cp,'SqlMatrixUndoOracle',data]),encoding='utf-8')
    command('java-undo-run',[java,'@'+str(runfile)])
    shutil.copyfile(argfile,audit/'java-undo-compile.args');shutil.copyfile(runfile,audit/'java-undo-run.args')
    proof=json.loads((data/'java-oracle.json').read_bytes());assert len(proof['cases'])==12
    classes=(work/'class-load.log').read_text(encoding='utf-8')
    loaded=[line for line in classes.splitlines() if 'org.apache.seata.rm.datasource.undo.parser.JacksonUndoLogParser source:' in line]
    assert len(loaded)==1 and '/seata-rm-datasource-2.5.0.jar' in loaded[0].replace('\\','/')
    target=audit/'java-undo';shutil.copytree(data,target,dirs_exist_ok=True)
    shutil.copyfile(work/'class-load.log',audit/'java-undo-class-load.log')
    shutil.copyfile(source,audit/source.name)
    classfile=work/'classes/SqlMatrixUndoOracle.class';shutil.copyfile(classfile,audit/classfile.name)
    result=dict(status='ORIGINAL_TC250_JAVA_UNDO_SEMANTICS_VERIFIED',cases=12,inputs=inputs,source_sha256=sha(source),class_sha256=sha(classfile),parser_source=loaded[0],libraries=profile['files'],runtime_transactions_repeated=False,full_matrix_complete=False,whole_plan_complete=False)
    (audit/'java-undo-validation.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return dict(status=result['status'],cases=12)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('packet',type=Path);parser.add_argument('audit',type=Path);args=parser.parse_args();print(json.dumps(run(args.packet,args.audit)))
