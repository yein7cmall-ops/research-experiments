"""R10: fit on paired training IDs, write and seal all independent predictions before scoring."""
from pathlib import Path
import sys,json,io
import numpy as np
from readout import norm,fit,predict,write_pred
from worker import sha,stable,dump
from review import read,summarize,triples
import score


def load_cache(d):
    seal=read(d/'complete.json');meta=read(d/'design.json')
    assert seal['lock']==sha((d/'design.json').read_bytes())
    assert all(sha(Path(name).read_bytes())==v for name,v in meta['code'].items())
    ids=[];parts=[]
    for i in range(seal['blocks']):
        with np.load(d/f'chunk{i:04}.npz',allow_pickle=False) as data:
            assert str(data['lock'])==seal['lock'];ids.extend(data['ids'].tolist());parts.append(data['h'])
    states=np.concatenate(parts);assert len(states)==len(set(ids))==len(ids)==seal['total']
    assert np.isfinite(states).all()
    return ids,states


def run(d):
    ids,h=load_cache(d);train=np.array([k.startswith('train-') for k in ids]);assert train.sum()==1056
    y=np.array([int(k.split('-')[1])%6//2 for k in ids if k.startswith('train-')]);assert np.bincount(y).tolist()==[352]*3
    eval_ids=[k for k in ids if not k.startswith('train-')]
    p,q,m,both=(h[:,:,k,:] for k in range(4));contribution=both-q-m+p
    debug=np.linalg.norm(contribution,axis=-1)/np.maximum(np.linalg.norm(both,axis=-1),1.e-7)
    pr={};weight_hash={}
    for tag,v in [('mixed',contribution),('joint',both),('additive',q+m-p)]:
        x=norm(v).reshape(len(ids),-1);params=fit(x[train],y);buf=io.BytesIO();np.savez(buf,mu=params[0],scale=params[1],w=params[2])
        stable(d/(tag+'.npz'),buf.getvalue());weight_hash[tag]=sha(buf.getvalue());vals=predict(params,x[~train]);pr[tag]=dict(zip(eval_ids,vals.tolist(),strict=True));write_pred(d,tag,pr[tag])
    stable(d/'seal.json',dump(dict(params=weight_hash,predictions={k:sha((d/(k+'.jsonl')).read_bytes()) for k in pr},mixed_norm_train=np.median(debug[train],axis=0).tolist())))
    # The independent evaluation processes start here, after the lock.
    g={k:dict(v,cluster=str(v['cluster'])) for k,v in read(Path('train_dev/key.json')).items() if v['split'].startswith('dev_')}
    for name in ['transfer','unseen_policy']:
        g.update({k:dict(v,cluster=name+':'+str(v['cluster'])) for k,v in read(Path('private/'+name+'_key.json')).items()})
    assert set(eval_ids)==set(g)
    pr['end216']=score.load_predictions('runs/R01/end.jsonl',g)
    out={};splits=['dev_explicit','dev_implicit']
    for ref in ['joint','additive','end216']:
        r=score.evaluate(g,pr['mixed'],pr[ref],splits);summarize('mixed vs '+ref,r);out[ref]=r
    for name,groups in [('transfer',['transfer']),('outside',['unseen_explicit','unseen_implicit'])]:
        r=score.evaluate(g,pr['mixed'],pr['joint'],groups);summarize(name,r);out[name]=r
    out['triples']={k:triples(g,v) for k,v in pr.items()};out['eligible']=min(v['accuracy'] for v in out['joint']['by_split'].values())>.557 and all(out[r]['overall']['delta']['accuracy_ci95'][0]>0 for r in ['joint','end216'])
    print('triples',out['triples'],'gate',out['eligible']);stable(d/'evaluation.json',dump(out))

if __name__=='__main__':run(Path('runs')/sys.argv[1])
