"""Train compact classification heads on frozen MiniCPM states; control is character TF-IDF."""
from features import *
from agent.grammar import apply
from govern import selection
from collections import Counter
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from scipy.sparse import hstack,csr_matrix
from sklearn.preprocessing import normalize as unit
import sklearn
SHAPES='one group item outside two_groups two_items paired cross exclude_two all group_except all_but_group all_but_item other_pair first second left right'.split()
NAMES=dict(zip(VIEWS,['TF-IDF 字符','MiniCPM 第16层','MiniCPM 末层','MiniCPM 均值池化','MiniCPM 加字符']))
def infer_shape(t,goals):
    return next((s for s in SHAPES if apply(t,s)==('WRITE',goals)),None)
def trainset():
    refs={v['id']:v for v in rows(DATA/'labels/calibration.jsonl')}
    assert sha(DATA/'labels/calibration.jsonl')==read(DATA/'source.json')['splits']['calibration']['labels']
    items=text_inputs('train')
    templates=rows(DATA/'templates.jsonl');results=[]
    for i,r in enumerate(items):
        if i<len(templates):a,t=apply(r['text'],templates[i]['label'])
        else:a,t=(refs[r['id']][v] for v in ['action','targets'])
        assert a in ('WRITE','ASK','DEFER','CANCEL')
        results.append((a,infer_shape(r['text'],t) if a=='WRITE' else None))
    return items,results
def embed(sp):
    d=DER/sp;cfg=read(d/'encoded.json');p=d/'embedding.npz'
    assert cfg['files']==public() and cfg['embedding']==sha(p) and cfg['source']==digest(text_inputs(sp))
    with np.load(p,allow_pickle=False) as z:return z['X'],z['tokens']
def matrix(k,x,w):
    if k=='direct':return w
    if k=='final':return unit(hstack([w,csr_matrix(x[:,1,:]),csr_matrix(x[:,0,:])],format='csr'))
    return x[:,VIEWS.index(k)-1,:]
def vectorize(t):return normalize(t)
def build():
    texts,y=trainset();x,_=embed('train')
    enc=TfidfVectorizer(analyzer='char',ngram_range=(1,5),min_df=1,sublinear_tf=True,dtype=np.float64)
    w=enc.fit_transform([vectorize(r['text']) for r in texts]);action=np.array([a for a,b in y])
    ix=np.array([i for i,(a,b) in enumerate(y) if b]);targets=np.array([y[i][1] for i in ix])
    models={};weights={}
    for k in VIEWS:
        z=matrix(k,x,w)
        def fit(xx,yy):
            clf=LogisticRegression(C=25.,solver='lbfgs',max_iter=700,random_state=712,class_weight='balanced')
            return clf.fit(xx,yy)
        models[k]=(fit(z,action),fit(z[ix],targets))
        for t,m in zip(['intent','shape'],models[k]):
            weights[k+'_'+t+'_coef']=m.coef_;weights[k+'_'+t+'_bias']=m.intercept_;weights[k+'_'+t+'_classes']=m.classes_
    weights.update(words=enc.get_feature_names_out().astype(str),idf=enc.idf_)
    f=DER/'heads.npz'
    if f.exists():
        with np.load(f,allow_pickle=False) as data:
            assert set(data.files)==set(weights)
            for k,v in weights.items():
                if v.dtype.kind=='U':assert np.array_equal(v,data[k])
                else:assert np.allclose(v,data[k],atol=1.e-5),k
    else:
        buffer=io.BytesIO();np.savez_compressed(buffer,**weights);atomic(f,buffer.getvalue())
    return enc,models,dict(all=len(texts),counts=dict(Counter(a for a,b in y)),shape_fit=len(ix),shape_counts=dict(Counter(targets.tolist())),
                           sklearn=sklearn.__version__,weights=sha(f),training=sha(DER/'train/encoded.json'),source=sha(Path(__file__)))
def decisions(texts,x,lens,enc,models):
    w=enc.transform([vectorize(t) for t in texts]);out=[{} for _ in texts]
    for k in VIEWS:
        act,kind=models[k];z=matrix(k,x,w);actions=act.predict(z);pref=kind.decision_function(z)
        for i,t in enumerate(texts):
            a=str(actions[i]);cells=[]
            if a=='WRITE':
                for j in np.argsort(-pref[i],kind='stable'):
                    action,cells=apply(t,str(kind.classes_[j]))
                    if action=='WRITE':break
                else:a,cells='HOLD',[]
            out[i][k]=dict(answer=Decision(a,tuple(cells)).value(),tokens=0 if k=='direct' else int(lens[i]),output=0,capped=False)
    return out
def prepare(sp,enc,models):
    items=text_inputs(sp);x,l=embed(sp);t=[v['text'] for v in items]
    assert not {vectorize(r['text']) for r in text_inputs('train')}&{vectorize(u) for u in t}
    predictions=decisions(t,x,l,enc,models);answers=[dict(id=r['id'],views=v) for r,v in zip(items,predictions,strict=True)]
    file=DER/sp/'views.jsonl.gz'
    if file.is_file():assert rows(file)==answers
    else:write_rows(file,answers)
    return file
def learn():
    low_priority();enc,models,info=build()
    target=DER/'training.json'
    if target.exists():assert read(target)==info
    else:save(target,info)
    view=prepare('development',enc,models)
    choice=selection(view,DER,[target,ROOT/'ADAPT.md',ROOT/'features.py',Path(__file__)])
    print('fit',info['all'],info['shape_fit'],'selected',choice['single'],flush=True)
    return enc,models
if __name__=='__main__':learn()
