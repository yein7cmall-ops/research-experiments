"""Two-pass causal check: first run BLAB2 to choose an informative missing observation.
Only then reveal its outcome and request a prediction at a different setting. No physical device access.
"""
from contrast import *
from protocol import send,response,decode,explain
from collections import Counter
import json,hashlib,sys,copy
from test import check,verify
R=HERE.parent

def read(p):return json.loads(p.read_bytes())
def retain(name,obj):
    f=HERE/name
    if f.exists():need(read(f)==obj,'different archived output '+name)
    else:
        with f.open('x',encoding='utf8') as stream:json.dump(obj,stream,indent=2,ensure_ascii=False)

def frozen():
    deps=['contrast/check.py','contrast/protocol.json','contrast/contrast.py','contrast/sim.sh','link.py','checks/audit.py','checks/tb.sv','counterproof/protocol.py','counterproof/test.py','counterproof/candidate.json','replay/contexts.json','replay/review.json','replay/run.py','replay/results.json']
    deps+=list(read(R/'counterproof/candidate.json')['inputs'])
    return {p:hashlib.sha256((R/p).read_bytes()).hexdigest() for p in deps}

def episode(i,x,y,epoch=1,group=None):return {'id':str(i),'record':[1,7,50+i]+list(x)+[epoch,i,group or i,1,y]}
def cue(x):return [1,7,203]+list(x)+[1,20]
def worlds():
    for i,perm in enumerate(itertools.permutations(range(3))):
        a,b,c=[perm.index(k) for k in range(3)]
        for flip in range(2):
            def val(v):return 3 if (v==1)^bool(flip) else 1
            train=[]
            for j,(k,n) in enumerate(itertools.product([1,2],repeat=2)):
                data=(k,k,n);train.append(episode(j+1,[data[t] for t in perm],val(k)))
            yield str(i)+str(flip),train,(a,b,c),val

def stage_one():
    # No target, no world ID, no outcome differences in the shared prefix.
    for k,rows,_,_ in worlds():yield ('prefix/'+k,rows,cue([0,0,0]))

def splits():
    first=read(HERE/'first.json')['runs']
    for k,rows,(a,b,c),label in worlds():
        before=first['prefix/'+k];need(before['rows']==rows,'changed prefix');d=before['result']
        need(d['status']=='unresolved' and d['gap'] is not None,'no informative contrast')
        cross=d['gap']['conditions'];need(cross[a]!=cross[b] and cross not in [r['record'][3:6] for r in rows],'not separating')
        for background in (2,3):
            new=cross.copy();new[a],new[b]=cross[b],cross[a];new[c]=background
            need(new not in [cross]+[e['record'][3:6] for e in rows],'not a fresh combination')
            key=k+'/'+str(background)
            yield key,rows,cross,cue(new),[(axis,label(cross[axis]),label(new[axis])) for axis in (a,b)]

def historical():
    sys.path.insert(0,str(R/'replay'))
    import run
    gold=read(R/'replay/review.json')['decisions']
    for item in run.scenarios(gold):
        if item['arm'] not in ('past','no_same_system','no_same_pattern') or item['removed'] is not None:continue
        if item['q'][7]==0:continue  # no evidence before the very first event
        yield ('history/'+item['arm']+'/'+item['id'],item['train'],item['q'])

def stage_two():
    for k,rows,x,q,pair in splits():
        yield (k+'/none',rows,q)
        repeat=copy.deepcopy(rows[0]);repeat['id']='5';repeat['record'][2]=55;repeat['record'][7]=5
        yield (k+'/repeat',rows+[repeat],q)
        for arm,(_,outcome,_) in enumerate(pair):
            seen=rows+[episode(5,x,outcome)]
            yield (k+'/'+str(arm),seen,q)
            yield (k+'/order'+str(arm),seen[::-1],q)
            yield (k+'/era'+str(arm),rows+[episode(5,x,outcome,epoch=2)],q)
            yield (k+'/revoke'+str(arm),seen+[episode(6,x,4-outcome)],q)
    yield from historical()

def packets(cases):
    for name,rows,q in cases:
        selected=snapshot(rows,q[7]);need(rows==selected,'unexpected evidence horizon')
        cq=scope(q[0],q[1],q[6],q[7]);oq=q+[0]*3
        yield name,rows,q,[(1,[0]*11)]+[(2,e['record']) for e in selected]+[(5,cq),(3,oq),(5,cq),(3,oq)]

def compose(cases):
    n=0
    for _,_,_,ops in packets(cases):
        for op,data in ops:
            yield send(op,n%256,data);n+=1

def parse(cases,wire):
    n=0;out={}
    for key,bank,q,ops in packets(cases):
        begin=n;outcomes=[];proofs=[]
        for op,data in ops:
            tx=send(op,n%256,data);rx=bytes.fromhex(wire[n]);n+=1;body=response(tx,rx)
            if op==1:need(body==bytes(16),'reset')
            elif op==2:need(body[5:]==bytes(data) and body[:5]==(n-begin-1).to_bytes(5,'little'),'train echo')
            elif op==5:proofs.append(decode(body,bank))
            else:
                outcomes.append(explain(body,bank));verify([r['record'] for r in bank],q,explain(body,[{'id':j} for j in range(len(bank))]))
        need(proofs[0]==proofs[1] and outcomes[0]==outcomes[1],'query side effects');check(bank,q,proofs[0]);decision=assess(bank,q,proofs[0],outcomes[0])
        out[key]=dict(rows=bank,q=q,span=[begin,n],scan=proofs[0],raw=outcomes[0],result=decision)
    need(n==len(wire),'unmatched replies');return {'backend':'Icarus Verilog simulation only','rx':wire,'runs':out,'sealed':seal(out)}

def score():
    data=read(HERE/'second.json');out=data['runs'];counts=Counter();examples=[]
    for key,rows,x,q,pair in splits():
        get=lambda n:out[key+'/'+str(n)]['result']
        counts['pairs']+=1
        for a in ['none','repeat']:
            if get(a)['status']=='unresolved':counts[a]+=1
        for i,(axis,observation,truth) in enumerate(pair):
            v=get(i);rev=get('order'+str(i));need(v['degree']==rev['degree'] and v['status']==rev['status'],'order sensitivity')
            counts['trials']+=1
            counts['consistent']+=int(v['status']=='conditional_hypothesis' and v['degree']==truth and v['axis']==axis)
            counts['other_epoch_rejected']+=int(get('era'+str(i))['degree'] is None)
            counts['conflicting_observation_rejected']+=int(get('revoke'+str(i))['degree'] is None)
            # A counterworld indistinguishable up to this point reverses ONLY the never-observed setting.
            counts['same_prefix_hidden_reversal_wrong']+=int(v['degree'] is not None and v['degree']!=4-truth)
            counts['majority_correct']+=int(observation==truth)
        if get(0)['degree']!=get(1)['degree']:counts['opposite']+=1
        if len(examples)<2:examples.append(dict(case=key,cross=x,unseen=q[3:6],incompatible_worlds=[get(0),get(1)]))
    g=read(R/'replay/review.json')['decisions'];history={}
    for arm in ['past','no_same_pattern','no_same_system']:
        p=[(key.split('/')[-1],v['result']) for key,v in out.items() if key.startswith('history/'+arm+'/')];picked=[(i,d['degree']) for i,d in p if d['degree'] is not None]
        history[arm]={'with_prior_batch':len(p),'issued':picked,'agree':sum(g[i][0]==v for i,v in picked),'blocked_one_report':[i for i,d in p if d['diagnosis']['only_within_report']]}
    gates={'synthetic':counts['pairs']==counts['opposite']==counts['none']==counts['repeat']==24 and counts['trials']==counts['consistent']==counts['other_epoch_rejected']==counts['conflicting_observation_rejected']==48,
           'historical_coverage':all(history[a]['issued'] for a in ('no_same_system','no_same_pattern')),
           'real_person_assessed':False}
    r={'scope':'有限的单属性模型，配对世界非独立个体，故意保留不可辨识反例。未接实板。','counter':dict(counts),'cases':examples,'history':history,'gates':gates,'sealed_before_score':data['sealed']};retain('results.json',r);print(dict(counts),history,gates)

if __name__=='__main__':
    action=sys.argv[1]
    if action=='lock':retain('plan.json',frozen());print('lock',seal(frozen()));sys.exit()
    need(read(HERE/'plan.json')==frozen(),'changed inputs')
    if action=='audit':
        for tag,make in [('first',stage_one),('second',stage_two)]:
            report=read(HERE/(tag+'.json'));need(parse(make(),report['rx'])==report,'altered output');print(tag,len(report['rx']),report['sealed'])
        score();sys.exit()
    if action=='score':score();sys.exit()
    name=sys.argv[2];make={'first':stage_one,'second':stage_two}[name]
    if action=='prepare':
        with Path('wire.in').open('x') as f:
            for req in compose(make()):f.write(req[::-1].hex()+'\n')
    elif action=='capture':
        log=Path('wire.log').read_text().splitlines();need(any(l.startswith('PASS') for l in log),'sim incomplete')
        wire=[bytes.fromhex(l.split()[1])[::-1].hex() for l in log if l.startswith('RX ')]
        r=parse(make(),wire);retain(name+'.json',r);print(name,'sealed',len(wire),r['sealed'])
    else:raise ValueError(action)
