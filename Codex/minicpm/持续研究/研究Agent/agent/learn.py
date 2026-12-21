"""Private-by-default CPU research loop for bilingual scope decisions.
No network, no outside tools, no reading final answers while generating candidates.
"""
from .common import *
set_local(1)
from .grammar import parse,apply,grid
from .scope_data import questions,labels,language,SOURCE_DIR
from .registry import Journal,publish,brief,monitor
from dataclasses import dataclass,asdict
import collections,statistics,math,re,unicodedata,itertools
from collections import Counter,defaultdict
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.feature_extraction.text import TfidfVectorizer
from scipy.sparse import hstack,csr_matrix
KEYS=tuple(sorted(grid))
CHOICES=('WRITE','CANCEL','ASK','DEFER')
def canonical(t):
    return re.sub(r'\s+','',parse(unicodedata.normalize('NFKC',t))[0]).lower()
def canonical_source(row):return identifier(canonical(row['text']))
def schema(row):
    if type(row) is not dict or set(row)!={'id','text','cluster','action','targets'}:raise ValueError('expected id, text, cluster, action and targets')
    if any(type(row[k]) is not str or not row[k].strip() for k in ['id','text','cluster','action']):raise ValueError('missing fields')
    if len(row['text'])>2000 or len(row['cluster'])>128 or len(row['id'])>128:raise ValueError('row exceeds limit')
    a=row['action'];t=row['targets']
    if type(t) is not list or a not in CHOICES or bool(t)!=(a=='WRITE') or len(set(t))!=len(t) or not set(t)<=grid:raise ValueError('invalid label')
    return dict(row,targets=sorted(t))
def validate_sets(samples,testing):
    groups=Counter(r['cluster'] for r in samples)
    if len(groups)<12 or len({r['cluster'] for r in testing})<5:raise ValueError('use at least 12 development and 5 audit clusters')
    if {r['cluster'] for r in testing}&groups.keys():raise ValueError('cluster leakage')
    for rs in [samples,testing]:
        if len(rs)!=len({r['id'] for r in rs}):raise ValueError('repeated id')
        if len(rs)>4000:raise ValueError('batch too large; use several experiments')
    if {r['id'] for r in samples}&{r['id'] for r in testing}:raise ValueError('reused id')
    if {canonical_source(r) for r in testing}&{canonical_source(r) for r in samples}:raise ValueError('overlapping normalized input')
    if not set(CHOICES)<={r['action'] for r in samples}:raise ValueError('include four decisions in development')
    # Within development, keep identical normalized presentations together, even across declared groups.
    parent={g:g for g in groups}
    def find(g):
        while parent[g]!=g:
            parent[g]=parent[parent[g]];g=parent[g]
        return g
    overlap={}
    for r in samples:
        d=canonical_source(r);g=r['cluster']
        if d in overlap:
            prev=find(overlap[d]);cur=find(g)
            if prev!=cur:parent[max(prev,cur)]=min(prev,cur)
        else:overlap[d]=g
    seen=sorted({find(k) for k in parent},key=lambda z:identifier('scope/01/'+z))
    if len(seen)<10:raise ValueError('too few distinct normalized families')
    select=set(seen[:max(3,round(len(seen)*.30))])
    train=[v for v in samples if find(v['cluster']) not in select];comparison=[v for v in samples if find(v['cluster']) in select]
    assert len(train)+len(comparison)==len(samples) and not {canonical_source(v) for v in train}&{canonical_source(v) for v in comparison}
    return train,comparison
def old_rows():
    def get(split):
        index=labels(split)
        return [schema(dict(id=r['id'],text=r['text'],cluster=split+'/'+index[r['id']]['cluster'],action=index[r['id']]['action'],
                            targets=index[r['id']]['targets'])) for r in questions(split)]
    return get('calibration'),sum([get(x) for x in ['development','transfer','regression']],[])
def template_data():
    z=rows(SOURCE_DIR/'templates.jsonl')
    out=[]
    for j,r in enumerate(z):
        a,t=apply(r['text'],r['label'])
        out.append(dict(text=r['text'],id='t'+str(j),cluster='old-template/'+str(j//4),action=a,targets=t))
    return out
def create_batch(root,dev,audit,known=None,builtin=False):
    dev=[schema(v) for v in dev];audit=[schema(v) for v in audit]
    train,compare=validate_sets(dev,audit)
    # Old manually generated sentences must not overlap a new user's evaluation data.
    extra=template_data()
    original={canonical_source(r) for r in extra}
    if original&{canonical_source(r) for r in dev+audit}:raise ValueError('overlap with seed templates')
    fingerprints=sorted({canonical_source(r) for r in dev+audit})
    if set(fingerprints)&set(known or []):raise ValueError('already included in a previous study')
    code=digest(dict(train=train,compare=compare,audit=audit))[:16]
    home=root/code
    if (home/'study.json').exists():return home
    home.mkdir(parents=True,exist_ok=True)
    write_rows(home/'allowed'/'train.jsonl',train);write_rows(home/'allowed'/'compare.jsonl',compare)
    write_rows(home/'sealed'/'questions.jsonl',[dict(id=r['id'],text=r['text']) for r in audit])
    write_rows(home/'sealed'/'references.jsonl',[{k:v for k,v in r.items() if k!='text'} for r in audit])
    hashes={p.relative_to(home).as_posix():sha(p) for p in [home/'allowed'/'train.jsonl',home/'allowed'/'compare.jsonl',
             home/'sealed'/'questions.jsonl',home/'sealed'/'references.jsonl']}
    save(home/'study.json',dict(code=code,hashes=hashes,canonical=fingerprints,clusters=sorted({identifier(v['cluster']) for v in dev+audit}),
             builtin=builtin,train=len(train),comparison=len(compare),audit=len(audit),seed=sha(SOURCE_DIR/'templates.jsonl'),created=now()))
    return home
KEEP=re.compile(r'\b(?:not|except|leave|unchanged|keep|preserve|but|skip|apart|exclude|instead|without|reference|read.only|retain|cancel|only)\b|不动|无需|不要|不改|保持|保留|只读|除了|跳过|例外|除外|撤|别改|只给|只改|其余|照旧|参照|以外',re.I)
CHANGE=re.compile(r'\b(?:update|set|change|modify|replace|fix|fill|edit|mark|increase|adjust|enter|correct|write|add|copy|reduce)\b|更新|改为|调到|设为|写入|填|清零|换成|调高|修改|更正|改成|登记|加上',re.I)
SPLIT=re.compile(r'[；。!?！？;，,.\n]+|\b(?:but|except|however|instead|correction|actually)\b',re.I)
def represent(t,k,style):
    text,gs,xs=parse(t);a,b=k.split('.')
    def rep(x,keys,other):
        return x if style=='rich' else other
    if a in gs:text=text.replace(f'[SITE{gs.index(a)+1}]',' [ROW*] ')
    if b in xs:text=text.replace(f'[ITEM{xs.index(b)+1}]',' [COL*] ')
    if style in ('scope','rich','local'):
        text=re.sub(r'\[SITE\d+\]',' [other.row] ',text)
        text=re.sub(r'\[ITEM\d+\]',' [other.col] ',text)
    if style=='plain':return text,()
    row='['+a+']';col='['+b+']'
    R=[i for i in range(len(t)) if t.startswith(row,i)]
    C=[i for i in range(len(t)) if t.startswith(col,i)]
    parts=SPLIT.split(t)
    statuses=[]
    for x in parts:
        statuses.append((row in x,col in x,bool(KEEP.search(x)),bool(CHANGE.search(x))))
    both=[p for p in statuses if p[0] and p[1]]
    has=[p for p in statuses if p[0] or p[1]]
    dist=min([abs(r-c) for r in R for c in C] or [99])
    f=[bool(R),bool(C),bool(R and C),len(R)/4,len(C)/4,len(gs)/4,len(xs)/3,len(gs)==1 and bool(R),len(xs)==1 and bool(C),
       not gs,not xs,dist<=6,dist<=14,dist<=40,bool(both),len(both)/4,bool(has)]
    if style in ('rich','local'):
        f+=[any(p[2] for p in both),any(p[3] for p in both),any(p[2] for p in has),any(p[3] for p in has),
             len(both)>0 and both[-1][2],len(has)>0 and has[-1][2],len(has)>0 and has[-1][3],
             bool(gs) and gs[-1]==a,bool(xs) and xs[-1]==b,bool(gs) and gs[0]==a,bool(xs) and xs[0]==b,
             a in gs and b in xs and gs.index(a)==xs.index(b),bool(KEEP.search(t)),bool(CHANGE.search(t))]
    if style=='local':
        focus=sorted(set(R+C));fragments=[]
        for i in focus:
            part=t[max(0,i-18):i+26].replace(row,'[R]').replace(col,'[C]')
            fragments.append(parse(part)[0])
        text+=' <FOCUS> '+' <SEP> '.join(fragments)
    return text,tuple(map(float,f))
@dataclass(frozen=True)
class Hypothesis:
    style:str='plain'
    strength:float=5.0
    threshold:float=.50
    extra:str='mix'
    weight:str='balanced'
    gate:float=0.
    gate_action:float=0.
    def name(self):return digest(asdict(self))[:12]
def predict_key(c):return (c.style,c.strength,c.extra,c.weight)
def classifier(c):
    return LogisticRegression(C=c.strength,solver='liblinear',max_iter=800,class_weight=c.weight if c.weight=='balanced' else None,random_state=116)
def training_material(train,c):
    if c.extra=='seed':return template_data()
    if c.extra=='mix':return template_data()+train
    return train
class Features:
    def __init__(self,train,queries,c):
        self.c=c;self.samples=training_material(train,c)
        rows_=self.samples+queries
        self.size=len(self.samples)
        words=[parse(r['text'])[0] for r in rows_]
        gram=TfidfVectorizer(analyzer='char',ngram_range=(2,5),sublinear_tf=True,min_df=2).fit(words[:self.size])
        self.X=gram.transform(words)
        self.Y=[r['action'] for r in self.samples];self.indices=[i for i,y in enumerate(self.Y) if y=='WRITE']
        if len(set(self.Y))<2 or not self.indices:raise ValueError('need multiple outcomes and writes')
        self.G=[];self.golds=[];allparts=[];matrices=[]
        for j in self.indices+list(range(self.size,len(rows_))):
            t=rows_[j]['text']
            for k in KEYS:
                s,feat=represent(t,k,c.style);allparts.append(s);matrices.append(feat)
                if j<self.size:self.golds.append(int(k in rows_[j]['targets']))
        cut=len(self.golds);assert cut
        vec=TfidfVectorizer(analyzer='char',ngram_range=(2,5),sublinear_tf=True,min_df=2).fit(allparts[:cut])
        matrix=vec.transform(allparts)
        if matrices and len(matrices[0]):
            matrix=hstack([matrix,csr_matrix(np.array(matrices,dtype=float))],format='csr')
        self.M=matrix
    def fit(self,c):
        action=LogisticRegression(C=c.strength,max_iter=800,class_weight='balanced' if c.weight=='balanced' else None,solver='lbfgs',random_state=116)
        action.fit(self.X[:self.size],self.Y)
        probability=action.predict_proba(self.X[self.size:]);labels=action.classes_
        n=len(self.golds)
        if len(set(self.golds))<2:
            p=np.full((len(probability),len(KEYS)),float(self.golds[0]))
        else:
            cell=classifier(c).fit(self.M[:n],self.golds)
            p=cell.predict_proba(self.M[n:])[:,1].reshape(-1,len(KEYS))
        return [(str(labels[i]),float(v[i]),list(map(float,b))) for v,b in zip(probability,p,strict=True) for i in [int(np.argmax(v))]]
def decide(pred,c):
    k,p,values=pred
    if k!='WRITE':return [k,[]]
    target=[z for z,v in zip(KEYS,values) if v>=c.threshold]
    chosen=[v for v in values if v>=c.threshold]
    if not target or p<c.gate_action or min(chosen)<c.gate:return ['HOLD',[]]
    return ['WRITE',target]
def measure(predicted,truth):
    z=Counter()
    for a,r in zip(predicted,truth,strict=True):
        y=[r['action'],r['targets']];ok=a==y;wr=a[0]=='WRITE';req=y[0]=='WRITE'
        z.update(n=1,exact=ok,good_write=ok and wr,wrong_write=wr and not ok,missed=req and not wr,write=wr,need=req,wrong_scope=wr and req and not ok,
                 unexpected=wr and not req,unresolved=a[0]=='HOLD',extra_cells=len(set(a[1])-set(y[1])),omitted_cells=len(set(y[1])-set(a[1])))
    assert z['good_write']+z['wrong_scope']+z['missed']==z['need']
    # Score changes with the cost preference. We always retain the complete confusion counts.
    z['utility']=z['exact']-3*z['wrong_write']-.25*z['unresolved']-(z['n']-z['exact']-z['wrong_write']-z['unresolved'])
    z['min_coverage']=int(z['write']>=max(1,math.ceil(z['need']*.45)))
    return dict(z)
def objective(r):
    v=r['metrics']
    return (v['min_coverage'],v['utility'],v['good_write'],-v['wrong_write'],v['exact'],-v['omitted_cells'])
def propose(hist):
    initial=[Hypothesis(extra='seed'),Hypothesis(),Hypothesis(style='scope'),Hypothesis(style='rich'),Hypothesis(style='local')]
    for h in initial:
        if not any(h.name()==row['key'] for row in hist):return h,'基线或结构对照'
    if len(hist)>=28:return None,'本批候选上限'
    if len(hist)>=15 and max(map(objective,hist[-8:]))<=max(map(objective,hist[:-8])):return None,'连续八轮没有改善'
    good=max(hist,key=objective);best=good['cfg'];v=good['metrics']
    pool=[]
    if v['extra_cells']>v['omitted_cells']*.5 or v['wrong_write']>0:
        for value in [.65,.78,.88,.95]:
            pool.append((dict(threshold=value),'多选或错写，检验更严格的逐格门槛'))
        for value in [.5,.7,.85]:
            pool.append((dict(gate_action=value),'先核验写入动作的置信度'))
        for value in [.7,.85]:pool.append((dict(gate=value),'任一拟写入格存疑时整批转确认'))
    if v['missed'] or v['omitted_cells']:
        for value in [.4,.3]:pool.append((dict(threshold=value),'降低逐格门槛，检查能否补回漏项'))
    for style in ['rich','scope','local','plain']:pool.append((dict(style=style),'保持决策规则，换作用范围特征'))
    for factor in [1.,15.]:pool.append((dict(strength=factor),'保持表示，调整正则强度'))
    pool += [(dict(weight='natural'),'比较自然频率和均衡权重'),(dict(extra='train'),'只用历史真实表述形式的合成请求')]
    seen={x['key'] for x in hist}
    for change,why in pool:
        candidate=Hypothesis(**(best|change))
        if candidate.name() not in seen:return candidate,why
    return None,'当前假设邻域已用完'
def probabilities(train,visible,c):
    return Features(train,visible,c).fit(c)
def validation_stats(home):
    a=read(home/'study.json')
    for k,h in a['hashes'].items():
        if sha(home/k)!=h:raise ValueError('study inputs changed')
    assert sha(SOURCE_DIR/'templates.jsonl')==a['seed']
    return a
def choose_only(home,stop_at,max_new=100):
    manifest=validation_stats(home);allowed=home/'allowed';trials=home/'trials'
    journal=Journal(home/'journal')
    lock=dict(version=sha(Path(__file__)),labels=manifest['hashes'],protocol=sha(ROOT/'LOOP.md'),grammar=sha(ROOT/'agent/grammar.py'))
    if (home/'inputs.json').exists():
        if read(home/'inputs.json')!=lock:raise ValueError('new software or inputs require a new study version')
    else:save(home/'inputs.json',lock)
    if (home/'frozen.json').exists():return read(home/'frozen.json')
    train=rows(allowed/'train.jsonl');dev=rows(allowed/'compare.jsonl')
    # Only the visible, unlabelled fields enter inference.
    x=[dict(id=r['id'],text=r['text']) for r in dev]
    hist=rows(home/'history.jsonl') if (home/'history.jsonl').exists() else []
    cache={};n=0
    while not check_stop(stop_at):
        cfg,reason=propose(hist)
        if cfg is None:break
        if n>=max_new:return None
        begin=time.monotonic();n+=1
        trial=trials/cfg.name()
        journal.add('hypothesis',cfg=asdict(cfg),reason=reason)
        key=predict_key(cfg)
        if key not in cache:cache[key]=probabilities(train,x,cfg)
        pred=[decide(v,cfg) for v in cache[key]]
        write_rows(trial/'predictions.jsonl',[dict(id=r['id'],answer=a) for r,a in zip(dev,pred)])
        result=dict(key=cfg.name(),cfg=asdict(cfg),number=len(hist)+1,reason=reason,seconds=round(time.monotonic()-begin,4),metrics=measure(pred,dev))
        result['best']=not hist or objective(result)>max(map(objective,hist))
        hist.append(result);save(trial/'result.json',result);write_rows(home/'history.jsonl',hist)
        journal.add('decision',key=result['key'],metrics=result['metrics'],incumbent=result['best'])
        monitor(home,dict(phase='development',trial=len(hist),pid=os.getpid(),current=result))
        print('scope',len(hist),reason,result['metrics']['exact'],result['metrics']['wrong_write'],flush=True)
    if check_stop(stop_at):return None
    winner=max(hist,key=objective)
    chosen={'at':now(),'config':winner['cfg'],'first':hist[0]['cfg'],'selected':winner['key'],'history':sha(home/'history.jsonl'),'reason':reason,'n':len(hist)}
    save(home/'frozen.json',chosen);journal.add('freeze',digest=sha(home/'frozen.json'))
    return chosen
def infer_audit(home):
    if (home/'audit_predictions.jsonl').exists():
        if sha(home/'audit_predictions.jsonl')!=read(home/'audit_commit.json')['pred']:raise ValueError('prediction hash')
        return
    cfg=read(home/'frozen.json')
    assert cfg['history']==sha(home/'history.jsonl')
    dev=rows(home/'allowed/train.jsonl')+rows(home/'allowed/compare.jsonl');visible=rows(home/'sealed/questions.jsonl')
    assert all(set(r)=={'id','text'} for r in visible)
    out=[dict(id=r['id']) for r in visible]
    for arm in ['first','config']:
        h=Hypothesis(**cfg[arm]);z=probabilities(dev,visible,h)
        for i,r in enumerate(z):out[i][arm]=decide(r,h)
    file=home/'audit_predictions.jsonl';write_rows(file,out)
    save(home/'audit_commit.json',dict(when=now(),pred=sha(file),frozen=sha(home/'frozen.json'),n=len(out)))
def audit(home):
    seal=read(home/'audit_commit.json');assert seal['frozen']==sha(home/'frozen.json') and seal['pred']==sha(home/'audit_predictions.jsonl')
    cases=rows(home/'audit_predictions.jsonl');gold={r['id']:r for r in rows(home/'sealed/references.jsonl')}
    assert len(gold)==len(cases)==len({r['id'] for r in cases})
    truth=[gold[r['id']] for r in cases]
    results={k:measure([r[k] for r in cases],truth) for k in ('first','config')}
    a=results['first'];b=results['config']
    reasons=[]
    if b['wrong_write']>a['wrong_write']:reasons.append('比原方法多误写')
    if b['good_write']<a['good_write']:reasons.append('比原方法少写对')
    if b['utility']<=a['utility']:reasons.append('固定偏好下没有严格改善')
    if not b['min_coverage']:reasons.append('自动写入数量未达到预先约定的下限')
    deltas=defaultdict(lambda:Counter())
    for r,g in zip(cases,truth):
        x=measure([r['first']],[g]);y=measure([r['config']],[g])
        for k in ('exact','good_write','wrong_write','missed','utility'):deltas[k][g['cluster']]+=y[k]-x[k]
    intervals={}
    for k,v in deltas.items():
        vals=np.array(list(v.values()));rng=np.random.default_rng(62413)
        totals=np.concatenate([rng.choice(vals,size=(500,len(vals)),replace=True).sum(1) for _ in range(10)])
        intervals[k]=dict(delta=float(vals.sum()),ci=np.quantile(totals,[.025,.975]).tolist())
    if intervals['utility']['ci'][0]<=0:reasons.append('场景配对区间未支持稳健提升')
    out=dict(metrics=results,change=intervals,eligible=not reasons,why=reasons,clusters=len(set(g['cluster'] for g in truth)),
             decision='research_candidate' if not reasons else 'keep_baseline')
    save(home/'result.json',out)
    return out
def run_study(home,deadline,max_new=100):
    with single_lock(home/'session.lock'):
        chosen=choose_only(home,deadline,max_new)
        if not chosen:return 'paused'
        infer_audit(home)
        if (home/'complete.json').exists():
            assert sha(home/'result.json')==read(home/'complete.json')['result'];return 'complete'
        final=audit(home);j=Journal(home/'journal');j.add('one_shot_audit',status=final['decision'],sha=sha(home/'result.json'))
        save(home/'complete.json',dict(result=sha(home/'result.json'),when=now(),policy=sha(home/'frozen.json')))
        monitor(home,dict(phase='complete',decision=final['decision']))
        return 'complete'
def run_builtin(root):
    train,audit=old_rows()
    return create_batch(root,train,audit,builtin=True)
if __name__=='__main__':
    low_priority()
    folder=run_builtin(OUT/'renewal');print(folder.name,flush=True);print(run_study(folder,time.time()+3600),flush=True)

