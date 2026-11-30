import copy,json
from pathlib import Path
root=Path('E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation')
seed=[[1,12,'one'],[2,20,'two'],[3,None,None],[4,40,'four']]
cases=[]
def add(name,sql,params,row,value,delete=False):
    expected=copy.deepcopy(seed)
    if delete:expected=[r for r in expected if r[0]!=row]
    else:next(r for r in expected if r[0]==row)[1]=value
    cases.append(dict(id='func_'+name,sql=sql,params=params,expected=expected))
t='sql_matrix_records'
add('ceil_negative',f'UPDATE {t} SET v=CEIL(-v/5) WHERE id=1',[],1,-2)
add('ceiling_positive',f'UPDATE {t} SET v=CEILING(v/5) WHERE id=1',[],1,3)
add('floor_negative',f'UPDATE {t} SET v=FLOOR(-v/5) WHERE id=1',[],1,-3)
add('sign_zero',f'UPDATE {t} SET v=SIGN(v-12) WHERE id=1',[],1,0)
add('sign_negative',f'UPDATE {t} SET v=SIGN(-v) WHERE id=2',[],2,-1)
add('sign_null',f'UPDATE {t} SET v=COALESCE(SIGN(v),?) WHERE id=?',[7,3],3,7)
add('round_one',f'UPDATE {t} SET v=ROUND(v/5) WHERE id=1',[],1,2)
add('round_scale',f'UPDATE {t} SET v=ROUND(v,?) WHERE id=?',[-1,1],1,10)
add('truncate_negative',f'UPDATE {t} SET v=TRUNCATE(-v/5,0) WHERE id=1',[],1,-2)
add('truncate_scale',f'UPDATE {t} SET v=TRUNCATE(v,?) WHERE id=?',[-1,1],1,10)
add('nullif_equal',f'UPDATE {t} SET v=NULLIF(v,?) WHERE id=?',[12,1],1,None)
add('nullif_different',f'UPDATE {t} SET v=NULLIF(v,?)+? WHERE id=?',[11,1,1],1,13)
add('nullif_null',f'UPDATE {t} SET v=COALESCE(NULLIF(v,?),?) WHERE id=?',[0,19,3],3,19)
add('changed_predicate',f'UPDATE {t} SET v=ROUND(v,?) WHERE CEIL(v/?)=?',[-1,5,3],1,10)
add('delete_sign',f'DELETE FROM {t} WHERE SIGN(v-?)=? AND FLOOR(id/?)=?',[21,-1,1,2],2,None,True)
add('nested_alias',f'UPDATE {t} a SET v=ROUND(CEILING(a.v/?)+TRUNCATE(?,?),?) WHERE a.id=?',[5,17,-1,0,1],1,13)
bad=['CEIL()','CEIL(v,0)','CEILING()','CEILING(v,0)','FLOOR()','FLOOR(v,0)','SIGN()','SIGN(v,0)',
    'ROUND()','ROUND(v,0,1)','TRUNCATE(v)','TRUNCATE(v,0,1)','NULLIF(v)','NULLIF(v,0,1)',
    'other.ROUND(v)','`ROUND`(v)','ROUND(DISTINCT v)','ROUND(ALL v)','ROUND(*)','ROUND(v) OVER ()',
    'ROUND(v ORDER BY id)','ROUND(v) FILTER (WHERE id=1)','NULLIF(v,SLEEP(1))','ROUND((SELECT 1))','CEIL(v TO DAY)','FLOOR(v TO YEAR)']
nomatch=[dict(sql=f'UPDATE {t} SET v=999 WHERE CEIL(v/5)=999',params=[]),
    dict(sql=f'DELETE FROM {t} WHERE NULLIF(v,v) IS NOT NULL',params=[]),
    dict(sql=f'UPDATE {t} SET note=? WHERE ROUND(v,?)=?',params=['never',0,999]),
    dict(sql=f'DELETE FROM {t} WHERE FLOOR(id/?)>?',params=[1,99])]
value=dict(seed=seed,accepted=cases,rejected=[f'UPDATE {t} SET v={s} WHERE id=1' for s in bad],
    execution_rejected=[f'UPDATE {t} SET id=CEIL(9) WHERE id=1'],no_match=nomatch)
assert len(cases)==16 and len(bad)==26
(root/'crates/seata_db_mysql/tests/data/mysql_numeric_function_matrix.json').write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
