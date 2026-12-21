"""Evaluate one head at a time on local development/transfer. No benchmark access."""
import json,io,sys
from pathlib import Path as P
import numpy as np
from readout import extract,features,fit,predict,per_row,write_pred,short
from worker import stable,sha,dump
import score


def main():
    keys={}
    for name in ('train_dev/key.json','private/teach_key.json','private/transfer_key.json'):
        k=json.loads(P(name).read_bytes());assert not k.keys()&keys.keys()
        keys.update({i:dict(v,cluster=str(v['cluster'])) for i,v in k.items()})
    data=[extract(s) for s in ['state2','R03extra']];ids=data[0][0]+data[1][0];assert len(ids)==len(keys)==len(set(ids)) and all(j==0 and i in keys for i,j in ids)
    h,l=[np.concatenate([record[k] for record in data]) for k in (1,2)]
    y=np.array(['ABC'.index(keys[k]['labels']) for k,j in ids]);splits=np.array([keys[k]['split'] for k,j in ids])
    all_train=np.array([s.startswith(('train_','teach_')) for s in splits]);old=np.array([s.startswith('train_')for s in splits]);evaluation=~all_train
    gold={i:v for i,v in keys.items() if not v['split'].startswith(('train_','teach_'))};assert len(gold)==270
    idx=[k for k,use in zip(ids,evaluation) if use];preds={};d=P('runs/R03');d.mkdir(exist_ok=True)
    meta=dict(inputs={s:sha((P('runs')/s/'manifest.json').read_bytes()) for s in ['state2','R03extra']},primary='end516',direct='same input, three unmodified class logits',training=[216,516],code={s:sha(P(s).read_bytes())for s in ['compare_state.py','readout.py','score.py']},public_gap=None,transfer_used_for='diagnostic only, already evaluated with R02')
    stable(d/'freeze.json',dump(meta))
    preds['direct']=per_row(idx,np.array(list('ABC'))[l[evaluation].argmax(1)])
    for version,which,train in [('state216','state',old),('end216','end',old),('end516','end',all_train)]:
        x=features(h,l,which);params=fit(x[train],y[train]);pr=per_row(idx,predict(params,x[evaluation]));preds[version]=pr
        if version.endswith('216'):
            origin=score.load_predictions(P('runs/R01')/(which+'.jsonl'),gold)
            assert len(origin)==216 and all(pr[uid]==v for uid,v in origin.items())
        if version=='end516':
            buf=io.BytesIO();np.savez(buf,mu=params[0],scale=params[1],w=params[2]);stable(d/'single_head.npz',buf.getvalue())
    for n,pr in preds.items():write_pred(d,n,pr)
    metrics={}
    for n in ('state216','end216','end516'):
        ref='end216' if n=='end516' else 'direct'
        r=score.evaluate(gold,preds[n],preds[ref]);assert r['ok'];short(n+' minus '+ref,r);metrics[n]=r['by_split']
    for k in ['dev_explicit','dev_implicit','transfer']:
        print(k,'reference',metrics['end216'][k]['baseline']['correct'],'R02',sum(keys[j]['labels']==v for j,v in score.load_predictions(P('runs/R02')/('transfer.jsonl' if k=='transfer' else 'dev.jsonl'),gold).items() if keys[j]['split']==k))
    stable(d/'metrics.json',dump(metrics))
if __name__=='__main__':main()
