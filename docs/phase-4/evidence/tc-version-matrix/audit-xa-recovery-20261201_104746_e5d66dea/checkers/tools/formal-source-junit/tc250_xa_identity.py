"""Independent native XA RECOVER identity check for the original branch."""
from verify_tc250_matrix import need


def verify_prepared(raw,xid,branch):
    gtrid=xid.encode('utf-8');bqual=('-'+str(branch)).encode('ascii')
    need(type(branch) is int and branch>0 and len(gtrid)<=64 and len(bqual)<=64,'TC250 XA native identity outside budget')
    expected=b'9752\t'+str(len(gtrid)).encode()+b'\t'+str(len(bqual)).encode()+b'\t0x'+(gtrid+bqual).hex().encode()
    need(raw.replace(b'\r\n',b'\n').strip().lower()==expected.lower(),'TC250 XA native Prepared components differ')
