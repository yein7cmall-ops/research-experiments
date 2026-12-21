from extract import ROOT,sha,stable,get,emit,load
from reported import reporter_only,AttributionMemory
from collect_write import exercise
from memory2b import Memory,MiniCPM
from write_guard import GuardedMemory
from learn_write import score,paired
from collections import deque
import sys,time,hashlib,gzip
def doit(q,reads):
    events=deque(reads)
    def call(x):
        m=events.popleft();assert m['q']==x;return m['response']
    with AttributionMemory(':memory:',call) as db:
        db.set_permission('case',True)
        out=db.propose('case','slot','ok',q,auto_commit=True)
        assert not events
        v=out['detail'];assert v['tokens']==sum(e['response']['tokens'] for e in reads)
        assert (db.get('case','slot') is not None)==(v['action']=='WRITE')
        return v['action']
def execute():
    root=ROOT
    for k,h in get(root/'special_lock.json').items():assert sha(root/k)==h
    manifest=get(root/'special_manifest.json')
    assert manifest['input']==sha(root/'special_input.json') and manifest['program']==sha(root/'special_lock.json')
    lock=stable(root/'special_predlock.json',dict(driver=sha(__file__),manifest=sha(root/'special_manifest.json')))
    rows=get(root/'special_input.json');net=MiniCPM();out=[];cache=root/'special_cache';cache.mkdir(exist_ok=True)
    for j,r in enumerate(rows,1):
        uid=r['id'];q=r['q'];p=cache/(uid+'.json')
        if not p.exists():
            reads=[];v=exercise(Memory,uid,q,reads,model=net)
            special=doit(q,reads);guard=exercise(GuardedMemory,uid,q,reads)['action']
            stable(p,dict(id=uid,lock=lock,base=v['action'],special=special,guard=guard,reads=reads))
            time.sleep(.025)
        rec=get(p);assert rec['id']==uid and rec['lock']==lock;out.append(rec)
        if j%48==0:print(j,'cases',flush=True)
    digest=emit(root/'special_predictions.json.gz',out)
    stable(root/'special_sealed.json',dict(hash=digest,n=len(out),lock=lock))
def grade(root=ROOT):
    for k,h in get(root/'special_lock.json').items():assert sha(root/k)==h
    manifest=get(root/'special_manifest.json')
    assert manifest['gold']==sha(root/'special_gold.json') and manifest['input']==sha(root/'special_input.json')
    gold=get(root/'special_gold.json');inputs=get(root/'special_input.json')
    pred=root/'special_predictions.json.gz';rows=[]
    assert get(root/'special_sealed.json')['hash']==hashlib.sha256(gzip.decompress(pred.read_bytes())).hexdigest()
    for rec,r in zip(load(pred),inputs,strict=True):
        uid=r['id'];q=r['q'];assert rec['id']==uid
        data=rec['reads'];base=exercise(Memory,uid,q,data);v=doit(q,data)
        guard=exercise(GuardedMemory,uid,q,data)['action']
        assert rec['special']==v and rec['guard']==guard and rec['base']==base['action']
        assert (v=='ASK' and base['action']=='WRITE') or v==base['action']
        rows.append(dict(id=uid,q=q,lang=q['lang'],**gold[uid],base=base['action'],guard=guard,special=v,
                         tokens=base['tokens'],calls=len(data),rule=['different_reported_subject'] if v!=base['action'] else None))
    def summary(rs):
        return {k:score(rs,k) for k in ('base','guard','special')}
    data=dict(rows=rows,totals=summary(rows),by_kind={v:summary([r for r in rows if r['kind']==v]) for v in sorted({r['kind'] for r in rows})},
              by_lang={v:summary([r for r in rows if r['lang']==v]) for v in ('zh','en')},comparisons={'special':paired(rows,'base','special')})
    print(data['totals'],data['comparisons'],flush=True)
    stable(root/'special_results.json',data)
if __name__=='__main__':
    if 'verify' not in sys.argv:execute()
    grade()
