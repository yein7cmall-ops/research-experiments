"""Retrospective replay. The RTL receives a prefix and a question, never the target label.
Run via bash replay/run.sh; Windows replay verification: py -3.12 -B -S -X utf8 replay/run.py audit
"""
from pathlib import Path
import sys,json,hashlib,collections
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent));sys.path.insert(0,str(D.parent/'checks'))
from link import frame,unpack,explain,seal,need
from audit import verify

def read(name):return json.loads((D/name).read_bytes())
def retain(name,obj):
    path=D/name
    if path.exists():need(read(name)==obj,'changed '+name)
    else:
        with path.open('x',encoding='utf8') as f:json.dump(obj,f,ensure_ascii=False,indent=2)

def plan():
    paths=['design.json','contexts.json','review.json','run.py','run.sh','../link.py','../checks/audit.py','../checks/tb.sv']
    paths+=['../rtl/'+f.name for f in sorted((D.parent/'rtl').glob('*.v'))]
    return {k:hashlib.sha256((D/k).read_bytes()).hexdigest() for k in paths}

def make(known,ev,arm,drop=None):
    # `known` is a copy of the earlier events and their labels only.
    earlier=[(r,y) for r,y in known if r['episode']!=ev['episode'] and r['episode']!=drop]
    if arm=='no_same_system':earlier=[(r,y) for r,y in earlier if r['x'][2]!=ev['x'][2]]
    if arm=='no_same_pattern':earlier=[(r,y) for r,y in earlier if r['x'][1:]!=ev['x'][1:]]
    def show(r):
        x=r['x'][:]
        if arm=='only_id':x[1:]=[0]*3
        if arm.startswith('minus_'):x[{'minus_class':1,'minus_system':2,'minus_state':3}[arm]]=0
        return [1,7]+x+[1]
    ys=[y for _,y in earlier]
    if arm=='permuted_labels':ys=ys[1:]+ys[:1]
    if arm=='flipped_past':ys=[4-y for y in ys]
    db=[]
    for (r,_),label in zip(earlier,ys,strict=True):
        assert r['when']<ev['when'] and r['episode']!=ev['episode']
        group=99 if arm=='grouped_hardware' and r['x'][2]==2 else r['episode']
        db.append({'id':r['id'],'record':show(r)+[r['when'],group,1,label]})
    return dict(id=ev['id'],arm=arm,removed=drop,train=db,q=show(ev)+[ev['when']-1])

def scenarios(gold):
    cfg=read('contexts.json');arms=read('design.json')['variants'];res=[];known=[]
    for t in sorted(set(r['when'] for r in cfg['reports'])):
        batch=[r for r in cfg['reports'] if r['when']==t]
        for row in batch:
            for arm in arms:res.append(make(known,row,arm))
            for group in sorted({r['episode'] for r,y in known}-{row['episode']}):res.append(make(known,row,'past',group))
        # A later outcome is never passed back to an earlier query, even for same-turn rows.
        known.extend((r,gold[r['id']][0]) for r in batch)
    return res

def requests(c):
    data=[(1,[0]*11)]+[(2,r['record']) for r in c['train']]+[(3,c['q']+[0]*3)]*2
    return [frame(op,i,v) for i,(op,v) in enumerate(data)]

def checks(gold,cs):
    for k in gold:
        changed=dict(gold);changed[k]=[4-gold[k][0]]
        alt=scenarios(changed)
        assert [requests(c) for c in cs if c['id']==k]==[requests(c) for c in alt if c['id']==k]
    for c in cs:
        assert not any(r['id']==c['id'] or r['record'][7]>c['q'][7] for r in c['train'])
        assert requests(c)[-1][12:15]==bytes(3)

def observe(cs,wire):
    at=0;observed=[]
    for c in cs:
        req=requests(c);rx=wire[at:at+len(req)];at+=len(req)
        replies=[unpack(r,bytes.fromhex(z)) for r,z in zip(req,rx,strict=True)]
        need(replies[0]==bytes(16) and replies[-1]==replies[-2],'reset/query echo')
        for i,record in enumerate(c['train']):
            need(replies[i+1]==bytes([i+1,0,0,0,0]+record['record']),'training echo')
        d=explain(replies[-1],c['train']);rows=[r['record'] for r in c['train']]
        verify(rows,c['q'],explain(replies[-1],[{'id':i} for i in range(len(rows))]))
        observed.append(dict(**c,decision=d,uart=rx))
    need(at==len(wire),'unconsumed frames');return observed

def summarize(trace,gold):
    scored=[];control={}
    for c in trace:
        k=c['id'];d=c['decision'];r=c['train'];v=d['degree'] if d['status']=='hypothesis' else None
        if c['removed'] is not None:
            control.setdefault(k,[]).append([c['removed'],v]);continue
        ys=[e['record'][-1] for e in r];freq=collections.Counter(ys)
        majority=3 if freq[3]>freq[1] else 1 if freq[1]>freq[3] else None
        last=next((e['record'][-1] for e in reversed(r) if e['record'][3:6]==c['q'][3:6]),None)
        scored.append(dict(id=k,arm=c['arm'],truth=gold[k][0],value=v,status=d['status'],majority=majority,last=last,support=d['evidence'],outside=d['outside'],mask=d['example_mask'],ticks=d['first_spike']))
    groups={}
    for arm in read('design.json')['variants']:
        z=[x for x in scored if x['arm']==arm];hits=[r for r in z if r['value'] is not None];groups[arm]=dict(total=len(z),issued=len(hits),agree=sum(r['value']==r['truth'] for r in hits),wrong=sum(r['value']!=r['truth'] for r in hits),conflict=sum(x['status']=='conflict' for x in z),unresolved=sum(x['status']=='unknown' for x in z),maj_agree_on_issued=sum(r['majority']==r['truth'] for r in hits),last_agree_on_issued=sum(r['last']==r['truth'] for r in hits))
    return dict(scope='人工脱敏编码的历史回放，RTL 仿真，不是实板或用户盲测。',trace_digest=seal(trace),counts=groups,details=[{**r,'drop_source':control.get(r['id'],[])} for r in scored if r['arm']=='past'],by_arm=scored)

def main():
    mode=sys.argv[1];gold=read('review.json')['decisions'];cs=scenarios(gold);checks(gold,cs)
    if mode=='lock':retain('plan.json',plan());print('frozen',seal(plan()));return
    need(read('plan.json')==plan(),'inputs changed')
    if mode=='prepare':
        with Path('wire.in').open('x') as f:
            for c in cs:
                for req in requests(c):f.write(req[::-1].hex()+'\n')
        return
    if mode=='capture':
        lines=Path('wire.log').read_text().splitlines();need(any(l.startswith('PASS') for l in lines),'simulation stopped')
        wire=[bytes.fromhex(l.split()[1])[::-1].hex() for l in lines if l.startswith('RX ')]
        obs=observe(cs,wire);retain('locked_trace.json',dict(source='RTL simulation',payload=obs,digest=seal(obs)))
        print('captured before scoring:',len(wire),seal(obs));return
    need(mode in ['audit','score'],'invalid mode')
    locked=read('locked_trace.json');z=locked['payload'];need(locked['digest']==seal(z),'trace mismatch')
    need(z==observe(cs,[f for c in z for f in c['uart']]),'non-reproducible trace');out=summarize(z,gold)
    if mode=='score':retain('results.json',out)
    need(out==read('results.json'),'invalid result')
    for arm,x in out['counts'].items():print(arm,'issued,agree,majority,repeat:',*[x[f] for f in ['issued','agree','maj_agree_on_issued','last_agree_on_issued']])
    print('issued:',[x for x in out['details'] if x['value'] is not None]);print('all reference, cutoff and target-flip checks passed')
if __name__=='__main__':main()
