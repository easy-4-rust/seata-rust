"""Validate original one-way AT maintenance without authorizing XA undo execution."""
def maintenance(frames,resource):
    registrations={row['connection']:row for row in frames if row['code']==103}
    rows=[row for row in frames if row['code']==111]
    for row in rows:
        if not (row['kind']==2 and row['maintenance_direction']=='tc-to-sdk' and row['branch_type']==0 and row['resource']==resource and row['save_days']==7
                and row['connection'] in registrations and registrations[row['connection']]['sequence']<row['sequence']):
            raise ValueError('Original XA channel AT maintenance envelope/identity differs')
    return len(rows)
