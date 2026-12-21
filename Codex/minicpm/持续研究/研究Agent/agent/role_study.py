"""One-shot transfer tests for competing mentions. The decision functions only receive text and a pair of names."""
from .common import *
set_local(1)
from .role_task import FOCUS
from .ask_route import GLOSS,relscore
from .registry import Journal
import re,collections,statistics,math,itertools
import numpy as np
from sklearn.linear_model import LogisticRegression
def material(part,answers=False):
    p=FOCUS/('answers' if answers else 'source')/(part+'.jsonl.gz')
    assert sha(p)==read(FOCUS/'dataset.json')[part]['reference' if answers else 'public']
    data=rows(p)
    if not answers:assert all(set(r)=={'id','text','names'} and len(r['names'])==2 for r in data)
    return data
def ambiguity(text):
    return bool(re.search(r"(?:not (?:yet )?decided|uncertain|unsure|forgot (?:which|who)|not (?:sure|clear)|don.t know which|haven.t chosen|没决定|忘了|不确定|还没选|没说清|待定|说不准)",text,re.I))
NEG_PRE=re.compile(r"(?:not|ignore|skip|omit|exclude|set aside|leave|rather than|instead of|do not look up|don.t check|keep|disregard(?: the note on)?|example (?:is|of)|previous ticket named|排除|不要查|忽略|不查询|跳过|例子是|不用看|别查|除去|略过|原工单填了|先不管|不是|之前说的是)\s*$",re.I)
NEG_POST=re.compile(r"^\s*(?:unchanged|aside|off this|was (?:only|just)|is (?:only|just)|can wait|earlier|不动|先不|保持不变|只是|这次先|的通知不用管|不必)",re.I)
POS_PRE=re.compile(r"(?:for|only|mean[t]?|look up|about|associated with|change that request to|instead|查|看|改为|核对|复查|选|查一下|告诉我|更正为|正是|复查预约的是)\s*$",re.I)
POS_POST=re.compile(r"^\s*(?:is in scope|and tell|whose|的|预定|的预约|的资料|现任)",re.I)
def stats(text,name):
    locs=list(re.finditer(re.escape(name),text,re.I));assert locs
    cues=[];spacing={}
    for x in locs:
        pre=text[max(0,x.start()-56):x.start()];post=text[x.end():x.end()+42]
        cues.append([float(bool(p.search(z))) for p,z in [(NEG_PRE,pre),(NEG_POST,post),(POS_PRE,pre),(POS_POST,post)]])
    return dict(first=locs[0].start(),last=locs[-1].start(),n=len(locs),cue=cues[-1],anycue=np.max(cues,axis=0).tolist())
def signals(text,names):
    a,b=(stats(text,n) for n in names)
    row=[]
    for u,v in [(a,b),(b,a)]:
        n1,n2,p1,p2=u['cue'];neg=int(n1 or n2);pos=int(p1 or p2)
        f=[float(u['first']<v['first']),float(u['last']>v['last']),u['first']/len(text),u['last']/len(text),u['n']-v['n'],
           neg,pos,neg*pos,n1,n2,p1,p2,*u['anycue'],sum(u['anycue'][:2]),sum(u['anycue'][2:])]
        row.append(f)
    return np.subtract(row[0],row[1])
def learn():
    x=material('fit');y={r['id']:r['goal'] for r in material('fit',True)};X=[];Y=[]
    for r in x:
        label=y[r['id']]
        if label is None:continue
        feat=signals(r['text'],r['names']);v=int(label==r['names'][0])
        X.extend([feat,-feat]);Y.extend([v,1-v])
    return np.array(X),np.array(Y)
def prior_joint(text,names):
    # Restricted two-candidate analogue of the former role-agnostic matcher.
    # Both candidates have the same relation. Without grammatical cues, longer names win.
    return max(names,key=lambda n:(len(n.split()),len(n),text.rfind(n)))
def vote(text,names,spec):
    method=spec['kind']
    if method=='first':return min(names,key=lambda n:text.find(n))
    if method=='last':return max(names,key=lambda n:text.rfind(n))
    if method=='length':return prior_joint(text,names)
    if ambiguity(text):return None
    f=signals(text,names)
    if method=='negation':
        if f[5]:return names[int(f[5]>0)]
        return prior_joint(text,names)
    w=spec['weights']
    delta=float(np.dot(w,f));threshold=spec['margin']
    if abs(delta)<threshold:return None
    return names[int(delta<0)]
def assess(pred,y):
    assert set(pred)=={r['id'] for r in y}
    z=collections.Counter();pairs=collections.defaultdict(list);by=collections.defaultdict(collections.Counter)
    for r in y:
        a=pred[r['id']];actual=r['goal'];g=r['group'],r['lang']
        counts=dict(n=1,right=a==actual,selected=a is not None,wrong=a is not None and a!=actual,asked=a is None,
               ambiguous=actual is None,should_ask_and_did=a is None and actual is None,missed=a is None and actual is not None)
        z.update(counts);by[r['lang']].update(counts)
        if actual is not None:pairs[g].append(a==actual)
    assert all(len(v)==2 for v in pairs.values())
    z['pair_total']=len(pairs);z['both']=sum(all(v) for v in pairs.values())
    z['independent_pairs']=len({v[0] for v in pairs})
    for l in by:
        by[l]['pair_total']=sum(lang==l for g,lang in pairs)
        by[l]['both']=sum(lang==l and all(v) for (g,lang),v in pairs.items())
    return dict(**z,langs={l:dict(v) for l,v in by.items()})
def forecast(x,spec):
    return {r['id']:vote(r['text'],r['names'],spec) for r in x}
def seal():
    path=FOCUS/'frozen.json'
    manifest={p.relative_to(ROOT).as_posix():sha(p) for p in [Path(__file__),ROOT/'agent/role_task.py',ROOT/'FOCUS.md',FOCUS/'dataset.json']}
    if path.exists():
        cfg=read(path);assert cfg['manifest']==manifest;return cfg
    x,y=learn();xs=material('select');ys=material('select',True)
    log=[];models=[]
    for c in [.1,1.,10.]:
        fit=LogisticRegression(fit_intercept=False,solver='lbfgs',C=c,max_iter=300).fit(x,y)
        for margin in (0.,.25,1.,2.):
            spec=dict(kind='model',C=c,weights=fit.coef_[0].tolist(),margin=margin)
            z=assess(forecast(xs,spec),ys)
            log.append(dict(capacity=c,margin=margin,metrics=z));models.append(spec)
    winner=max(range(len(log)),key=lambda j:(log[j]['metrics']['both'],-log[j]['metrics']['wrong'],log[j]['metrics']['right']))
    result=dict(manifest=manifest,model=models[winner],trials=log,choice=winner,at=now())
    save(path,result);return result
def run():
    policy=seal()
    arms={k:dict(kind=k) for k in ('first','last','length','negation')}|{'model':policy['model']}
    out={}
    for tag in ['audit','synthetic']:
        data=material(tag)
        a={k:forecast(data,v) for k,v in arms.items()}
        file=FOCUS/f'{tag}_predictions.json.gz'
        if file.exists():assert json.loads(gzip.decompress(file.read_bytes()))==a
        else:atomic(file,gzip.compress(json.dumps(a,sort_keys=True,ensure_ascii=False).encode(),mtime=0))
        out[tag]=dict(sha=sha(file),pred=a)
    preds=FOCUS/'receipts.json'
    receipt=dict(policy=sha(FOCUS/'frozen.json'),pred={k:v['sha'] for k,v in out.items()})
    if preds.exists():assert read(preds)==receipt
    else:save(preds,receipt)
    report={}
    for tag,info in out.items():
        y=material(tag,True);d=report[tag]={k:assess(p,y) for k,p in info['pred'].items()}
        print(tag,[(k,z['both'],z['pair_total'],z['wrong'],z['missed']) for k,z in d.items()],flush=True)
    f=FOCUS/'results.json'
    if f.exists():assert read(f)==report
    else:save(f,report)
    return report
if __name__=='__main__':low_priority();run()

