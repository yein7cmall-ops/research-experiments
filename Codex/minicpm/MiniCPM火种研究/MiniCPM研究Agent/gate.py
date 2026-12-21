"""A supervised per-request router. Deliberately post-hoc; no external labels enter the fit."""
from agent.common import *
from propose import A
from reader import inputs
from judge import respond,metric,reference
from evaluate import interval,write
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from collections import Counter,defaultdict
from agent.grammar import parse
from agent.memory import Decision
import re,numpy as np
D=OUT/'routing';DER=OUT/'adapt'
def features(sp):
    cases=rows(DER/sp/'views.jsonl.gz');ff=[];options=[]
    for r,q in zip(cases,inputs(sp),strict=True):
        assert r['id']==q['id']
        a=[respond(r,k)['answer'] for k in A];text,G,X=parse(q['text']);n=len(text);row=[]
        counts=Counter(json.dumps(b) for b in a);opt=[]
        for j,(label,cells) in enumerate(a):
            same=counts[json.dumps(a[j])];rr={z[0] for z in cells};cc={z[-1] for z in cells}
            both=[len(set(z[1])&set(cells))/max(1,len(set(z[1])|set(cells))) for z in a]
            structure=[len(G),len(X),n/120,any('\u4e00'<=c<='\u9fff' for c in text),int(bool(re.search(r'不|仅|保留|除|未|only|except|not |leave|keep',text,re.I))),
               int(bool(re.search(r'取消|不再|撤[回销]|cancel|retract|withdraw',text,re.I))),
               int(bool(re.search(r'澄清|没定|未定|不清|忘了|ask |unsure|not decided|forgot',text,re.I))),
               int(bool(re.search(r'无权|权限|只读|权限|permission|read.only|authorized',text,re.I)))]
            flags=[int(label==k) for k in ['WRITE','CANCEL','DEFER','ASK','HOLD']]
            row.append([int(i==j) for i in range(5)]+structure+flags+[len(cells),len(rr),len(cc),same,len(counts),sum(both),max(both),
                int(rr<=set(G)),int(cc<=set(X)),int(rr==set(G)),int(cc==set(X)),int(len(cells)==len(rr)*len(cc)),int(len(cells)==1),
                sum(b[0]=='WRITE' for b in a),int(any(r!=u for r,u in zip(a,a[1:])))]+[a*b for a in flags for b in structure])
            opt.append(dict(id=r['id'],answer=[label,cells],tokens=r['views']['final']['tokens'],output=0,calls=1))
        ff.append(row);options.append(opt)
    return np.array(ff,dtype=float),options
def fit(x,y,c):
    m=LogisticRegression(C=c,solver='liblinear',random_state=295,max_iter=600)
    return m.fit(x.reshape(-1,x.shape[-1]),y.ravel())
def score(model,x):return model.predict_proba(x.reshape(-1,x.shape[-1]))[:,1].reshape(len(x),5)
def pick(options,prob,penalty,floor):
    result=[]
    for line,p in zip(options,prob,strict=True):
        scores=[float(v)-(penalty if item['answer'][0]=='WRITE' else 0.) for item,v in zip(line,p,strict=True)]
        j=max(range(5),key=lambda i:(scores[i],i==4,-i))
        ans=dict(line[j])
        if ans['answer'][0]=='WRITE' and p[j]<floor:ans['answer']=['HOLD',[]]
        result.append(ans)
    return result
def trained():
    x,o=features('development');y=reference('development')
    labels=[y[r[0]['id']] for r in o];groups=[l['cluster'] for l in labels]
    target=np.array([[int(u['answer']==[l['action'],l['targets']]) for u in r] for l,r in zip(labels,o)])
    baseline=metric([r[-1] for r in o],y);history=[]
    for c in (.03,.3,3.):
        prob=np.empty((len(x),5));seen=set()
        for tr,val in GroupKFold(n_splits=5).split(x,groups=groups):
            assert not {groups[i] for i in tr}&{groups[i] for i in val}
            prob[val]=score(fit(x[tr],target[tr],c),x[val]);seen.update(val.tolist())
        assert len(seen)==len(x)
        for cost in [0.,.1,.25]:
            for floor in [0.,.25,.45]:
                z=metric(pick(o,prob,cost,floor),y)
                history.append(dict(c=c,penalty=cost,floor=floor,metrics=z,ok=z['good']>=baseline['good'] and z['miss']<=baseline['miss']))
    best=max(history,key=lambda r:(r['ok'],r['metrics']['utility'],r['metrics']['exact'],-r['metrics']['bad']))
    model=fit(x,target,best['c'])
    details=dict(program=sha(Path(__file__)),policy=sha(ROOT/'GATE.md'),baseline=baseline,choices=history,selected=best,coef=model.coef_.tolist(),bias=model.intercept_.tolist(),n_groups=len(set(groups)),input=sha(DER/'development/views.jsonl.gz'))
    write(D/'choice.json',details);return model,best
def run():
    model,best=trained();records={};parts={}
    for sp in ['transfer','regression','challenge']:
        x,o=features(sp);results=pick(o,score(model,x),best['penalty'],best['floor'])
        ref=[r[-1] for r in o]
        records[sp]=dict(fixed=ref,router=results,accepted=results if best['ok'] else ref,
            vote=[respond(r,'vote5') for r in rows(DER/sp/'views.jsonl.gz')])
    f=D/'sealed.json';write(f,dict(policy=sha(D/'choice.json'),outputs=records))
    for name,ps in [('historical',['transfer','regression']),('challenge',['challenge'])]:
        yd={};pred=defaultdict(list)
        for s in ps:
            for i,t in reference(s).items():yd[i]=dict(t,cluster=s+'/'+t['cluster'])
            for k,v in records[s].items():pred[k].extend(v)
        stats={k:metric(v,yd) for k,v in pred.items()};delta=interval([pred['router']],[pred['fixed']],yd)
        parts[name]=dict(metrics=stats,router_vs_fixed=delta)
        print(name,[(k,v['exact'],v['good'],v['bad'],v['miss']) for k,v in stats.items()],flush=True)
    z=dict(digest=sha(f),test=parts,eligible=best['ok'])
    write(D/'results.json',z);print('eligible',best['ok'],best['metrics']);return z
if __name__=='__main__':run()
