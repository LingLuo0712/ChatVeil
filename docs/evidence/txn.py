# Standalone experiment. All identities, offsets and approval decisions are simulated.
from guard import guard
import sqlite3 as sql, os,tempfile,secrets,hmac,json,time
from concurrent.futures import ThreadPoolExecutor
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
guard()
def pack(*v):return json.dumps(v,separators=(',',':')).encode()
with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp:
    path=tmp+'/test'
    db=sql.connect(path)
    db.executescript("""
    create table vault(id integer primary key autoincrement,typ,tag unique,nonce unique,ct);
    create table msgs(mid primary key,masked);
    create table occurrences(mid,slot,id,primary key(mid,slot));
    create table grants(req primary key,agent,chat,dest,expiry,selection,state);
    """)
    lib=secrets.token_hex(16); idx=secrets.token_bytes(32)
    key=AESGCM.generate_key(bit_length=256); aes=AESGCM(key)
    def ingest(mid,person,fail=''):
        with db:
            if db.execute('select 1 from msgs where mid=?',(mid,)).fetchone():return
            if fail=='model':raise RuntimeError()
            fields=[('姓名',person or 'unknown-'+str(mid),'林星禾'),('电话','','13800000000')]
            masked=[]
            for slot,(typ,ref,raw) in enumerate(fields):
                tag=hmac.digest(idx,pack(lib,typ,ref,raw),'sha256')
                row=db.execute('select id from vault where tag=?',(tag,)).fetchone()
                if row:i=row[0]
                else:
                    nonce=secrets.token_bytes(12)
                    i=db.execute('insert into vault(typ,tag,nonce) values(?,?,?)',(typ,tag,nonce)).lastrowid
                    if fail=='crypto':raise RuntimeError()
                    ct=aes.encrypt(nonce,raw.encode(),pack(lib,typ,i))
                    db.execute('update vault set ct=? where id=?',(ct,i))
                db.execute('insert into occurrences values(?,?,?)',(mid,slot,i))
                masked.append('「%s%02d」'%(typ,i))
                if fail=='interrupt':raise RuntimeError()
            db.execute('insert into msgs values(?,?)',(mid,'🌙 联系'+masked[0]+'，电话'+masked[1]+'。'))
            if fail=='crash':os._exit(17)
    def snap():
        return [db.execute('select * from '+t+' order by rowid').fetchall() for t in ('vault','msgs','occurrences')]
    ingest(1,'A');before=snap()
    for f in ('model','crypto','interrupt'):
        try: ingest(2,'B',f)
        except RuntimeError:pass
        else:raise AssertionError()
        assert snap()==before
    db.close()
    pid=os.fork()
    if not pid:
        db=sql.connect(path);ingest(2,'B','crash');os._exit(1)
    assert os.waitpid(pid,0)[1]==17*256
    db=sql.connect(path);assert snap()==before
    print('PASS simulated model/crypto/interruption rollback and uncommitted child exit')
    ingest(2,'B');ingest(3,'A');ingest(4,None);ingest(5,None)
    saved=snap();db.close();db=sql.connect(path)
    for i in range(1,6): ingest(i,'A')
    assert saved==snap()
    vault,msgs,occ=saved
    assert [i for m,s,i in occ]==[1,2,3,2,1,2,4,2,5,2]
    assert len(vault)==len(set(v[3] for v in vault))==5
    assert msgs[0][1]=='🌙 联系「姓名01」，电话「电话02」。'
    print('PASS reopen/replay, 5 messages, 10 occurrences, 5 unique mappings/nonces, same name separated')
    def read(c,i,library=lib):
        typ,n,ct=c.execute('select typ,nonce,ct from vault where id=?',(i,)).fetchone()
        return aes.decrypt(n,ct,pack(library,typ,i)).decode()
    assert all(read(db,i)==('林星禾' if s==0 else '13800000000') for m,s,i in occ)
    for mode in ['library','tamper','swap']:
        try:
            with db:
                if mode=='tamper': db.execute('update vault set ct=? where id=1',(vault[0][-1][:-1]+bytes([vault[0][-1][-1]^1]),))
                if mode=='swap': db.execute('delete from vault where id=3'); db.execute('update vault set nonce=?,ct=? where id=1',vault[2][-2:])
                read(db,1,'new' if mode=='library' else lib)
        except InvalidTag:pass
        else:raise AssertionError()
    print('PASS exact UTF-8 field recovery, reject different library, altered ciphertext and swapped rows')
    binding=('agentA','chatA','destA')
    pick=((1,0,1),)
    def grant(r,selection=pick,ttl=60,state='approved'):
        assert all(v in occ for v in selection)
        with db: db.execute('insert into grants values(?,?,?,?,?,?,?)',(r,*binding,time.time()+ttl,pack(selection),state))
    grant('r');grant('expired',ttl=-1);grant('refused',state='denied');grant('none',());grant('race',((1,0,1),(1,1,2)))
    ingest(6,'A')
    reads=[]
    def redeem(req,sel=pick,who=binding):
        c=sql.connect(path)
        try:
            with c:
                if not sel or c.execute("""update grants set state='used' where req=? and agent=? and chat=?
                 and dest=? and expiry>? and selection=? and state='approved'""",(req,*who,time.time(),pack(sel))).rowcount!=1:return None
                out=[]
                for m,s,i in sel:
                    assert c.execute('select id from occurrences where mid=? and slot=?',(m,s)).fetchone()==(i,)
                    reads.append(i);out.append(read(c,i))
                return out
        finally:c.close()
    for r in ['absent','expired','refused','none']:assert redeem(r) is None
    for k in range(3): assert redeem('r',who=binding[:k]+('other',)+binding[k+1:]) is None
    for sel in [(),((6,0,1),),((1,1,2),),pick+((1,1,2),)]:assert redeem('r',sel) is None
    assert not reads
    assert redeem('r')==['林星禾'] and redeem('r') is None and reads==[1]
    with ThreadPoolExecutor(8) as pool:
        results=list(pool.map(lambda _:redeem('race',((1,0,1),(1,1,2))),range(8)))
    assert results.count(None)==7 and reads==[1,1,2]
    print('PASS binding, reject empty/expired/denied/missing/expanded/future, one-shot, 1 of 8 concurrent redemptions')
    db.close()
