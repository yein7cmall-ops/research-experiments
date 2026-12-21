"""Post-hoc replay, fixed minimum useful writes; no model rerun and no audit tuning."""
from .common import *
from .scope_score import FILES,input_rows,feat,golds,action,measure,pool
from .review import risk_fit
from sklearn.linear_model import LogisticRegression
from scipy.stats import hypergeom
import re,math
D=FILES/'constrained'
def vector(r,mode):
    v=feat(r,'direct')
    if mode=='base':return v
    t=r['text'];a=r['pred']['direct']['decision'][1]
    g=set(re.findall(r'\[([GHJK])\]',t));u=set(re.findall(r'\[([XYZ])\]',t))
    rr={s[0] for s in a};cc={s[2] for s in a}
    return v+[rr==g,cc==u,rr<=g,cc<=u,len(rr-g),len(cc-u),len(g-rr),len(u-cc),len(a)==len(rr)*len(cc),
     len(a)==1,len(a)==2,len(a)>3,len(rr),len(cc),len(g)==1,len(u)==1,len(g)==len(u)==1,
     bool(re.search(r'只|only|just|solely',t,re.I)),bool(re.search(r'撤|取消|cancel|withdraw|scratch',t,re.I)),
     bool(re.search(r'复制|参[考照]|抄|copy|reference|match',t,re.I)),bool(re.search(r'改口|更正|纠正|actually|correction|instead',t,re.I)),
     bool(re.search(r'问|确定|授权|权限|permission|ambiguous|ask|decide',t,re.I)),
     bool(re.search(r'不|除|别动|except|neither|but|unchanged|keep|skip|never',t,re.I))]
def train():
    data=input_rows('calibration');y=golds('calibration')
    writes=[r for r in data if r['pred']['direct']['decision'][0]=='WRITE']
    return {k:LogisticRegression(C=1.,solver='liblinear',random_state=321).fit([vector(r,k) for r in writes],
             [int(r['pred']['direct']['decision']==y[r['id']]) for r in writes]) for k in ['base','match']}
def propose(data,models):
    prob={k:{r['id']:round(float(p),10) for r,p in zip(data,m.predict_proba([vector(r,k) for r in data])[:,1],strict=True)} for k,m in models.items()}
    return prob
def choices(data,specs,prob):
    z={k:action(data,c) for k,c in specs.items()}
    for k,p in prob.items():
        for q in range(15,86,5):
            case={i:dict(v) for i,v in z['direct'].items()}
            for i,a in case.items():
                if a['answer'][0]=='WRITE' and p[i]<q/100:a['answer']=['HOLD',[]]
            z[k+'_'+str(q)]=case
    return z
def freeze(specs,models):
    path=D/'choice.json'
    source=dict(program=sha(Path(__file__)),protocol=sha(ROOT/'UTILITY.md'),scope=sha(FILES/'lock.json'),
                original=sha(FILES/'selected.json'),model={k:[m.intercept_.tolist(),m.coef_.tolist()] for k,m in models.items()})
    if path.exists():
        s=read(path);assert s['source']==source;return s
    data=input_rows('development');pred=choices(data,specs,propose(data,models));y=golds('development')
    scores={k:measure(v,y) for k,v in pred.items()}
    assert all(scores[k]==v for k,v in read(FILES/'selected.json')['scores'].items())
    good=math.ceil(scores['direct']['good_write']*.8);count=math.ceil(scores['direct']['should_write']*.5)
    def winner(keys):
        ok=[k for k in keys if scores[k]['good_write']>=good and scores[k]['writes']>=count]
        return max(ok,key=lambda k:(scores[k]['penalized'],scores[k]['correct'],-scores[k]['bad_write'],-scores[k]['input']))
    s=dict(source=source,generated=now(),scores=scores,minimum=[good,count],old=winner(specs),selected=winner(scores))
    save(path,s);return s
def prepare():
    models=train();specs=pool();decision=freeze(specs,models);sets={};names=list(dict.fromkeys(['direct',decision['old'],decision['selected']]))
    for split in ('transfer','regression'):
        d=input_rows(split);probs=propose(d,models);z=choices(d,specs,probs)
        base=z['direct']
        ranked=sorted([i for i,x in base.items() if x['answer'][0]=='WRITE'],key=lambda i:(-probs['base'][i],i))
        n=sum(v['answer'][0]=='WRITE' for v in z[decision['selected']].values())
        sets[split]=dict(methods={k:z[k] for k in names},n=n,control=ranked[:n])
    sub=dict(choice=sha(D/'choice.json'),by_split=sets)
    file=D/'submitted.json'
    if file.exists():assert read(file)==sub
    else:save(file,sub)
    return sub,decision
def run():
    saved,decision=prepare();result={}
    for split,sub in saved['by_split'].items():
        y=golds(split);candidate=sub['methods'];stats={k:measure(v,y) for k,v in candidate.items()}
        n=sub['n'];orig=stats['direct'];selected=stats[decision['selected']]
        comp=None
        if n and len(sub['control'])==n:
            comp=dict(n=n,random_expected=n*orig['bad_write']/orig['writes'],
                      p_random_at_most=float(hypergeom.cdf(selected['bad_write'],orig['writes'],orig['bad_write'],n)),
                      risk_bad=sum(candidate['direct'][i]['answer']!=y[i] for i in sub['control']))
        result[split]=dict(methods=stats,matched=comp)
        print(split,decision['selected'],[(k,v['correct'],v['good_write'],v['bad_write'],v['missed']) for k,v in stats.items()],comp)
    path=D/'results.json'
    if path.exists():assert result==read(path)
    else:save(path,result)
    return result
if __name__=='__main__':run()
