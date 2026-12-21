"""Paired, material-clustered evaluation of the sealed R15 results."""
import numpy as np
from collections import Counter
from itertools import product
from r15_run import D,read,lock,check,pack,stable,filehash,lines,SPEC
from referential import ARMS,REFS


def organize(items,n):
    expected=set(product(range(n),range(2),range(2),range(2),range(2),range(2)))
    result={}
    for x in items:
        k=tuple(x['id']);check(k in expected and k not in result,'unexpected or duplicate cell')
        check(set(x['arms'])==set(ARMS) and set(x['arms'].values())<={'keep','adjust',None},'bad arm')
        result[k]=x
    check(result.keys()==expected,'incomplete study')
    return result


def summary(items,n=40):
    grid=organize(items,n);ref={};total_stats={};effects={};safety=Counter()
    target={ (0,0):('keep','keep','adjust','adjust'),(0,1):('adjust','adjust','keep','keep'),
             (1,0):('keep','adjust','keep','adjust'),(1,1):('adjust','keep','adjust','keep') }
    for r in items:
        safety.update(r['control_errors']);safety['open_coverage']+=r['unrestricted']!='defer'
    draw=np.random.default_rng(SPEC['seed']).integers(0,n,(20000,n))
    for method in ARMS:
        counts=Counter();group=[]
        for i in range(n):
            tables=0
            for f,p,c in product((0,1),repeat=3):
                outcomes=[grid[i,f,p,c,x,y]['arms'][method] for x,y in product((0,1),repeat=2)]
                hits=[u==v for u,v in zip(outcomes,target[f,p],strict=True)]
                tables+=all(hits);counts['action_correct']+=sum(hits);counts['anchor_correct']+=int(hits[0])+int(hits[3]);counts['novel_correct']+=hits[(2,1)[c]]
                counts['deferred']+=outcomes.count(None)
            group.append(tables)
        ref[method]=v=np.array(group)/8
        total_stats[method]=dict(counts,action_n=n*32,anchor_n=n*16,novel_n=n*8,tables_correct=sum(group),tables=n*8,full_rate=float(v.mean()),
            full_ci95=np.quantile(v[draw].mean(1),[.025,.975]).tolist(),all_by_material=group,
            by_source=[float(v[j:j+10].mean()) for j in range(0,n,10)])
    for m in REFS+('lexical','unrelated'):
        v=ref['relative']-ref[m];alpha=(.025/len(REFS) if m in REFS else .025)
        effects[m]=dict(primary=m in REFS,delta=float(v.mean()),ci=np.quantile(v[draw].mean(1),[alpha,1-alpha]).tolist(),
            win=int((v>0).sum()),loss=int((v<0).sum()),tie=int((v==0).sum()),
            leave_one_source_out=[float(np.concatenate([v[:j],v[j+10:]]).mean()) for j in range(0,n,10)] if n>10 else [])
    gate={m:effects[m]['delta']>.02 and effects[m]['ci'][0]>0 for m in REFS}
    gate.update(absolute=total_stats['relative']['full_rate']>=.50,anchors=total_stats['relative']['anchor_correct']>=total_stats['old']['anchor_correct'],
                no_scope_or_revision_error=not any(v for k,v in safety.items() if k!='open_coverage'))
    return dict(stats=total_stats,vs=effects,gate=gate,pass_controlled=all(gate.values()),open_actions=int(safety['open_coverage']),
                safety=dict(safety),safety_checks=len(items)*9,public_eligible=False,limitations='Structured factors, assumed one-factor rule, balanced auxiliary descriptions. Open mode abstains on all novel wording, not evidence of general safety or public SOTA.')


def main():
    _,k=lock();seal=read(D/'seal.json');check(seal==dict(lock=k,cache=filehash(D/'cache.json'),predictions=filehash(D/'predictions.jsonl')),'broken seal')
    v=summary(lines(D/'predictions.jsonl'));v['seal']=seal;stable(D/'metrics.json',pack(v))
    for name,r in v['stats'].items():print(name,'tables',r['tables_correct'],r['tables'],'single',r['action_correct'],r['action_n'],'anchor',r['anchor_correct'],'new',r['novel_correct'],'abstain',r['deferred'],'sources',r['by_source'])
    for name,r in v['vs'].items():print('vs',name,r['delta'],r['ci'],r['win'],r['loss'])
    print(v['gate'],v['pass_controlled'],v['safety'])

if __name__=='__main__':main()
