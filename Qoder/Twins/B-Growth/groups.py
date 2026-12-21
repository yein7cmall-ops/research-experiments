"""Blind assembly detection on BGRW1. No class IDs, clock labels, expected actions or goals enter the device."""
import random,itertools,collections,sys,time,json,statistics,hashlib
from link import *
from test import patterns

PLAN={'seeds':[50101,50116],'regimes':['sequence','shuffle','reverse','rebind'],
 'setup':'One uniformly permuted 16-bit wiring per seed. Eight distinct anonymous stimuli recruited in independently shuffled order. Two four-state cycles, 6 balanced passes each; no episode boundary signal on the stream. Compare same histogram in a permuted stream, reverse the two cycles or regroup the same cues. The scorer sees labels; device receives 16-bit patterns only.',
 'groups':'Undirected connected components of edges with at least one learned weight >=6; direction evaluated separately. Check within-minus-across mean absolute weight and recovery of both cycles, held-out single-bit perturbation with same next activation. Compare rebind with original group membership. Separately learn a forward bridge with no category label, probe across clusters, then block only the bridge source. No active or sleep data interpreted as human concepts.',
 'gates':'Sequence and rebind: at least 14/16 exact partitions, reversed 14/16 exact, shuffle no more than 3/16; sequence directed hit fraction >.8 and >.5 above shuffle. Held-out cue recognition and next-activation >.8 with zero allocation on probe; score 16 paired runs not 128 independent subjects. Functional bridge requires crossing from a source outside bridge and no crossing with source lesion in at least 14/16.'}

def seal(o):return hashlib.sha256(json.dumps(o,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def plan():return dict(spec=PLAN,pins={n:sha(R/n) for n in ['link.py','groups.py','test.py','growth.v','twin_b.v','hh_latency.v','counter.v','trace_uart.v']})

def train(seed,regime):
    r=random.Random(seed);wire=r.sample(range(16),16)
    masks=[sum(1<<wire[k] for k in range(16) if x>>k&1) for x in patterns]
    order=r.sample(range(8),8);index={j:order.index(j) for j in range(8)}
    rings=[list(range(4)),list(range(4,8))]
    if regime=='reverse':rings=[g[::-1] for g in rings]
    if regime=='rebind':rings=[[0,4,1,5],[2,6,3,7]]
    stream=[]
    for i in range(3):
        for group in rings:stream.extend(group*2)
    if regime=='shuffle':r.shuffle(stream)
    cmds=[(24,RESET)]+[sample(masks[i],True) for i in order]+[sample(masks[i]) for i in stream]+[(19,0)]
    cmds.extend((20,index[a]*32+index[b]) for a in range(8) for b in range(8))
    for i,x in enumerate(masks):cmds.append((17,x^(1<<wire[(i+seed)%16])))
    cmds.append((19,0))
    if regime=='sequence':
        for i in range(4):cmds.extend([sample(masks[3],True),sample(masks[4])])
        cmds.extend([(20,index[3]*32+index[4]),(20,index[4]*32+index[3]),(25,1<<index[1]),(25,(1<<index[1])|(1<<(32+index[3]))),(19,0)])
    return cmds,rings,index

def components(w):
    remaining=set(range(8));out=[]
    while remaining:
        group={min(remaining)};prior=set()
        while group!=prior:
            prior=set(group);group.update(j for j in remaining if any(max(w[i][j],w[j][i])>=6 for i in prior))
        out.append(sorted(group));remaining-=group
    return sorted(out)

def evaluate(seed,regime,frames):
    cmds,rings,index=train(seed,regime);ans=[]
    for (op,v),(tx,rx) in zip(cmds,frames,strict=True):
        u=bytes.fromhex(tx);need(packet(op,u[3],v)==u,'input mismatch');ans.append(decode(u,bytes.fromhex(rx)))
    need(ans[0]==bytes(16),'reset');need([x[1] for x in ans[1:9]]==list(range(8)),'self allocation');s=status(ans[57]);need(s['cells']==8 and s['observations']==56 and s['records']==0,'unexpected labels or growth')
    w=[[sum(edge(ans[58+i*8+j])) for j in range(8)] for i in range(8)]
    for i in range(8):
        for j in range(8):need(int.from_bytes(ans[58+i*8+j][:2],'little')==index[i]*32+index[j],'edge address')
    successor={u:g[(i+1)%4]for g in rings for i,u in enumerate(g)};parts=components(w)
    eq=lambda i,j:any(i in g and j in g for g in rings)
    mean=lambda same:statistics.mean(abs(w[i][j])for i,j in itertools.permutations(range(8),2) if eq(i,j)==same)
    ex=sorted(sorted(g) for g in rings);hits=sum(w[i][successor[i]]>=6 for i in range(8));variant=ans[122:130];post=status(ans[130]);need(s==post,'probe modified learning state')
    member=sum(r[1]==index[i] and r[2]==1 and r[0]==0 and int.from_bytes(r[4:8],'little')==1<<index[i] for i,r in enumerate(variant));nxt=sum((int.from_bytes(x[8:12],'little')>>index[successor[i]])&1 for i,x in enumerate(variant))
    out=dict(seed=seed,arm=regime,groups=parts,exact=parts==ex,old=parts==[[0,1,2,3],[4,5,6,7]],directed=hits/8,variant=member/8,successor=nxt/8,within=mean(True),across=mean(False),weights=w,status=s)
    if regime=='sequence':
        dest=sum(1<<index[i] for i in range(4,8));before,after=[int.from_bytes(x[12:16],'little')&dest for x in ans[-3:-1]]
        out.update(bridge=[sum(edge(x))for x in ans[-5:-3]],cross=before.bit_count(),lesion=after.bit_count(),causal=bool(before and not after and w[3][4]<6))
    return out

def run(records):
    rows=[evaluate(i,k,records[str(i)][k]) for i in range(50101,50117) for k in PLAN['regimes']];summary={}
    for arm in PLAN['regimes']:
        a=[r for r in rows if r['arm']==arm];summary[arm]={k:statistics.mean(r[k] for r in a) for k in ['directed','variant','successor','within','across']};summary[arm].update({k:sum(r[k] for r in a) for k in ['exact','old']})
    b=summary['sequence'];b['bridge']=sum(r['causal'] for r in rows if r['arm']=='sequence');gates={'groups':min(summary[k]['exact']for k in ['sequence','rebind','reverse'])>=14 and summary['shuffle']['exact']<=3 and summary['rebind']['old']==0,'directed':b['directed']>.8 and b['directed']-summary['shuffle']['directed']>.5,'heldout':min(b['variant'],b['successor'])>.8,'bridge':b['bridge']>=14}
    print('groups',summary,'gates',gates,flush=True);return dict(rows=rows,summary=summary,gates=gates)

if __name__=='__main__':
    mode=sys.argv[1];locked=R/'groups_plan.json'
    if mode=='lock':
        with locked.open('x') as f:json.dump(plan(),f,indent=2)
        print('plan',seal(plan()));sys.exit()
    need(json.loads(locked.read_bytes())==plan(),'changed inputs')
    if mode=='verify':
        data=json.loads(Path(sys.argv[2]).read_bytes());need(data['plan']==seal(plan()) and data['results']==run(data['frames']),'results changed');sys.exit()
    need(mode=='exercise-experimental-board','explicit mode');records={};t=time.monotonic();path=R/('groups_'+str(time.time_ns())+'.json')
    with hardware() as (call,log):
        for seed in range(50101,50117):
            records[str(seed)]={}
            for arm in PLAN['regimes']:
                cmds,_,_=train(seed,arm);n=len(log)
                for op,v in cmds:call(op,v)
                records[str(seed)][arm]=log[n:];evaluate(seed,arm,log[n:])
            if seed%4==0:print('completed',seed-50100,'seeds',round(time.monotonic()-t,2),'s',flush=True)
    result=run(records)
    with path.open('x') as f:json.dump(dict(source='BGRW1 physical COM13',plan=seal(plan()),frames=records,results=result),f)
    print(path,sha(path))
