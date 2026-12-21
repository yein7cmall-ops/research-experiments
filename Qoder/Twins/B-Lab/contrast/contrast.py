"""Contrastive evidence gate. Accept inputs only as records with an applicable epoch and observation time.
The logic emits the proposed direction; the gate may withhold it but cannot assign another label.
"""
import itertools,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'counterproof'))
from protocol import need,snapshot,scope,seal


def applicable(rows,q):
    return [e for e in snapshot(rows,q[7]) if e['record'][:2]==q[:2] and e['record'][6]==q[6]]


def diagnose(rows,q,disproof):
    live=applicable(rows,q);ids={e['id']:e['record'] for e in live}
    cells=disproof['tested'];need([c['mask'] for c in cells]==list(range(1,8)),'incomplete scan')
    possible=[];eliminated=[];weak=[];incomplete=[]
    for bit in (1,2,4):
        c=cells[bit-1];axis=bit.bit_length()-1
        if c['status']=='insufficient_alone':
            a,b=c['witness'];x,y=ids[a],ids[b]
            need(x[2]!=y[2] and x[3+axis]!=0 and x[3+axis]==y[3+axis] and x[-1]!=y[-1],'invalid counterexample')
            need((x[8]!=y[8])==c['different_groups'],'source mismatch')
            eliminated.append({'axis':axis,'witness':[a,b],'cross_group':c['different_groups']})
            if x[8]==y[8]:weak.append(axis)
        elif c['status']=='not_refuted':possible.append(axis)
        elif c['status']=='no_comparable_pair':incomplete.append(axis)
        else:raise ValueError('bad scan')
    return dict(possible=possible,eliminated=eliminated,only_within_report=weak,incomplete=incomplete)


def next_observation(rows,q,diagnosis):
    # Only recombine observed feature values, never query user or use an answer to the new combination.
    axes=diagnosis['possible'];live=applicable(rows,q)
    if len(axes)<2:return None
    used={tuple(r['record'][3:6]) for r in live}
    best=None
    for a,b in itertools.combinations(axes,2):
        def evidence(col):
            mapping={}
            for row in live:
                x=row['record'];v=x[3+col]
                if not v:continue
                info=mapping.setdefault(v,{'groups':set(),'outcomes':set(),'ids':[]})
                info['groups'].add(x[8]);info['outcomes'].add(x[10]);info['ids'].append(row['id'])
            return {v:e for v,e in mapping.items() if len(e['groups'])>=2 and len(e['outcomes'])==1}
        for ia,ea in evidence(a).items():
            for ib,eb in evidence(b).items():
                if ea['outcomes']==eb['outcomes']:continue
                for original in sorted(used):
                    x=list(original);x[a]=ia;x[b]=ib
                    if 0 in x or tuple(x) in used:continue
                    changes=sum(i!=j for i,j in zip(original,x))
                    key=(changes,tuple(x),a,b,original)
                    if best is None or key<best[0]:
                        best=(key,dict(kind='missing_contrast_not_a_fact',axes=[a,b],conditions=x,
                            baseline=list(original),evidence=[sorted(ea['ids']),sorted(eb['ids'])]))
    return best[1] if best else None


def assess(rows,q,scan,answer):
    d=diagnose(rows,q,scan);issue=next_observation(rows,q,d)
    out={'status':'unresolved','diagnosis':d,'gap':issue,'evidence':[],'degree':None}
    if answer['status']=='reported':
        out.update(status='reported',evidence=answer['evidence'],degree=answer['degree']);return out
    if answer['status']=='conflict':out['status']='conflict';return out
    if d['incomplete'] or d['only_within_report'] or len(d['possible'])!=1:return out
    axis=d['possible'][0];term=2<<axis
    if answer['status']!='hypothesis' or not answer['surviving_masks']&(1<<term):return out
    ids=[e for e in applicable(rows,q) if q[3+axis]!=0 and e['record'][3+axis]==q[3+axis]]
    if len({r['record'][8] for r in ids})<2 or len({r['record'][2] for r in ids})<2:return out
    need(all(e['record'][-1]==answer['degree'] for e in ids),'mismatched transferred sign')
    out.update(status='conditional_hypothesis',degree=answer['degree'],axis=axis,evidence=sorted(e['id'] for e in ids),
      spike={'ticks':answer['first_spike'],'term':answer['example_mask'],'support':answer['evidence']},
      scope='only among deterministic single-attribute rules; not a personal assertion')
    return out
