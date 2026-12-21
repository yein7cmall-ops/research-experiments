"""Compare the earlier official split baseline with this package, preserving its exact evidence string."""
from run_scope import *
from memory2b.local import prompt
def run():
    source=get(data/'sealed.json')['config']
    for k in ('views','pairs'):assert sha_file(data/(k+'.jsonl.gz'))==source['files'][k]
    cached=get(here/'scope_logits.json')['results']
    pairs={q['id']:q for q in load(data/'pairs.jsonl.gz')};view={v['id']:v['route']['scope']['key'] for v in load(data/'views.jsonl.gz')}
    inputs=load(data/'input.jsonl.gz');print(len(inputs),len(pairs))
    additional={};mapping={}
    for row in inputs:
        prev=pairs[view[row['id']]];q,raw=make(row)
        item=dict(raw,sentences=[prev['e']]);assert item['claim']==prev['h']
        code=key(item);mapping[row['id']]=code
        if code not in cached:additional[code]=item
    print('Extra calls for legacy input:',len(additional))
    net=MiniCPM()
    if additional:
        ids=sorted(additional)
        for i in range(0,len(ids),96):
            group=ids[i:i+96];values=net.predict_many([additional[k] for k in group],batch_size=12)
            cached.update(dict(zip(group,values,strict=True)))
    base={}
    for row in inputs:
        code=mapping[row['id']];a=cached[code];arm='T' if row['rule'][0]=='WRITE' else 'F'
        base[row['id']]=dict(action=raw_act(a,arm),key=code,tokens=a['tokens'])
    lock(here/'legacy_results.json',dict(hash=sha_file(data/'views.jsonl.gz'),data=base,extra={k:cached[k] for k in additional}))
    refs=get(here/'memory_inputs.json')
    assert len(refs)==120
    singles=[]
    for j,req in enumerate(refs):
        q=normalize(req);z=net(q);prior=decide(q,z,policy='prior');protected=decide(q,z)
        singles.append(dict(id=req['id'],read=z,prior=prior,protected=protected))
        if j%30==0:print('interactive calls',j+1,flush=True)
    lock(here/'live_single.json',dict(code=sha_file(Path(__file__)),results=singles))
    print('Done.')
if __name__=='__main__':run()
