"""Replay frozen project inputs through the actual connector and SQLite state transitions.
No labels are read. This is not a new independently authored test set.
"""
import sys,time,math,json,hashlib,gzip
from pathlib import Path
from sample import lock,sha_file,here,work,old,get,h
app=here/'product';sys.path.insert(0,str(app))
from memory2b import MiniCPM,Memory,normalize,decide,preflight
from memory2b.scope import independent
from memory2b.risk import normal,name_match,softmax
from memory2b.local import prompt
data=old/'third/data/split'
def load(f):
    with gzip.open(f,'rt',encoding='utf8') as stream:return [json.loads(line) for line in stream]
def raw_act(z,cond):
    _,tag,gap=softmax(z['scores'])
    return 'ASK' if tag=='U' or (tag==cond and gap<.10) else ('WRITE' if tag==cond else 'CANCEL')
def make(x):
    labels=x['alias'];who=[i for i,group in enumerate(labels) if any(name_match(normal(s)).match(normal(x['h'])) for s in group)]
    assert len(who)==1;ix=who[0]
    lang=x['lang'];arrays=[labels[ix],labels[1-ix]]
    target=next(s for s in arrays[0] if name_match(normal(s)).match(normal(x['h'])))
    other=arrays[1][0 if lang=='zh' else -1]
    e=x['e'];split='；' if '；' in e else '; '
    chunks=e.split(split);assert len(chunks)==2
    evidence=[chunks[0]+split[0],chunks[1]]
    q=dict(target=target,other=other,aliases=arrays,claim=x['h'],lang=lang,sentences=evidence)
    raw=dict(target=target,other=other,claim=x['h'],lang=lang,sentences=[e])
    return q,raw
def key(q):return h(prompt(q))
def run():
    inputs=data/'input.jsonl.gz';assert sha_file(inputs)==get(data/'raw.json')['config']['files']['input']
    rows=load(inputs);assert len(rows)==2304
    plan=lock(here/'scope_plan.json',dict(code=sha_file(Path(__file__)),source=sha_file(inputs),
        methods='full native compact call with historical text; aliases with full clauses; protected on the same normalized call; full memory from separately named records, stop on opaque linkage. Both trigger directions. Replay from SQLite with 2B scoring cache. Never compare event counts as independent conversations.',
        program={p.name:sha_file(p) for p in (app/'memory2b').iterdir() if p.is_file()}))
    unique={};layout={}
    for x in rows:
        q,raw=make(x);full=normalize(q);scoped,reason=independent(q)
        for item in (raw,full,scoped):unique[key(item)]=item
        layout[x['id']]={'raw':key(raw),'normalized':key(full),'isolated':key(scoped),'reason':reason}
    print('program locked',plan,'distinct prompts',len(unique),flush=True)
    order=sorted(unique);net=MiniCPM();results={};begin=time.monotonic()
    for i in range(0,len(order),96):
        if (here/'STOP').exists():raise InterruptedError
        ids=order[i:i+96];file=here/'scope_batch'/('%04d.json'%i);file.parent.mkdir(exist_ok=True)
        if not file.exists():
            scores=net.predict_many([unique[k] for k in ids],batch_size=12)
            lock(file,dict(plan=plan,records=dict(zip(ids,scores,strict=True))))
        part=get(file);assert part['plan']==plan and set(part['records'])==set(ids)
        results.update(part['records'])
        if i%384==0:print('2B scored',len(results),'of',len(order),round(time.monotonic()-begin,1),flush=True)
        time.sleep(.20)
    lock(here/'scope_logits.json',dict(plan=plan,results=results))
    ncommit=nwithdraw=calls=0;preds=[]
    def reader(q):
        nonlocal calls
        calls+=1;return results[key(q)]
    with Memory(':memory:',reader) as mem:
        for x in rows:
            id=x['id'];q,raw=make(x);full=normalize(q);isolated,reason=independent(q)
            s='simulation/'+id;mem.set_permission(s,True)
            for i,src in enumerate(q['sentences']):mem.remember(s,'fact'+str(i),src)
            mem.remember(s,'untouched','kept')
            trigger='T' if x['rule'][0]=='WRITE' else 'F'
            z=reader(raw);a=reader(full)
            record={'id':id,'trigger':trigger,'reason':reason,'keys':layout[id],'dest':x['target'],
                    'full':[raw_act(z,trigger),z['tokens']],'alias':[raw_act(a,trigger),a['tokens']]}
            for isolated_flag,tag in [(False,'guard'),(True,'memory')]:
                r=mem.from_memory(s,x['target'],'checked',sources=['fact0','fact1'],other=q['other'],target=q['target'],claim=q['claim'],lang=q['lang'],
                   aliases=q['aliases'],separate_records=isolated_flag,write_when=trigger,request_id=tag,auto_commit=True)
                got=mem.get(s,x['target']);act='WRITE' if r['action']=='COMMITTED' else r['action']
                assert (got is not None)==(act=='WRITE')
                if got is not None:
                    assert got['value']=='checked' and got['version']==r['detail']['committed_version'];ncommit+=1
                    assert mem.withdraw(s,x['target'],got['version']) is None;nwithdraw+=1
                assert mem.get(s,'untouched')['value']=='kept'
                record[tag]=[act,r['detail']['tokens'],r['detail']['reason']]
            preds.append(record)
    print('Finished',len(preds),ncommit,nwithdraw,len(results),round(time.monotonic()-begin,1))
    lock(here/'scope_predictions.json',dict(plan=plan,logits=sha_file(here/'scope_logits.json'),records=preds,counts=dict(calls=calls,commit=ncommit,withdraw=nwithdraw)))
if __name__=='__main__':run()
