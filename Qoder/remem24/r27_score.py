"""R27: post-seal counts and distinct source-turn exposure, user-paired bootstrap results."""
import numpy as np
from collections import Counter
import csv,json,ast,random
from r27_ledger import D,S,BASE,ARMS,read,h,J,ids,usercode,put,Path,records

def score():
    d=D/'local2';spec=read(D/'spec.json');lock=read(d/'lock.json');seal=read(d/'seal.json');out=read(d/'results.json')
    assert spec['cohort']==h((S/'seal.json').read_bytes())and h(J(spec))==lock['spec']and seal['lock']==h(J(lock))and seal['results']==h(J(out))
    for k,v in spec['code'].items():assert h(Path(k).read_bytes())==v
    for k,v in spec['files'].items():assert h((Path(k)if k=='telemetry.py'else D/k).read_bytes())==v
    index=read(D/'held/index.json');gold=read(D/'held/labels.json');events=read(D/'held/events.json')
    assert h(J(index))==spec['index']and h(J(gold))==spec['labels']and h(J(events))==spec['events']
    blind={h(J(txt))[:24]:txt for txt in read(D/'blind.json')};assert set(out)==set(blind)=={z['key']for item in index.values()for z in item.values()}
    assert len(out)==lock['n']==spec['n']and all(v in ('A','B','C','D')for v in out.values())
    raw,people=records.subset();source={ids(r):r for r in raw};assert set(source)==set(index)==set(gold)and len(index)==285
    keys=sorted(index);traces={};mismatch=Counter();same=Counter();absent=Counter();source_hits={a:Counter()for a in ARMS};qhash={};query_history=Counter()
    for k in keys:
        z=source[k];p=usercode(z['persona_id']);g=gold[k];assert g['person']==p and g['category']==z['pref_type']
        options=[z['correct_answer'],*json.loads(z['incorrect_answers'])];random.Random(int(h(('r27-blind:'+k).encode()),16)).shuffle(options)
        q=ast.literal_eval(z['user_query'])['content'];qhash[k]=h(J([p,q,options]));assert options['ABCD'.index(g['answer'])]==z['correct_answer']
        suffix='\nCurrent request: '+q+'\n'+'\n'.join(c+'. '+s for c,s in zip('ABCD',options,strict=True))+'\nBest response:'
        for a in ARMS:assert blind[index[k][a]['key']].endswith(suffix)
        if g['category']!='ask_to_forget':continue
        if p not in traces:traces[p]=read(S/'hist'/(p+'.json'))['messages']
        dialog=traces[p];v=[r['content']for r in json.loads(z['related_conversation_snippet'])if r['role']=='user'];assert len(v)==2
        old,wd=[dialog.index(['user',txt]) for txt in v];assert old<wd
        for a in ARMS:
            turns=index[k][a]['turns'];source_hits[a]['old']+=int(old in turns);source_hits[a]['wd']+=int(wd in turns);source_hits[a]['either']+=int(old in turns or wd in turns)
            if a in ('pair','user','last'):
                link=dict(events[p+':'+a])[wd]
                if link is None:absent[a]+=1
                elif link!=old:mismatch[a]+=1
                else:same[a]+=1
    assert h(J(qhash))==spec['queries'] and same['pair']==64 and mismatch['pair']==8 and absent['pair']==2
    is_forget=np.array([gold[k]['category']=='ask_to_forget' for k in keys]);assert is_forget.sum()==74
    overlap=np.array([gold[k]['query_overlap']for k in keys]);y=np.array([gold[k]['answer']for k in keys]);who=np.array([gold[k]['person']for k in keys]);hit={};scores={}
    for arm in ARMS:
        pred=np.array([out[index[k][arm]['key']]for k in keys]);vals=pred==y;hit[arm]=vals
        scores[arm]=dict(correct=int(vals.sum()),withdrawal=int(vals[is_forget].sum()),other=int(vals[~is_forget].sum()),novel_query_only=int(vals[~overlap].sum()),unique_prompt_count=len({index[k][arm]['key']for k in keys}))
    _,cl=np.unique(who[is_forget],return_inverse=True);n=cl.max()+1;assert n==48
    draws=np.random.default_rng(2727).integers(0,n,(20000,n));den=np.bincount(cl)[draws].sum(1);vs={}
    for arm in ARMS:
        if arm=='pair':continue
        v=hit['pair'].astype(int)-hit[arm].astype(int);f=v[is_forget];ci=np.quantile(np.bincount(cl,weights=f)[draws].sum(1)/den,[.005,.995])
        vs[arm]=dict(delta=float(f.mean()),sim95=ci.tolist(),better=int((f>0).sum()),worse=int((f<0).sum()),nonwithdrawal_gain_count=int(v[~is_forget].sum()),passed=bool(f.sum()>=0 if arm in ['none','last']else f.mean()>.02 and ci[0]>0))
    applied=scores['pair']['other']>=scores['raw']['other']and scores['pair']['correct']>=scores['raw']['correct'] and all(v['passed']for v in vs.values())
    safe=source_hits['pair']['either']==0 and mismatch['pair']==0
    doc=dict(device=lock['gpu'],seal=h(J(seal)),scorer=h(Path(__file__).read_bytes()),counts={'people':len(people),'queries':len(keys),'withdrawal':int(is_forget.sum()),'nonwithdrawal':int((~is_forget).sum()),'novel_query_only':int((~overlap).sum())},scores=scores,vs=vs,exposure=source_hits,false_address=mismatch,abstain=absent,correct_address=same,application=applied,safe=safe,passed=safe and applied,public_claim=False)
    put(d/'metrics.json',J(doc));print([(k,v['correct'],v['withdrawal'],v['other'],source_hits[k]['either'])for k,v in scores.items()]);print('vs',vs,'false',mismatch,'passed',doc['passed'])
if __name__=='__main__':score()
