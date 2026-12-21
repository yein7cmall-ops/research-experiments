"""Compare search controllers given equal calls. Repeated evaluations are logically charged."""
from agent.common import *
from propose import A,propose,neighbors
import math,random,subprocess
from collections import Counter,defaultdict
STRATEGIES=('direct_only','random','round_robin','governed')
def rank(n,s,baseline):
    ok=s['good']>=math.ceil(.8*baseline['good']) and s['writes']>=math.ceil(.5*s['need'])
    return (int(ok),s['score'],-s['bad'],s['good'],-s['tokens']-4*s['output'],n)
def run_one(mode,seed,evaluate):
    rng=random.Random(seed);roots=list(A[1:]);rng.shuffle(roots);roots=['direct']+roots
    candidates=[v for a in A for v in neighbors(a)];rng.shuffle(candidates)
    H={};trials=[];notes=[];top=None;lastgain=-1;meta=0
    for j in range(12):
        line={k:[n for n in H if n.split('.')[0]==k] for k in roots}
        rankof=lambda k:rank(k,H[k],H['direct'])
        burst=mode=='governed' and j>4 and j-lastgain>=4
        if not j or mode=='direct_only':a='direct'
        elif mode=='random':a=None
        elif mode=='round_robin' or j<5:a=roots[j%5]
        elif burst:
            a=min([k for k in roots if k!=top.split('.')[0]],key=lambda k:(len(line[k]),rng.random()))
            meta+=1;lastgain=j
        else:
            best={k:max(v,key=rankof) for k,v in line.items()}
            order=sorted(roots,key=lambda k:rankof(best[k]))
            def value(k):
                attempts=len(line[k]);reward=order.index(k)/4
                potential=sum(1 for t in trials if t['root']==k and t['improved'])/attempts
                return reward+.82*math.sqrt(math.log(j+1)/attempts)+.3*potential+.12*(1-j/12)*rng.random()
            a=max(roots,key=value)
        if a is None:
            name=next(x for x in candidates if x not in H);a=name.split('.')[0];parent=None;hint=''
        else:
            parent=max(line[a],key=rankof) if line[a] else None
            hint=top.split('.')[0] if top and mode=='governed' and top.split('.')[0]!=a else ''
            risk='coverage' if not parent or H[parent]['miss']>H[parent]['bad'] else 'safety'
            name=propose(dict(root=a,used=line[a],parent=parent,inspiration=hint,risk=risk),rng)
        assert name not in H
        H[name]=evaluate(name)
        improved=bool(parent and rankof(name)>rankof(parent))
        if top is None or rankof(name)>rankof(top):top=name;lastgain=j
        if parent and (improved or abs(H[name]['score']-H[parent]['score'])>=5):
            notes.append([name,parent,round(H[name]['score']-H[parent]['score'],5)])
        trials.append(dict(i=j+1,root=a,parent=parent,inspiration=hint,name=name,best=top,improved=improved,restart=burst))
    return dict(winner=top,eligible=bool(rankof(top)[0]),trials=trials,notes=notes,restarts=meta)
def selection(viewfile,folder,extra_files=()):
    folder.mkdir(exist_ok=True,parents=True)
    frozen=folder/'selection.json'
    qs=SOURCE/'scope/inputs'
    sources={str(p.relative_to(ROOT).as_posix()):sha(p) for p in [ROOT/k for k in ('govern.py','judge.py','propose.py','PLAN.md','challenge.py')]+
        [qs/f'{p}.jsonl' for p in ['development','transfer','regression','challenge']]+[viewfile,*extra_files]}
    if frozen.exists():
        assert read(frozen)['sources']==sources and sha(frozen)==load(folder/'selection.sha').strip()
        return read(frozen)
    sub=subprocess.Popen([sys.executable,'-B','-u',str(ROOT/'judge.py'),str(viewfile)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf8',
        env={**os.environ,'PYTHONUTF8':'1'},cwd=ROOT)
    scores={};calls=Counter()
    def ask(k):
        calls[k]+=1
        sub.stdin.write(json.dumps(dict(candidate=k))+'\n');sub.stdin.flush();r=json.loads(sub.stdout.readline())
        assert scores.setdefault(k,r)==r
        return r
    try:
        results={m:[run_one(m,s,ask) for s in range(310,330)] for m in STRATEGIES}
        assert sum(calls.values())==960
        single=max(A,key=lambda k:rank(k,scores[k],scores['direct']))
        # Exhaustive development ceiling is computed only after the actual study decisions.
        for n in [v for k in A for v in neighbors(k)]+['vote5']:
            if n not in scores:ask(n)
        best=max((n for n in scores if n!='vote5'),key=lambda n:rank(n,scores[n],scores['direct']))
        obj=dict(scores=scores,strategies=results,single=single,ceiling=best,sources=sources,when=now(),budget=12,seeds=list(range(310,330)))
        save(frozen,obj);atomic(folder/'selection.sha',sha(frozen)+'\n')
        print('development singles',[(n,scores[n]['good'],scores[n]['bad'],scores[n]['miss']) for n in A])
        for m,v in results.items():print(m,Counter(t['winner'] for t in v),sum(t['eligible'] for t in v))
        print('frozen',best,sha(frozen))
        return obj
    finally:
        sub.stdin.close();sub.stdout.close();assert sub.wait(timeout=20)==0
if __name__=='__main__':
    selection(OUT/'development/views.jsonl.gz',OUT)
