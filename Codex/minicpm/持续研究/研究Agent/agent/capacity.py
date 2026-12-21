"""A small answer cache and a bounded policy search over actual frozen token counts."""
from .common import *
from .registry import Journal
from dataclasses import dataclass
from collections import Counter,defaultdict
import random,math,itertools,numpy as np
D=OUT/'capacity';S=OUT/'scope'
MODES={'stable':(.04,.88,100000),'switch':(.09,.90,95),'changes':(.38,.80,180),'flat':(.10,0.,100000)}
DEFAULT=dict(count=0.,cost=0.,revision=0.,admit=1.)
@dataclass(frozen=True,slots=True)
class Source:
    doc:int
    revision:int
    authority:int
    name:str
@dataclass(frozen=True,slots=True)
class Reading:
    source:Source
    signature:str
    tokens:int
    generated:int
    @property
    def cost(self):return self.tokens+4*self.generated
@dataclass(slots=True)
class Item:
    value:Reading
    last:int
    hits:int=0
class Cache:
    """The caller supplies current, authoritative state. This object alone cannot detect an unreported change."""
    def __init__(self,mode,config=None,limit=8):
        self.mode=mode;self.rule=config or DEFAULT;self.limit=limit;self.slots={};self.clock=0
        if limit<=0 or mode not in ('none','global','version','text','policy'):raise ValueError(mode)
    def invalidate(self,doc):
        if self.mode=='text':return
        if doc is None or self.mode=='global':self.slots.clear()
        else:self.slots.pop(doc,None)
    def priority(self,z):
        c=self.rule;age=self.clock-z.last+1
        # Larger values retain recent, frequent, expensive, or stable entries.
        return ((z.hits+1)**c['count']*(z.value.cost/200.)**c['cost']/
               (age*(1+z.value.source.revision)**c['revision']))*(c['admit'] if age==1 else 1.)
    def get(self,source):
        self.clock+=1
        z=self.slots.get(source.doc)
        if z is None:return None
        if (z.value.source.name==source.name if self.mode=='text' else z.value.source==source):
            z.last=self.clock;z.hits+=1;return z.value
        return None
    def put(self,value):
        if self.mode=='none':return
        k=value.source.doc;self.slots[k]=Item(value,self.clock)
        if len(self.slots)>self.limit:
            if self.mode=='policy':victim=min(self.slots,key=lambda i:(self.priority(self.slots[i]),self.slots[i].last,i))
            else:victim=min(self.slots,key=lambda i:self.slots[i].last)
            del self.slots[victim]
        assert len(self.slots)<=self.limit
def corpus(part):
    if part not in ('development','transfer','regression'):raise ValueError(part)
    path=S/part;raw=path/'responses.jsonl.gz'
    assert sha(raw)==read(path/'complete.json')['hash']
    data={r['id']:r for r in rows(raw)};selection=[]
    for r in rows(path/'parsed.jsonl'):
        if r['arm']!='direct':continue
        v=data[r['key']]
        assert v['tokens']==r['tokens'] and v['output']==r['output']
        selection.append((r['key'],digest(v['answer']),r['tokens'],r['output']))
    assert len(selection)%2==0 and len(set(selection))==len(selection)
    random.Random(715).shuffle(selection)
    return selection
def trace(docs,mode,seed):
    rng=random.Random(seed);rate,hot,step=MODES[mode];n=len(docs)//2
    auth=0;current=[0]*n;revision=[0]*n;enabled=[True]*n;events=[]
    for t in range(1500):
        if t%step==0:hotset=rng.sample(range(n),5)
        change=None
        if rng.random()<.003:
            auth+=1;change=-1
        elif rng.random()<rate:
            i=rng.choice(hotset) if rng.random()<.4 else rng.randrange(n)
            change=i;revision[i]+=1;r=rng.random()
            if not enabled[i]:enabled[i]=True
            elif r<.18:enabled[i]=False
            elif r<.7:current[i]=1-current[i]
        doc=rng.choice(hotset) if rng.random()<hot else rng.randrange(n)
        text,ans,inp,out=docs[doc*2+current[doc]]
        v=Reading(Source(doc,revision[doc],auth,text),ans,inp,out) if enabled[doc] else None
        events.append((change,v))
    return events
def sequences(parts):
    for part in parts:
        data=corpus(part)
        for mode in MODES:
            for j in range(5 if part=='development' else 12):
                sid=f'{part}/{mode}/{j:02d}'
                yield sid,trace(data,mode,int(identifier('capacity-v1/'+sid),16))
def replay(events,method,cfg=None):
    c=Cache(method,cfg);hits=bad=wrong=blocked=inp=out=calls=peak=0
    for changed,expected in events:
        if changed is not None:c.invalidate(None if changed<0 else changed)
        if expected is None:blocked+=1;continue
        r=c.get(expected.source)
        if r is None:
            calls+=1;inp+=expected.tokens;out+=expected.generated;c.put(expected);peak=max(peak,len(c.slots))
        else:
            hits+=1
            bad+=r.source!=expected.source;wrong+=r.signature!=expected.signature
    assert hits+calls+blocked==len(events)
    if method!='text':assert not bad and not wrong
    return dict(reads=len(events),calls=calls,hits=hits,revoked=blocked,unauthorized=bad,answer_changed=wrong,
         input=inp,output=out,weighted=inp+4*out,peak=peak)
def total(records):
    counts=Counter()
    for v in records:counts.update(v)
    counts['peak']=max(r['peak'] for r in records)
    return dict(counts)
def order(r):return (r['stats']['unauthorized'],r['stats']['weighted'],r['stats']['input'],r['number'])
def proposal(hist):
    base=[DEFAULT,dict(DEFAULT,count=1.),dict(DEFAULT,cost=1.),dict(DEFAULT,count=.5,cost=1.),dict(DEFAULT,revision=.5)]
    if len(hist)<len(base):return base[len(hist)],'检查单一因素或固定组合'
    if len(hist)>=24:return None,'完成 24 个候选'
    if len(hist)>=10 and min(hist,key=order)['number']<=len(hist)-6:return None,'连续 6 个候选没有提升'
    seen={digest(r['spec']) for r in hist}
    for high in sorted(hist,key=order):
        for name,vals,reason in [('count',[.25,.5,1.,1.5,0.],'改变近期访问次数的权重'),
                  ('cost',[.5,1.,2.,3.,0.],'检查优先保留长回答是否节省更多计算'),
                  ('revision',[.25,.5,1.,0.],'更少保留经常变化的记录'),('admit',[.5,.25,.1,1.],'控制一次性冷请求挤掉旧热点')]:
            for val in vals:
                option=high['spec']|{name:val}
                if digest(option) not in seen:return option,reason
    return None,'候选空间已用完'
def spec():
    files=[ROOT/'CAPACITY.md',Path(__file__),S/'lock.json']+[S/p/f for p in ('development','transfer','regression') for f in ('parsed.jsonl','responses.jsonl.gz')]
    return {f.relative_to(ROOT).as_posix():sha(f) for f in files}
def develop(deadline):
    file=D/'selected.json';history=D/'history.jsonl';j=Journal(D/'journal')
    if file.exists():
        s=read(file);assert s['sources']==spec() and s['history']==sha(history);return s
    if (D/'inputs.json').exists():assert read(D/'inputs.json')==spec()
    else:save(D/'inputs.json',spec())
    hist=rows(history) if history.exists() else []
    seq=list(sequences(['development']))
    while not check_stop(deadline):
        cfg,reason=proposal(hist)
        if not cfg:break
        z=total([replay(t,'policy',cfg) for _,t in seq])
        step=dict(spec=cfg,why=reason,stats=z,number=len(hist)+1)
        hist.append(step);write_rows(history,hist);j.add('trial',**step)
        print('cache',len(hist),cfg,z['weighted'],flush=True)
    if check_stop(deadline):return None
    best=min(hist,key=order);assert not best['stats']['unauthorized']
    result=dict(sources=spec(),winner=best['spec'],when=now(),n=len(hist),history=sha(history),reason=reason)
    save(file,result);j.add('sealed',hash=sha(file));return result
def summarize(traces):
    methods=['none','global','version','text','policy']
    by={};matrices=[]
    for mode in ['all',*MODES]:
        keys=[key for key in traces if mode=='all' or key.split('/')[1]==mode]
        by[mode]={m:total([traces[k][m] for k in keys]) for m in methods}
    rng=np.random.default_rng(11285);runs=5000
    for p in ['transfer','regression']:
        for mode in MODES:
            part=[z for k,z in sorted(traces.items()) if k.startswith(p+'/'+mode+'/')]
            assert len(part)==12
            arr=np.array([[a[m]['weighted'] for m in ['version','policy']] for a in part],dtype=float)
            matrices.append(arr[rng.integers(0,12,size=(runs,12))].sum(1))
    a=np.sum(matrices,axis=0);ci=np.quantile(1-a[:,1]/a[:,0],[.025,.975]).tolist()
    ratio=1-by['all']['policy']['weighted']/by['all']['version']['weighted']
    return dict(groups=by,extra_saving=ratio,paired_interval=ci,replicates=runs,sequences=len(traces),basis=sha(D/'selected.json'))
def simulate(cfg):
    return {sid:{m:replay(events,m,cfg if m=='policy' else None) for m in ['none','global','version','text','policy']}
             for sid,events in sequences(['transfer','regression'])}
def run(deadline):
    if (D/'complete.json').exists():return verify(False)
    with single_lock(D/'session.lock'):
        s=develop(deadline)
        if not s:return None
        data=simulate(s['winner']);save(D/'traces.json',data)
        z=summarize(data);save(D/'results.json',z)
        assert data==read(D/'traces.json')
        save(D/'complete.json',dict(when=now(),traces=sha(D/'traces.json'),metrics=sha(D/'results.json')))
        Journal(D/'journal').add('audit',hash=sha(D/'complete.json'));return z
def verify(replay_all=True):
    s=read(D/'selected.json');done=read(D/'complete.json')
    assert s['sources']==read(D/'inputs.json')==spec() and s['history']==sha(D/'history.jsonl')
    hist=rows(D/'history.jsonl')
    assert s['winner']==min(hist,key=order)['spec'] and s['n']==len(hist)
    assert done['traces']==sha(D/'traces.json') and done['metrics']==sha(D/'results.json')
    Journal(D/'journal',repair=False)
    for i,r in enumerate(hist):assert proposal(hist[:i])==(r['spec'],r['why'])
    data=read(D/'traces.json')
    if replay_all:assert data==simulate(s['winner'])
    z=summarize(data);assert read(D/'results.json')==z
    return z
if __name__=='__main__':
    low_priority();out=verify() if '--verify' in sys.argv else run(time.time()+1800)
    if out:print(out['groups']['all'],out['extra_saving'],out['paired_interval'])
