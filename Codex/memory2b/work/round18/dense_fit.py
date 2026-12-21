"""Bounded search for complementary evidence. Test features are loaded only by dense_report."""
import json,math,sys,hashlib,gzip
from pathlib import Path
from extract import ROOT,stable,get,sha,load
from recall import rank,policy,BASE
from report_recall import measure
def combine(a,b,offset,weight):
    def transform(s):
        if offset==0:
            low=min(s);scale=max(s)-low or 1.
            return [(v-low)/scale for v in s]
        rank=sorted(range(len(s)),key=lambda i:-s[i]);out=[0.]*len(s)
        for j,i in enumerate(rank,1):out[i]=(1+offset)/(offset+j)
        return out
    return [(1.-weight)*u+weight*v for u,v in zip(transform(a),transform(b),strict=True)]
def vectors(x,d):
    lex=policy()
    return dict(base=[v[0] for v in x],lexical=[sum(w*t for w,t in zip(lex,v,strict=True)) for v in x],
        dense=d,user=[v[1] for v in x],role=[v[17] for v in x],turn=[v[9] for v in x])
def mix(v,recipe):
    z=v[recipe[0]]
    for idx,offset,weight in recipe[1:]:z=combine(z,v[idx],offset,weight)
    return z
def order(z):return sorted(range(len(z)),key=lambda i:-z[i])
def rank_scores(x,d,recipe):return order(mix(vectors(x,d),recipe))
def readfold(fold,root=ROOT):
    m=get(root/'dense_manifest.json');p=root/(fold+'_dense.json.gz')
    assert m['plan']==sha(root/'dense_lock.json') and m['folds'][fold]==hashlib.sha256(gzip.decompress(p.read_bytes())).hexdigest()
    dd=load(p);rs=load(root/(fold+'.json.gz'))
    assert len(dd)==len(rs) and {x['id'] for x in rs}==set(dd)
    return [(r,vectors(r['x'],dd[r['id']])) for r in rs]
def qmetric(rows,recipe):
    z=[measure(row,order(mix(v,recipe))) for row,v in rows]
    return [sum(x['worst']<=5 for x in z),round(sum(x['ndcg'] for x in z),7),sum(x['worst']<=3 for x in z)]
def fit(root=ROOT):
    tr=readfold('propose',root);va=readfold('select',root)
    assert len(tr)==80 and len(va)==40
    choices=[['lexical']];tracker=[]
    for step in range(3):
        prev=choices[-1];before=qmetric(tr,prev);candidates=[]
        for feat in (['dense'] if step==0 else ['dense','base','lexical','user','turn','role']):
            for offset in (0,4,12,40):
                for weight in range(1,11):
                    recipe=prev+[[feat,offset,weight/10]]
                    candidates.append(dict(q=qmetric(tr,recipe),mix=recipe))
        best=max(candidates,key=lambda item:item['q'])
        tracker.append(dict(index=step,prior=before,winner=best,attempts=candidates))
        if best['q']<=before:break
        choices.append(best['mix'])
    values=[(qmetric(va,recipe),qmetric(tr,recipe),-i) for i,recipe in enumerate(choices)]
    picked=-max(values)[2]
    program=dict(selected=choices[picked],fixed=['base',['dense',12,.5]],dense=['dense'],lexical=['lexical'])
    stable(root/'hybrid_policy.json',program)
    stable(root/'hybrid_training.json',dict(steps=tracker,picked=picked,selection=values))
    stable(root/'hybrid_lock.json',{k:sha(root/k) for k in ('dense_lock.json','hybrid_training.json','hybrid_policy.json','dense_manifest.json')})
    print('hybrid chosen',program['selected'],values)
if __name__=='__main__':fit()
