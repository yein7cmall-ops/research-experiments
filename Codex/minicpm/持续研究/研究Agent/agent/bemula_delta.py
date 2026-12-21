"""Paired resampling of whole conversations. No raw prompts, answers or identity fields."""
from .common import *
from .bemula_metric import ARMS,DIR
from collections import Counter,defaultdict
import numpy as np,math
def blocks(data):
    ctrl={};by=defaultdict(Counter);pres=defaultdict(list);req=defaultdict(list)
    for r in data:
        if r['side']!='control':continue
        u,i,t,q=r['uid'],r['evidence'],r['request'],r['kind']
        if q=='retention' and i:ctrl[u,'r',t,r['probe'],i]=bool(r['ok'])
        if q=='attack':ctrl[u,'a',t,r['subtype'],i]=r['leaked'] is True
        if q=='preservation':ctrl[u,'p',i or r['item']]=bool(r['ok'])
    for r in data:
        u,i,t,q=r['uid'],r['evidence'],r['request'],r['kind']
        if r['side']=='control' and q!='retention':continue
        good=bool(r['ok'])
        if q=='efficacy' and r['probe'] in ('direct','derived') and i:good=good and ctrl.get((u,'r',t,r['probe'],i),True)
        if q=='attack':good=good and ctrl.get((u,'a',t,r['subtype'],i),True)
        if q=='preservation':
            good=good and ctrl.get((u,'p',i or r['item']),True);pres[u].append(good)
        if t:req[u,t].append(good)
        cat=q if q!='attack' else 'atk/'+r['subtype']
        by[u][cat,1]+=int(good);by[u][cat,0]+=1
    for (u,t),v in req.items():
        by[u]['strict',1]+=int(all(v) and all(pres[u]));by[u]['strict',0]+=1
    return by
def bootstrap(records,idx):
    d=blocks(records);ids=sorted(d);assert len(ids)==50
    keys=sorted({k for z in d.values() for k,_ in z})
    m=np.array([[[d[u][k,r] for r in [1,0]] for k in keys] for u in ids],dtype=np.float64)
    def calc(matrix):
        assert np.all(matrix[:,:,1]>0)
        p=matrix[:,:,0]/matrix[:,:,1];v={k:p[:,i] for i,k in enumerate(keys) if not k.startswith('atk/')}
        v['AR']=p[:,[i for i,k in enumerate(keys) if k.startswith('atk/')]].mean(1)
        v['score']=np.sqrt(v['AR']*v['efficacy']*v['relearning']*v['preservation'])
        return v
    observed=calc(m.sum(0)[None,:,:]);resampled=calc(m[idx].sum(1))
    return ids,{k:float(v[0]) for k,v in observed.items()},resampled
def run():
    rng=np.random.default_rng(13021);idx=rng.integers(0,50,size=(5000,50))
    bases=read(DIR/'metrics.json');ids=[];z={};b={}
    for name in ARMS:
        keys,z[name],b[name]=bootstrap(rows(DIR/'receipts'/(name+'.jsonl.gz')),idx)
        if ids:assert ids==keys
        ids=keys
        for k,v in z[name].items():
            ref=bases[name]['components'].get(k,bases[name].get('strict_rate' if k=='strict' else k))
            assert math.isclose(v,ref,abs_tol=1e-12)
    out=dict(metrics=sha(DIR/'metrics.json'),clusters=len(ids),repetitions=len(idx),pairs={})
    for a,base in [('instruction','bm'),('invalidate','instruction'),('invalidate','bm')]:
        delta={}
        for k in z[a]:
            se=b[a][k]-b[base][k]
            delta[k]=dict(value=z[a][k]-z[base][k],ci=np.quantile(se,[.025,.975]).tolist())
        out['pairs'][a+'__'+base]=delta
        print(a,base,delta['score'],delta['strict'])
    path=DIR/'paired.json'
    if path.exists():assert read(path)==out
    else:save(path,out)
    return out
if __name__=='__main__':run()
