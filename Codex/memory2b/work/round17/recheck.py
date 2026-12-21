"""Pair full and target-only views. Get any missing scores from the shipped reader, independently of labels."""
from pathlib import Path
import sys,json,time,hashlib
from sample import here,work,h,get,lock,sha_file,now
sys.path.insert(0,str(here/'product'))
from memory2b import Memory,MiniCPM,normalize,decide,assess
from memory2b.scope import target_check,independent
from memory2b.local import prompt
def key(q):return h(prompt(q))
def masked(row):return normalize({k:row[k] for k in ('target','other','claim','lang','sentences')})
def get_sets():
    archive=get(here/'memory_inputs.json');blind_refs={r['id']:masked(r) for r in archive}
    old=get(here/'live_predictions.json')['results']
    for name,prior in [('interactive',get(here/'live_single.json')['results']),('archive',old['archive120']),('development',old['development360'])]:
        if name=='development':
            reqs={k:normalize(x) for file in [work/'round16/requests.json',work/'round16/validation/requests.json'] for k,x in get(file)}
        else:reqs=blind_refs
        items=[(r['id'],reqs[r['id']],r['read']) for r in prior];yield name,items
    logits=get(here/'transfer_logits.json');transfer=[(x['id'],x['q'],logits[key(x['q'])]) for x in get(here/'new_inputs.json')]
    yield 'transfer',transfer
def run():
    folder=here/'product/memory2b'
    plan=lock(here/'recheck_plan.json',dict(runtime={k:sha_file(folder/k) for k in ('store.py','scope.py','gate.py','local.py','risk.py','check_cancel.py')},
        code=sha_file(Path(__file__)),method='Only double-check a provisional write. If two explicit facts are separable, score the target separately. Ask on a different verdict with top-two gap >= 0.50. Developmental analyses only; this cutoff was devised after seeing the 864 tests. Reuse the 2B offline scores for exact matches.')),
    plan=plan[0]
    net=MiniCPM()
    extra={};old_extra=get(here/'transfer_logits.json');sets=list(get_sets())
    if (here/'recheck_new.json').exists():
        data=get(here/'recheck_new.json');assert data['plan']==plan;extra=data['extra']
    missing={}
    for name,rows in sets:
        for uid,q,z in rows:
            view,why=target_check(q)
            if why!='independent':continue
            k=key(view)
            if k in old_extra:extra[k]=old_extra[k]
            elif k not in extra:missing[k]=view
    if missing:
        keys=sorted(missing);print('New target-only calls',len(keys),flush=True)
        for start in range(0,len(keys),48):
            chosen=keys[start:start+48]
            predicted=net.predict_many([missing[i] for i in chosen],batch_size=12)
            extra.update(dict(zip(chosen,predicted,strict=True)))
            time.sleep(.12)
    lock(here/'recheck_new.json',dict(plan=plan,extra=extra))
    records={}
    for name,rows in sets:
        captures=[]
        for uid,q,z in rows:
            def lookup(v):
                if key(v)==key(q):return z
                return extra[key(v)]
            d=assess(q,lookup)
            a=decide(q,z,policy='prior')
            assert d['model_action']==a['model_action']
            assert d['action']==a['action'] or (a['action']=='WRITE' and d['action']=='ASK')
            with Memory(':memory:',reader=lookup) as mem:
                mem.set_permission('s',True)
                r=mem.propose('s','result','value',q,auto_commit=True)
                assert ('WRITE' if r['action']=='COMMITTED' else r['action'])==d['action']
                assert (mem.get('s','result') is not None)==(d['action']=='WRITE')
            check=target_check(q)[0] if d.get('calls',0)==2 else None
            captures.append(dict(id=uid,primary=z,secondary=lookup(check) if check else None,scoped=check,prior=a,final=d))
        records[name]=captures
        print(name,len(captures),'checked',sum(x['secondary'] is not None for x in captures),'changes',sum(x['prior']['action']!=x['final']['action'] for x in captures))
    lock(here/'recheck_scores.json',dict(plan=plan,records=records))
if __name__=='__main__':run()
