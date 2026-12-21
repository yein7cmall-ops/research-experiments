"""Score final policies with frozen raw 2B readouts. Check that packaging hasn't altered behavior."""
from run_scope import *
import collections,gzip
from memory2b import assess
from memory2b.scope import target_check
def record(d):return {k:d.get(k) for k in ['action','tokens','reason','calls','check_tokens','gap','second_gap','second_tag','model_action']}
def run():
    records=[];changes=collections.Counter()
    dataset=load(data/'input.jsonl.gz');labels=load(data/'gold.jsonl.gz')
    old_results=get(here/'scope_predictions.json')['records'];cache=get(here/'scope_logits.json')['results'];legacy=get(here/'legacy_results.json')
    cache.update(legacy['extra'])
    seq=[]
    for x,j,p in zip(dataset,labels,old_results,strict=True):
        assert x['id']==j['id']==p['id']
        q,raw=make(x);item=normalize(q)
        choice,why=independent(item)
        assert why==p['reason'] and key(choice)==p['keys']['isolated']
        ex=[]
        def read(view):
            k=key(view);ex.append(k)
            assert k in cache,k
            return cache[k]
        s='fixture'
        with Memory(':memory:',read) as mem:
            mem.set_permission(s,True)
            for i,text in enumerate(q['sentences']):mem.remember(s,'source'+str(i),text)
            mem.remember(s,'spare','survives')
            z=mem.from_memory(s,x['target'],'checked',sources=['source0','source1'],target=q['target'],other=q['other'],claim=q['claim'],lang=q['lang'],aliases=q['aliases'],write_when=p['trigger'],separate_records=True,auto_commit=True)
            v=mem.get(s,x['target'])
            assert bool(v)==(z['detail']['action']=='WRITE')
            if v:
                a=mem.get(s,'source0');b=mem.get(s,'source1')
                mem.withdraw(s,'source0',a['version']);mem.withdraw(s,'source1',b['version'])
                assert mem.get(s,x['target']) is None and mem.get(s,'spare')['value']=='survives'
            t=legacy['data'][x['id']]
            seq.append(dict(id=x['id'],group=j['group'],correct=j['wanted'][0],lang=j['hl'],eLanguage=j['el'],query=q,trigger=p['trigger'],condition=choice,reads=ex,
                  full=p['full'],previous=[t['action'],t['tokens']],final=[z['detail']['action'],z['detail']['tokens']],why=why))
            changes[(p['memory'][0],z['detail']['action'])]+=1
    lock(here/'final_scope.json',seq);print('Scoped decisions',len(seq),changes)
    from recheck import get_sets
    passes=get(here/'recheck_new.json')['extra'];classic={};interactive=get(here/'recheck_scores.json')['records']
    for name,items in get_sets():
        rows=[]
        for oldreq,stored in zip(items,interactive[name],strict=True):
            uid,q,z=oldreq;assert uid==stored['id'] and stored['primary']==z
            def extra(v):return passes[key(v)]
            before=decide(q,z,policy='prior')
            after=assess(q,extra,initial=z)
            if after['calls']==2:
                k=key(target_check(q)[0]);assert stored['secondary']==passes[k]
            rows.append(dict(id=uid,before=record(before),after=record(after)))
        classic[name]=rows
        print(name,len(rows),sum(z['after']['action']!=z['before']['action'] for z in rows))
    lock(here/'final_classic.json',classic)
    for x,y in zip(get(here/'release_input.json'),get(here/'release_predictions.json')['records'],strict=True):
        assert x['id']==y['id']
        q=x['q'];calls=collections.deque(y['reads'])
        def replay(z):
            a=calls.popleft();assert z==a['q'];return a['response']
        out=assess(q,replay);assert not calls
        assert all(y['decision'].get(k)==v for k,v in out.items() if k!='question' or not y['decision'].get('requires_resubmit'))
    print('Release queries all verified')
if __name__=='__main__':run()
