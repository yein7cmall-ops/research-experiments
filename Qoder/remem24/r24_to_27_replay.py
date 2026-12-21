"""Portfolio replay: no models, network, user messages, options or raw answers. Python 3.12 + NumPy.
The event-level file flags which frozen arm was correct. This checks the arithmetic, not generation or benchmark labels.
"""
from pathlib import Path
import json,hashlib
import numpy as np

def check(folder):
    path=folder/'observations.json';evidence=json.loads(path.read_bytes());meta=json.loads((folder/'summary.json').read_bytes());assert meta['observations_sha256']==hashlib.sha256(path.read_bytes()).hexdigest()
    for task,chunk in evidence.items():
        trials=chunk['trials'];arms=chunk['arms'];main=chunk['candidate'];comparisons=chunk['comparisons'];seed=chunk['seed']
        assert len(trials)==meta['panels'][task]['questions'] and len(set(arms))==len(arms)
        person=np.array([x[0]for x in trials]);assert len(set(person))==meta['panels'][task]['people']
        bits=np.array([x[1:]for x in trials]);assert bits.shape==(len(trials),len(arms)) and np.isin(bits,[0,1]).all()
        sums={arm:int(hits)for arm,hits in zip(arms,bits.sum(0),strict=True)};assert sums==meta['panels'][task]['correct']
        _,p=np.unique(person,return_inverse=True);n=int(p.max()+1);d=np.random.default_rng(seed).integers(0,n,(20000,n));den=np.bincount(p)[d].sum(1)
        print(task,'people',n,'cases',len(trials),sums)
        for base in comparisons:
            delta=bits[:,arms.index(main)]-bits[:,arms.index(base)];rate=float(delta.mean());q=.025/len(comparisons);ci=np.quantile(np.bincount(p,weights=delta)[d].sum(1)/den,[q,1-q]);ref=meta['panels'][task]['vs'][base]
            assert np.allclose([rate,*ci],[ref['gain'],*ref['interval']],atol=1.e-10,rtol=0)
            assert int((delta==1).sum())==ref['better']and int((delta==-1).sum())==ref['worse']
            print(' ',main,'vs',base,'points',round(rate*100,2),'adjusted interval',np.round(100*ci,2).tolist())
    print('PASS: paired counts and intervals match all included panels. Not a regeneration or SOTA claim.')
if __name__=='__main__':check(Path(__file__).resolve().parent)
