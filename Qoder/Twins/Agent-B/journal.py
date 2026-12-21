"""Bounded host journal; the FPGA, not the host, commits the learned weights to AT24C64."""
import json,os,tempfile,hashlib
from pathlib import Path
from nvlink import need

def atomic(file,record):
    fd,tmp=tempfile.mkstemp(dir=file.parent,prefix='.b-')
    try:
        with os.fdopen(fd,'w',encoding='utf8') as f:
            json.dump(record,f,ensure_ascii=False,allow_nan=False);f.flush();os.fsync(f.fileno())
        os.replace(tmp,file)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def digest(matrix):return hashlib.sha256(bytes(k for r in matrix for k in r)).hexdigest()

def expected(m,op,bits):
    return [[max(0,min(15,v+(1 if op==2 else -1))) if i!=j and bits>>i&1 and bits>>j&1 else v for j,v in enumerate(r)]for i,r in enumerate(m)]

def checked(h):
    a=h.status();need(a['valid'] and not a['locked'] and a['good']&(1<<a['active']),'EEPROM 无有效存档或包含其他数据，已停止')
    return a['generation'],h.weights()

def finish(h,base,proposal):
    # On interruption the FPGA may be one operation ahead. Reconcile before retrying.
    v,m=checked(h);states=proposal['states'];seen=[i for i,k in enumerate(states) if k==[v,digest(m)]]
    need(bool(seen),'板端代次与事务记录不符，禁止覆盖')
    for n,(op,mask) in enumerate(proposal['ops']):
        if n<max(seen):continue
        h.request(op,mask);v,m=checked(h)
        need([v,digest(m)]==states[n+1],'板端保存后复读不一致；未确认本轮')
    s=proposal['next'];s['nv']={'generation':v,'digest':digest(m)}
    atomic(base/'state.json',s);(base/'pending.json').unlink();return s

def learn(h,base,s,ops):
    need(not (base/'pending.json').exists(),'有待恢复事务')
    gen,m=checked(h)
    if 'nv' in s:need(s['nv']=={'generation':gen,'digest':digest(m)},'板端存档与主机不符；未写入')
    stages=[[gen,digest(m)]];changes=[]
    for op,bitset in ops:
        need(op in (2,3),'非学习操作');after=expected(m,op,bitset)
        if after==m:continue
        m=after;gen+=1;stages.append([gen,digest(m)]);changes.append([op,bitset])
    proposal={'states':stages,'ops':changes,'next':s}
    atomic(base/'pending.json',proposal)
    return finish(h,base,proposal)

def resume(h,base):
    p=base/'pending.json';need(p.exists(),'没有待恢复事务');r=json.loads(p.read_bytes())
    need(len(r['states'])==len(r['ops'])+1 and len(r['ops'])<=2 and all(op in (2,3) for op,bits in r['ops']),'未识别的恢复记录')
    return finish(h,base,r)
