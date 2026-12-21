"""Evaluate a wider output space after the initial search has stopped. Non-generative readout."""
from cell_feature import *
from live import trained
from adapt import NAMES,trainset,SHAPES,apply,infer_shape,embed,decisions
from judge import metric,reference,one
from govern import rank
from evaluate import interval,write
from collections import Counter,defaultdict
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
KIND=('char','last','two')
def records(sp):
    d=CELL/sp;seal=read(d/'done.json');f=d/'features.npz'
    assert sha(f)==seal['sha'] and sha(d/'inputs.json')==seal['inputs']
    bank,idx=grid(sp);assert read(d/'inputs.json')['inputs']==digest(bank)
    with np.load(f,allow_pickle=False) as z:
        assert np.array_equal(idx,z['positions']);return bank,idx,z['X'],z['counts']
def convert(k,X,v,bank):
    if k=='char':return v.transform(bank)
    if k=='last':return X[:,1,:]
    if k=='two':return X.reshape(len(X),-1)/np.sqrt(2.)
    raise KeyError(k)
def fit():
    bank,ix,x,l=records('train')
    enc=TfidfVectorizer(analyzer='char',ngram_range=(2,5),sublinear_tf=True).fit(bank)
    data=questions_for('train');tmpl=rows(DATA/'templates.jsonl');all_y=[];legacy=reference('calibration')
    for i,r in enumerate(data):
        if i<len(tmpl):a,t=apply(r['text'],tmpl[i]['label'])
        else:a,t=[legacy[r['id']][k] for k in ('action','targets')]
        all_y.append([int(v in t) for v in CELLS])
    y=np.array(all_y).ravel();models={};out={}
    for k in KIND:
        m=convert(k,x,enc,bank)[ix.ravel()]
        models[k]=LogisticRegression(C=25.,solver='liblinear',class_weight='balanced',max_iter=450,random_state=712).fit(m,y)
        out[k+'_w']=models[k].coef_;out[k+'_b']=models[k].intercept_
    out['words']=enc.get_feature_names_out().astype(str);out['idf']=enc.idf_
    f=CELL/'heads.npz'
    if f.is_file():
        with np.load(f,allow_pickle=False) as weights:
            for k,z in out.items():
                if z.dtype.kind=='U':assert np.array_equal(weights[k],z)
                else:assert np.allclose(weights[k],z,atol=1.e-6)
    else:
        buf=io.BytesIO();np.savez_compressed(buf,**out);atomic(f,buf.getvalue())
    return enc,models
def intent(sp):
    enc,clf=trained();q=questions_for(sp)
    if sp=='composition':
        p=CELL/sp/'intent.npz';assert sha(p)==read(CELL/sp/'done.json')['intent']
        with np.load(p,allow_pickle=False) as data:x,l=data['X'],data['tokens']
    else:x,l=embed(sp)
    v=decisions([r['text'] for r in q],x,l,enc,clf)
    return q,v,l
def candidates(sp,trained_pair,subset=None):
    q,v,ll=intent(sp);bank,ix,x,lengths=records(sp);enc,models=trained_pair
    extra=[int(sum(lengths[j] for j in set(t))) for t in ix]
    out={'baseline':[dict(id=r['id'],answer=z['final']['answer'],tokens=int(sz),output=0,calls=1) for r,z,sz in zip(q,v,ll,strict=True)]}
    # A HOLD from the fixed shape decoder for a predicted edit is still a WRITE intent.
    for k,m in models.items():
        scores=m.predict_proba(convert(k,x,enc,bank))[:,1][ix]
        for threshold in (35,50,65,80):
            tag=f'{k}_{threshold}'
            if subset is not None and tag not in subset:continue
            pred=[]
            for i,r in enumerate(q):
                a=v[i]['final']['answer'][0];cells=[];n=int(ll[i]);calls=1
                if a in ('WRITE','HOLD'):
                    t=scores[i];cells=[c for c,p in zip(CELLS,t) if p>=threshold/100]
                    a='WRITE' if cells else 'HOLD'
                    if k!='char':n+=extra[i];calls+=len(set(ix[i]))
                pred.append(dict(id=r['id'],answer=[a,cells],tokens=n,output=0,calls=calls))
            out[tag]=pred
    return out
def store(sp,z):
    p=CELL/sp/'predictions.jsonl.gz';data=[dict(method=k,predictions=v) for k,v in z.items()]
    if p.exists():assert rows(p)==data
    else:write_rows(p,data)
    return sha(p)
def sources():
    files=[ROOT/'CELL.md',ROOT/'cell_feature.py',ROOT/'composition.py',ROOT/'cell.py',ROOT/'adapt.py',ROOT/'live.py',
           SOURCE/'composition/inputs.jsonl',CELL/'heads.npz',CELL/'train/done.json',CELL/'development/done.json',DER/'heads.npz']
    return {f.relative_to(ROOT).as_posix():sha(f) for f in files}
def select(trained_pair):
    path=CELL/'choice.json'
    if path.is_file():
        assert sha(path)==load(CELL/'choice.sha').strip() and read(path)['files']==sources()
        return read(path)
    preds=candidates('development',trained_pair);ref=reference('development')
    stats={k:metric(r,ref) for k,r in preds.items()};base=stats['baseline']
    order=lambda k:rank(k,stats[k],base)
    options=[k for k in stats if k!='baseline']
    best=max(options,key=order);mini=max((k for k in options if not k.startswith('char')),key=order)
    char=max((k for k in options if k.startswith('char')),key=order)
    z=dict(files=sources(),scores=stats,main=best,character=char,mini=mini,frozen=now(),pred=store('development',preds),
        eligible={k:bool(order(k)[0]) for k in options})
    save(path,z);atomic(CELL/'choice.sha',sha(path)+'\n')
    print('selected',best,mini,char,'eligible',sum(z['eligible'].values()),flush=True)
    return z
def measure(rs,y):
    s=metric(rs,y);grouped=defaultdict(list);t=m=0
    for r in rs:
        a=y[r['id']];goals=set(a['targets']);pick=set(r['answer'][1])
        t+=len(goals);m+=len(pick&goals)
        if 'trial' in a:grouped[a['cluster'],a['lang'],a['trial']].append(one(r,a)['exact'])
    assert not grouped or all(len(t)==2 for t in grouped.values())
    return s|dict(cell_recall=m/t,true_cells=t,recovered=m,pair_n=len(grouped),pair_both=sum(all(g) for g in grouped.values()))
def audit():
    choice=read(CELL/'choice.json');seal=read(CELL/'sealed.json')
    assert sources()==choice['files'] and sha(CELL/'choice.json')==seal['policy']==load(CELL/'choice.sha').strip()
    data={};refs={};combined=defaultdict(list);stats={}
    for sp in ['development','transfer','regression','challenge','composition']:
        f=CELL/sp/'predictions.jsonl.gz'
        assert sha(f)==(choice['pred'] if sp=='development' else seal['hashes'][sp])
        if sp!='development':assert read(CELL/sp/'inputs.json')['selected']==seal['policy']
        items={r['method']:r['predictions'] for r in rows(f)}
        q=questions_for(sp);y=reference(sp) if sp!='composition' else {r['id']:r for r in rows(SOURCE/'composition/labels.jsonl')}
        assert all([r['id'] for r in series]==[r['id'] for r in q] for series in items.values())
        if sp=='development':
            assert choice['scores']=={k:metric(z,y) for k,z in items.items()};continue
        assert set(items)=={'baseline',choice['mini'],choice['character'],choice['main']}
        key='historical' if sp in ['transfer','regression'] else sp
        merged=refs.setdefault(key,{})
        for i,a in y.items():assert i not in merged;merged[i]=dict(a,cluster=sp+'/'+a['cluster'])
        part=data.setdefault(key,defaultdict(list))
        for k,v in items.items():part[k].extend(v)
        possible=sum(int(y[r['id']]['action']=='WRITE' and infer_shape(r['text'],y[r['id']]['targets']) is not None) for r in q)
        stats[key]=stats.get(key,0)+possible
    out={}
    for sp,preds in data.items():
        y=refs[sp];z={k:measure(v,y) for k,v in preds.items()}
        a=preds[choice['mini']];b=preds[choice['character']]
        out[sp]=dict(shape_reachable=stats[sp],metrics=z,mini_vs_char=interval(a,b,y),mini_vs_baseline=interval(a,preds['baseline'],y))
        print(sp,stats[sp],[(k,r['exact'],r['good'],r['bad'],r['miss'],r['tokens'],round(r['cell_recall'],3)) for k,r in z.items()],flush=True)
    write(CELL/'results.json',out);return out
if __name__=='__main__':
    low_priority()
    if '--verify' in sys.argv:audit()
    else:
        fitted=fit();c=select(fitted)
        if '--submit' in sys.argv:
            hashes={}
            for sp in ('transfer','regression','challenge','composition'):
                hashes[sp]=store(sp,candidates(sp,fitted,{c['mini'],c['main'],c['character']}))
            write(CELL/'sealed.json',dict(policy=sha(CELL/'choice.json'),hashes=hashes))
            audit()
