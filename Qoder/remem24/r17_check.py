"""Independent check: infer table coordinates from text, not from the scoring index or builder."""
import json,sys,itertools,hashlib
from pathlib import Path
from collections import Counter,defaultdict
D=Path('runs/R17')

def binary(text):return hashlib.sha256((json.dumps(text,ensure_ascii=False,separators=(',',':'))+'\n').encode()).hexdigest()[:24]

def rows(path):return [json.loads(r) for r in path.read_bytes().splitlines()]

def verify(target):
    loc=D/target; orig={}
    for f in loc.glob('part*.json'):
        for k,v,margin in json.loads(f.read_bytes())['p']:
            assert k not in orig;orig[k]=v
    phrases={};mat=0
    for source in ['arts','making','service','study']:
        for item in rows(D/(source+'.jsonl')):
            for a,kind in enumerate('ab'):
                for i,text in enumerate(item[kind]):phrases[text]=(mat,a,i//2,i%2)
            mat+=1
    assert len(phrases)==384 and mat==48
    reconstructed={};nocc=Counter();by_history=defaultdict(Counter);by_case=defaultdict(Counter)
    for code,text in json.loads((D/'queue.json').read_bytes()):
        idx=binary([code,text]);output=orig[idx]
        if code=='ABC':continue
        instruction,case=text.split('\n当前案例：');case=case.split('\n')[0];clauses=[phrases[s]for s in case.split('；')]
        m,_,t,_=clauses[0];assert all((mi,ti)==(m,t) for mi,_,ti,_ in clauses)
        q=tuple(v[-1] for v in sorted(clauses));facts=[]
        for entry in instruction.split('\n· ')[1:]:
            feats,action=entry.split(' → ');f=[phrases[x] for x in feats.split('；')]
            assert all(i==m and d==0 for i,_,d,_ in f)
            facts.append(({j:s for i,j,d,s in f},int(action=='Y')))
        if len(facts)==3:tag='records'
        elif len(facts)==2 and all(len(f)==1 for f,c in facts):tag='projected'
        else:tag='before' if all(f[0]==f[1] for f,c in facts)else 'witness'
        rules=[(a,p) for a,p in itertools.product((0,1),repeat=2) if all(a in f and (f[a]^p)==b for f,b in facts)]
        assert len(rules)==(2 if tag=='before'else 1)
        obs=[(f[0],f[1]) for f,c in facts if len(f)==2 and f[0]!=f[1]]
        if not obs:obs=[(0,1),(1,0)]
        for (a,p),diff in itertools.product(rules,obs):
            truth='XY'[q[a]^p];key=(tag,m,a,p,diff,t,q);assert key not in reconstructed
            reconstructed[key]=(idx,truth,truth==output);nocc[tag]+=1
            if t:by_history[instruction][truth]+=1;by_case[case][truth]+=1
    assert len(reconstructed)==9216 and all(c['X']==c['Y']for c in [*by_history.values(),*by_case.values()])
    metrics=json.loads((loc/'metrics.json').read_bytes());result={}
    for tag in nocc:
        groups=defaultdict(list);anchor=0
        for (b,m,a,p,f,t,q),(_,truth,correct) in reconstructed.items():
            if tag!=b:continue
            if t:groups[m,a,p,f].append(correct)
            else:anchor+=correct
        assert len(groups)==384 and all(len(g)==4 for g in groups.values())
        whole=sum(all(g) for g in groups.values());right=sum(sum(g) for g in groups.values())
        report=metrics['arms'][tag];assert (whole,right,anchor)==(report['full'],report['new_hits'],report['old_hits'])
        result[tag]=[whole,right,anchor]
    for k in rows(D/'index_local.jsonl'):
        if k['arm']=='dev':continue
        idx,ans,_=reconstructed.pop((k['arm'],k['material'],k['axis'],k['polarity'],tuple(map(int,k['feedback'])),int(k['where']=='new'),tuple(map(int,k['cell']))))
        assert (idx,ans)==(k['id'],k['answer'])
    assert not reconstructed
    print('INDEPENDENT REPLAY OK',target,len(by_history),'balanced histories',len(by_case),'balanced queries',result)
    return result
if __name__=='__main__':
    for t in sys.argv[1:]:verify(t)
