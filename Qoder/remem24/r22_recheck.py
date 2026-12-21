"""Post-hoc stronger R21 controls. Does not use a given aligned basis from the table or a correct action at retrieval."""
import numpy as np
from r21_feedback import fields,design,arrange,reconstruct,key,H,J,read,put,rows,Path
from r22_ground import basis
from r22_score import lookup,cosine
D=Path('runs/R21')

def main():
    dep=D/'amd15';out=read(dep/'results.json');assert read(dep/'seal.json')['results']==H(J(out))
    data={(r['mat'],r['axis'],int(r['cell'],2)):r for r in rows(D/'labels_local.jsonl')if not r['pol']};assert len(data)==960
    models=['model','all_six','evidence_only','feedback_only','aggregate','literal_two'];correct={k:np.zeros((40,3,8),dtype=bool)for k in models};seen=correct['model'].copy()
    for i,(_,_,old,new)in enumerate(fields()):
        dims,base=basis(old);support=design(list(base));mapping=dict(zip(old,new));all_values=set().union(*support);assert len(all_values)==6
        for ax in range(3):
            def label(z):return 'X' if old[2*ax] in z else 'Y'
            events=[('task',True,True,s,label(s))for s in support];rule=reconstruct(events);assert rule and len(rule)==2
            # Rebuild the domain from only these three provided *feedback* records by treating incidence complements as alternative values.
            cols={v:tuple(v in record for record in support)for v in all_values}
            dim=arrange(set(tuple(arrange([v,w]))for v in all_values for w in all_values if all(a!=b for a,b in zip(cols[v],cols[w]))));assert dim==dims
            for s in base:
                bits=tuple(int(old[2*j+1]in s)for j in range(3));at=(i,ax,4*bits[0]+2*bits[1]+bits[2]);r=data[at];query=arrange([mapping[v]for v in s]);assert label(s)==r['y'] and (s in support)==(r['split']=='seen_shape')
                seen[at]=s in support;aligned,aggregate=lookup(query,base)
                def apply(state):
                    active,=set(state)&set(rule);return rule[active]
                # Strong same-storage control: each retained phrase may only apply to one matching query clause; no access to four other original phrases.
                a,b=arrange(rule);score=lambda v:max(cosine(t,v) for t in query)
                unrelated=[w for w in all_values if w not in rule];distractors=arrange(unrelated)
                def classify(v):return score(v)-max(cosine(v,t)for t in distractors)
                answers=dict(model=r['learned_link']['XY'.index(out[r['learned']])],all_six=apply(base[aligned]),aggregate=apply(base[aggregate]),literal_two=r['lexical'],
                         evidence_only=rule[b if score(b)>score(a) else a],feedback_only=rule[b if classify(b)>classify(a)else a])
                for tag,v in answers.items():correct[tag][at]=v==r['y']
    new={k:x[~seen].reshape(40,3,5)for k,x in correct.items()};got={k:z.all(2)for k,z in new.items()}
    rng=np.random.default_rng(2223);draws=np.hstack([rng.integers(i,i+10,(20000,10))for i in range(0,40,10)])
    stats={}
    for tag,m in got.items():
        v=(got['model'].mean(1)-m.mean(1));stats[tag]=dict(complete=int(m.sum()),hits=int(new[tag].sum()),support=int(correct[tag][seen].sum()),gain_of_model=float(v.mean()),exploratory_ci95=np.quantile(v[draws].mean(1),[.025,.975]).tolist(),
            wins_of_model=int((got['model']&~m).sum()),losses_of_model=int((~got['model']&m).sum()))
    assert stats['model']['complete']==116 and stats['all_six']['complete']==119 and stats['literal_two']['complete']==97
    report=dict(method=H(Path(__file__).read_bytes()),scores=stats,source=read(dep/'seal.json'),message='Post-hoc alternatives. Original registered comparisons remain valid; advantage over stronger retrieval not demonstrated. All_six uses all six phrases already observed in three feedback records, building complementary slots by incidence. Evidence_only consumes only same two phrases as model. Intervals exploratory; no tuning or SOTA.')
    put(Path('runs/R22/stronger_controls.json'),J(report));print(stats)
if __name__=='__main__':main()
