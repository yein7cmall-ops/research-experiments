"""Multi-value candidate retrieval and learned confidence. No answer files or oracle dependencies."""
from .common import *
set_local(1)
from .linker import Corpus,unpack,alias_options,normalize,load_public,fold
from collections import defaultdict,Counter
from math import log
from dataclasses import dataclass
import statistics,math,numpy as np
VROOT=OUT/'multivalue'
SETTINGS=['scale_anchor_free','scale']
def filt(form):return form.rstrip('. ')
def aliases(name):return {filt(v):k for v,k in alias_options(name).items()}
def uniq(seq):
    seen=set()
    return [x for x in seq if x not in seen and not seen.add(x)]
def covariates(c,rel,person,ids,bm):
    """Observable evidence only. No use of fact order, hashed IDs, or cross-track features."""
    if not ids:return []
    records=c.docs
    st=c.lookup.get((rel,person),[])
    when=records[st[0]].year if st else None
    cutoff=max((records[i].year for i in ids))
    minutes=defaultdict(list);by_name=defaultdict(list);events=Counter();values=Counter()
    for i in ids:
        r=records[i];minutes[r.value].append(i);by_name[r.name].append(i);events[r.year]+=1;values[r.value]+=1
    forms=aliases(person)
    result=[];bm_ranks={idx:j for j,idx in enumerate(bm)}
    total_values=len(values)
    for rank,i in enumerate(ids):
        r=records[i];m=filt(r.name);val=r.value
        kind=forms.get(m,'unknown');group=minutes[val];name_ids=by_name[r.name]
        rivals={k for k in c.names.get((rel,r.name),set()) if k not in (person,r.name)}
        rival_seen=[z for z in rivals if c.lookup[rel,z][0]<=i]
        alt_full=sum(any(records[j].value==val for j in c.lookup[rel,z]) for z in rivals)
        current_years={records[j].year for j in group};forms_value={records[j].name for j in group}
        recent_value=max(current_years)
        candidates_after=sum(records[j].year>r.year for j in ids)
        recent_full=[records[j].year for j in st if records[j].value==val]
        prior_names={records[j].name for j in ids if records[j].year<r.year}
        f=[int(m==filt(person)),int(r.name==person),int(st and i==st[0] or False),
           when is not None,0 if when is None else r.year-when, int(r.year==cutoff),cutoff-r.year,
           log(1+candidates_after),log(1+len(rival_seen)),log(1+len(rivals)),int(not rival_seen),log(1+alt_full),
           log(1+len(group)),log(1+len(name_ids)),log(1+len(ids)),log(1+total_values),len(person.split()),len(r.name.split()),
           len(r.name)/max(len(person),1),r.year-min(current_years),recent_value-r.year,int(recent_value==cutoff),
           int(len(recent_full)>0),log(1+len(recent_full)),log(1+len(forms_value)),int(r.name in prior_names),
           log(1+len(current_years)),log(1+events[r.year]),log(1+bm_ranks.get(i,200)),log(1+len(prior_names)),
           int(any(records[j].name!=r.name for j in group)),int(any(records[j].year==r.year-1 for j in group)),
           log(1+sum(records[j].year>r.year and records[j].value!=val for j in ids))]
        f+=[kind==z for z in ('initial','drop','last','first','exact')]
        f+=[rel==k for k in ('P102','P108','P127','P286','P39','P488','P54','P6','P69')]
        result.append(list(map(float,f)))
    return result
def build(track,split,folder=ST):
    seq,questions=load_public(track,split,folder)
    start=time.monotonic();c=Corpus(seq);ready=time.monotonic()
    index=defaultdict(list)
    for r in c.docs:index[r.rel,filt(r.name)].append(r.i)
    items=[]
    for q,text in questions:
        rel,who,_=unpack(text,True);names=aliases(who)
        cand=sorted({i for k in names for i in index.get((rel,k),[])},reverse=True)
        bm=c.bm(text,80)
        previous=[i for i in cand if not c.lookup[rel,who] or i>=c.lookup[rel,who][0]]
        f=covariates(c,rel,who,cand,bm)
        items.append(dict(id=q,part=fold(text),cand=cand,before_cut=previous,bm=bm,features=f,rel=rel,query=text))
    return c,items,dict(ready_s=ready-start,features_s=time.monotonic()-ready,total_slots=len(seq),n=len(items),
                        unmatched=sum(not r.rel for r in c.docs),unparsed_query=sum(not x['rel'] for x in items))
def training(group,corp,labels):
    x=[];y=[];w=[]
    for r in group:
        if r['part']!='fit':continue
        truth=labels[r['id']][1]
        for i,f in zip(r['cand'],r['features'],strict=True):
            x.append(f);y.append(float(corp.ss[i][0] in truth));w.append(1/math.sqrt(len(r['cand'])))
    return np.array(x,dtype=np.float64),np.array(y),np.array(w)
def fit(x,y,w,method):
    if method=='lr':
        from sklearn.linear_model import LogisticRegression
        m=LogisticRegression(C=2.,max_iter=500,random_state=601)
    elif method=='trees':
        from sklearn.ensemble import HistGradientBoostingClassifier
        m=HistGradientBoostingClassifier(max_iter=80,max_leaf_nodes=10,l2_regularization=1.0,min_samples_leaf=40,early_stopping=False,random_state=691)
    elif method=='forest':
        from sklearn.ensemble import ExtraTreesClassifier
        m=ExtraTreesClassifier(n_estimators=80,min_samples_leaf=8,max_features=.55,n_jobs=1,random_state=483)
    else:raise ValueError(method)
    return m.fit(x,y,sample_weight=w)
def probabilities(m,group):
    z=[f for r in group for f in r['features']]
    raw=m.predict_proba(np.array(z))[:,1]
    start=0;out={}
    for r in group:
        end=start+len(r['cand']);out[r['id']]=[float(s) for s in raw[start:end]];start=end
    assert start==len(z)
    return out
def score_vectors(c,r,spec,learned):
    method=spec['method'];ids=r['cand'];w=spec.get('w',.5)
    if method in ('lr','forest','trees'):return dict(zip(ids,learned[method][r['id']],strict=True))
    if method=='ensemble':
        return {k:w*a+(1-w)*b for k,a,b in zip(ids,learned['trees'][r['id']],learned['lr'][r['id']],strict=True)}
    if method=='consensus':
        return {k:w*a+(1-w)*b for k,a,b in zip(ids,learned['forest'][r['id']],learned['trees'][r['id']],strict=True)}
    if method=='frequency':
        return {i:-(f[6]+spec.get('ambiguity',.5)*f[8])+w*(f[12]+f[24]+f[22]) for i,f in zip(ids,r['features'])}
    if method=='dated':
        return {i:-(f[6]+spec.get('ambiguity',.5)*f[8]) for i,f in zip(ids,r['features'])}
    return {i:-f[6] for i,f in zip(ids,r['features'])}
def order(c,r,spec,learned):
    mode=spec['method'];bm=r['bm'];cand=r['cand']
    if mode=='bm':return bm[:5]
    if mode=='time':return (sorted(bm[:spec['depth']],reverse=True)+bm[spec['depth']:])[:5]
    block=set(cand)
    if mode=='basic':
        cand=r['before_cut'];block=set(cand)
    if not cand:return bm[:5]
    scores=score_vectors(c,r,spec,learned)
    candidate=sorted(cand,key=lambda i:(-scores[i],-i))
    top=candidate[0];result=[top];value_seen={c.docs[top].value}
    if spec.get('keep')=='all':
        return ([top]+[k for k in bm if k!=top])[:5]
    if spec.get('keep')=='distinct':
        for i in candidate[1:]:
            value=c.docs[i].value
            if value in value_seen:continue
            if scores[i]>=spec.get('threshold',.5):
                result.append(i);value_seen.add(value)
                if len(result)==5:return result
    if spec.get('keep')=='same_year':
        for i in candidate[1:]:
            value=c.docs[i].value
            if value not in value_seen and c.docs[i].year==c.docs[top].year:
                result.append(i);value_seen.add(value)
                if len(result)==5:return result
    for i in bm:
        if i not in block and i not in result:
            result.append(i)
            if len(result)>=5:break
    if len(result)<5:
        for i in bm:
            if i not in result:result.append(i)
            if len(result)>=5:break
    assert len(set(result))==5
    return result
def fit_frozen():
    data=read(VROOT/'fit_data.json.gz.paths.json')
    f=VROOT/'fit_values.npz'
    if sha(f)!=data['file']:raise ValueError('modified training')
    with np.load(f,allow_pickle=False) as arr:return [arr[n] for n in ('x','y','w')]
def inference(staged,output):
    # This process has a sanitized fit feature matrix and the two public inference files per configuration.
    policy=read(VROOT/'lock.json')
    if policy['code']['agent/scale_link.py']!=sha(Path(__file__)):raise ValueError('code lock')
    if any(not p.name.startswith(('queries_','statements_')) for p in staged.iterdir()):raise ValueError('invalid staging')
    x,y,w=fit_frozen()
    mdl={m:fit(x,y,w,m) for m in ('lr','trees','forest')}
    for track in SETTINGS:
        c,items,t=build(track,'test',staged)
        preds={m:probabilities(z,items) for m,z in mdl.items()}
        t['rank_ms']={}
        for name,cfg in policy['arms'].items():
            start=time.perf_counter()
            result=[dict(query_id=r['id'],ranking=c.identifiers(order(c,r,cfg,preds))) for r in items]
            t['rank_ms'][name]=(time.perf_counter()-start)*1000
            write_rows(output/track/(name+'.jsonl'),result)
        save(output/track/'meta.json',t)
        print('wrote',track,t['n'],len(policy['arms']),flush=True)
if __name__=='__main__':low_priority();inference(Path(sys.argv[1]),Path(sys.argv[2]))

