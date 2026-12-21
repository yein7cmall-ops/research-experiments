"""Anonymous functional category transfer: same sensory multiset, different shared effects.
Only send stimulus bits and trial boundaries. Never present the two-step test chain during training.
"""
from link import *
from test import patterns
import random,statistics,itertools,sys
spec={'seeds':[61001,61016],'primary':'Expose four unrelated stimuli to two outcomes, then expose each outcome to a further consequence in separate episodes. Test novel one-bit changes of each original cue. Require shared first and shared second activation within the learned co-effect classes, absence of the alternative consequence, and loss of second activation when the intermediate cell alone is prevented from firing. Crossed training exchanges effect assignment of two previously dissimilar items. Host never sends a class ID or goal. No direct stimulus-consequence episodes. Same exposure counts. Shuffled pairings and reverse order are controls.',
 'gates':'16 rewired seeds with 4 variants each, 2 learned mappings. Require >=14 seeds perfect on both mappings, causal cut and no direct edge; <=2 perfect in each control. Prototype coverage is reported separately. A bounded learned shared-effect equivalence, not lexical or semantic understanding.'}
def design():return {'spec':spec,'pins':{f:sha(R/f) for f in ('transfer.py','link.py','test.py','growth.v','counter.v','hh_latency.v','twin_b.v','trace_uart.v')}}

def sequence(seed,mode):
    rng=random.Random(seed*1151);wires=rng.sample(range(16),16);x=[sum(1<<wires[k] for k in range(16) if v>>k&1) for v in patterns]
    initial=rng.sample(range(8),8);m={u:initial.index(u) for u in initial};bind=[4,4,5,5] if mode!='cross' else [4,5,4,5]
    jobs=[(24,RESET)]+[sample(x[u],True) for u in initial]
    for rep in range(6):
        order=rng.sample(range(4),4)
        for u in order:
            a,b=(u,bind[u] if mode!='shuffle' else 4+((u+rep)%2))
            if mode=='reverse':a,b=b,a
            jobs.extend([sample(x[a],True),sample(x[b])])
    for rep in range(4):
        for u in [4,5]:jobs.extend([sample(x[u],True),sample(x[u+2])])
    jobs.append((19,0));mark=len(jobs)
    for u,v in enumerate(bind):
        jobs.extend([(17,x[u]^(1<<wires[(u+seed)%16])),(22,0),(25,(1<<m[u])|(1<<(m[v]+32))),(20,m[u]*32+m[v+2])])
    jobs.append((19,0));return jobs,mark,m,bind

def measure(seed,mode,frames):
    jobs,mark,m,bind=sequence(seed,mode);replies=[]
    for (op,v),(req,rx) in zip(jobs,frames,strict=True):
        tx=bytes.fromhex(req);need(tx==packet(op,tx[3],v),'input mismatch');replies.append(decode(tx,bytes.fromhex(rx)))
    info=status(replies[mark-1]);need(info==status(replies[-1]) and info['records']==0 and info['observations']==72 and info['cells']==8,'host stimulus effect or unexpected supervision')
    trials=[]
    for u,v in enumerate(bind):
        a,t,ablate,direct=replies[mark+4*u:mark+4*u+4];p,q,r,last=struct.unpack('<4I',t)
        member=a[1]==m[u] and a[2]==1 and p==1<<m[u]
        transfer=q==1<<m[v] and r==1<<m[v+2] and not(last&1<<m[11-v]);cut=int.from_bytes(ablate[12:16],'little')==0
        trials.append({'input':u,'expected_effect':v,'readout':[p,q,r,last],'mapped':m,'recognized':member,'generalized':transfer,'cut':cut,'direct':sum(edge(direct))})
    return dict(seed=seed,mode=mode,examples=trials,perfect=all(t['recognized'] and t['generalized'] and t['cut'] and not t['direct'] for t in trials))

def score(blocks):
    rows=[measure(seed,mode,blocks[str(seed)][mode])for seed in range(61001,61017) for mode in ['base','cross','shuffle','reverse']]
    summary={mode:dict(perfect=sum(x['perfect'] for x in rows if x['mode']==mode),**{k:sum(t[k] for x in rows if x['mode']==mode for t in x['examples'])for k in ('recognized','generalized','cut')})for mode in ('base','cross','shuffle','reverse')}
    pairs=sum(all(x['perfect'] for x in rows if x['seed']==seed and x['mode'] in ('base','cross')) for seed in range(61001,61017))
    gates=pairs>=14 and max(summary[m]['perfect'] for m in ['shuffle','reverse'])<=2
    print('effect classes',summary,'paired success',pairs,'pass',gates);return dict(rows=rows,pairs=pairs,summary=summary,gate=gates)

if __name__=='__main__':
    plan=R/'transfer_plan.json';mode=sys.argv[1]
    if mode=='lock':
        with plan.open('x')as f:json.dump(design(),f,indent=2)
        print(sha(plan));sys.exit()
    need(json.loads(plan.read_bytes())==design(),'inputs changed')
    if mode=='verify':
        data=json.loads(Path(sys.argv[2]).read_bytes());need(data['plan']==sha(plan) and score(data['frames'])==data['results'],'record drift');sys.exit()
    need(mode=='exercise-experimental-board','mode');frames={};dest=R/('transfer_'+str(time.time_ns())+'.json')
    with hardware() as (send,log):
        for seed in range(61001,61017):
            frames[str(seed)]={}
            for arm in ['base','cross','shuffle','reverse']:
                jobs=sequence(seed,arm)[0];begin=len(log)
                for op,v in jobs:send(op,v)
                frames[str(seed)][arm]=log[begin:];measure(seed,arm,log[begin:])
            if seed%4==0:print('completed',seed-61000,flush=True)
    with dest.open('x') as f:json.dump(dict(source='BGRW2 COM13 hardware only',plan=sha(plan),frames=frames,results=score(frames)),f)
    print(dest,sha(dest))
