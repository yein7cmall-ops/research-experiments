"""Re-score exact sealed outputs without rewriting any predictions.
The original expected all five slots identical to a separate experiment. A normalized
apostrophe changes lexical fallback documents below rank one. Audit that difference, do not hide it."""
from .ask_transfer import AOUT,VROOT,ask,avg,metric,freeze,load_public,unpack
from .scale_link import SETTINGS
from .common import *
from .scale_study import load_truth
from collections import defaultdict
def score():
    seal=read(AOUT/'sealed.json');assert seal['policy']==sha(AOUT/'policy.json')
    selected=freeze()['choice']
    tr=SETTINGS[0];ss,qq=load_public(tr,'test');q=dict(qq)
    vals={i:unpack(t)[2] for i,t,*_ in ss};ref=load_truth(tr,'test')
    orig={r['query_id']:r['ranking'] for r in rows(VROOT/'submission'/tr/'main.jsonl')}
    assert len(orig)==len(ref)==2904
    outputs={};controls=[];by={}
    for pair,h in seal['outputs'].items():
        f=AOUT/'answers'/(pair.replace('/','__')+'.jsonl.gz')
        if sha(f)!=h:raise ValueError('changed predictions')
        content=rows(f)
        assert len(content)==len(ref) and {r['id'] for r in content}==set(ref)
        serial={};results=[]
        for row in content:
            key=row['id'];rank=row['ranking']
            assert len(set(rank))==len(rank)==5 and all(u in vals for u in rank)
            z=metric(rank,ref[key],vals)
            z.update(parsed=int(unpack(row['text'],True)[:2]==unpack(q[key],True)[:2]),
                     top_same=int(rank[0]==orig[key][0]),all_same=int(rank==orig[key]))
            results.append(z);serial[key]=rank
        if pair.startswith('normal/'):controls.append(serial)
        by[pair]=serial;outputs[pair]=avg(results)
    assert all(d==controls[0] for d in controls)
    mismatch=[i for i in orig if orig[i]!=controls[0][i]]
    assert all(orig[i][0]==controls[0][i][0] for i in orig)
    diagnosis=dict(total=len(orig),changed_five=len(mismatch),changed_first=0,
        apostrophe_or_unicode=sum(any(ch in q[k] for ch in "'’") or not q[k].isascii() for k in mismatch))
    print('control audit',diagnosis)
    print('method',selected)
    for k,z in outputs.items():print(k,round(z['current@1'],4),round(z['parsed'],4))
    return dict(method=selected,normalization=diagnosis,metrics=outputs,saved=sha(AOUT/'sealed.json'))
if __name__=='__main__':
    out=score();f=AOUT/'results.json'
    if f.exists():assert out==read(f)
    else:save(f,out)

