"""Real runtime binding, grant and database availability transitions on one owned host PID."""
import time
from java_writer_jdbc_profile_tc import PASSWORD, need, save


def configure(command,sql):
    command('health-account',sql+["CREATE USER 'health_host'@'%' IDENTIFIED BY '"+PASSWORD+"'; GRANT ALL PRIVILEGES ON admission.* TO 'health_host'@'%'; GRANT PROCESS ON *.* TO 'health_host'@'%'"])


def run(version,case,host,address,probe,command,sql,container):
    observations=[]
    def sample(name,status):
        deadline=time.monotonic()+10;rows=[]
        while True:
            need(host.poll() is None,'Health transition replaced host')
            live=probe(address,'/livez');ready=probe(address,'/readyz');metrics=probe(address,'/metrics')
            row=dict(live=live,ready=ready,metrics=metrics,monotonic=time.monotonic());rows.append(row)
            need(live==dict(status=200,body='live\n'),'Database failure changed liveness')
            if ready['status']==status:break
            if time.monotonic()>=deadline:
                save(case/(name+'-failed.json'),dict(pid=host.pid,expected=status,samples=rows))
                raise ValueError('Database readiness did not become '+str(status)+': '+name)
            time.sleep(.1)
        need(ready==dict(status=status,body='ready\n' if status==200 else 'not ready\n'),'Database readiness body differs')
        need('seata_client_ready '+('1' if status==200 else '0')+'\n' in metrics['body'],'Database readiness metric differs')
        need('seata_client_accepting 1\n' in metrics['body'],'Database health started drain')
        need(probe(address,'/readyz','wrong')['status']==401,'Database health bypassed authentication')
        observations.append(dict(name=name,pid=host.pid,samples=rows));save(case/'database-health.json',observations)
    for name,break_sql,restore_sql in [
        ('binding', 'UPDATE seata_rs_at_resource_binding SET jdbc_profile=2 WHERE slot=1','UPDATE seata_rs_at_resource_binding SET jdbc_profile=1 WHERE slot=1'),
        ('permission',"REVOKE SELECT ON admission.* FROM 'health_host'@'%'","GRANT SELECT ON admission.* TO 'health_host'@'%'")]:
        command(version+'-health-'+name+'-change',sql+[break_sql])
        try:sample(name+'-failed',503)
        finally:command(version+'-health-'+name+'-restore',sql+[restore_sql])
        sample(name+'-restored',200)
    command(version+'-health-stop',['docker','stop','--time=5',container],timeout=30)
    try:sample('database-stopped',503)
    finally:
        command(version+'-health-restart',['docker','start',container])
        command(version+'-health-restarted-ready',['docker','exec',container,'mysqladmin','-h127.0.0.1','-uroot','-p'+PASSWORD,'--wait=60','ping'])
    sample('database-restarted',200)
