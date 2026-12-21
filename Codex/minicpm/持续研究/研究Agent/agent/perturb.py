"""Post-freeze nuisance tests. Transform visible presentation only, never targets."""
from .common import *
set_local(1)
from .scale_link import *
from .linker import load_public,unpack
from .registry import Journal
import itertools,collections,random,re,math,sys
DST=VROOT/'stress'
CASES=('opaque_ids','within_year','delayed','year_noise','polite_query','changed_wording','quoted')
WORDING={
'P54':'{s} is a player for {v}.','P102':'The political affiliation of {s} is {v}.',
'P108':'{s} has an employer named {v}.','P127':'The owner of {s} is {v}.',
'P286':'The coach in charge of {s} is {v}.','P39':'{s} has the role of {v}.',
'P488':'The board at {s} is led by {v}.','P6':'{v} runs the government in {s}.',
'P69':'{s} was a student at {v}.'}
def rewrite(text):
    from .linker import SAY
    stem=text.strip()
    if stem.endswith('.'):stem=stem[:-1]
    for rel,pat in SAY:
        m=pat.fullmatch(stem)
        if m:
            out=WORDING[rel].format(s=m['name'],v=m['value'])
            assert m['name'] in out and m['value'] in out
            return out
    return text
def transform(ss,qs,how,seed):
    rng=random.Random('frozen-nuisance/'+str(seed))
    a=[];changed=0
    for i,(k,t,y,stamp) in enumerate(ss):
        time_key=stamp;new_y=y
        if how=='within_year':time_key=y+rng.random()
        elif how=='delayed':time_key=stamp+(rng.randint(1,3) if rng.random()<.10 else 0)
        elif how=='year_noise':
            new_y=y+(rng.choice([-1,1]) if rng.random()<.10 else 0)
            time_key=stamp+(new_y-y)
        newtext=t
        if how=='changed_wording' and rng.random()<.5:newtext=rewrite(t)
        if how=='quoted':newtext='> '+t.replace('  ',' ')
        if how=='opaque_ids':k=identifier('swap/'+str(seed)+'/'+k)
        a.append((k,newtext,new_y,time_key));changed+=int(t!=newtext or stamp!=time_key or how=='opaque_ids')
    before={p[0]:i for i,p in enumerate(a)}
    a.sort(key=lambda v:v[3])
    move=sum(before[r[0]]!=j for j,r in enumerate(a))
    nq=[(identifier('swap/q/'+k) if how=='opaque_ids' else k,('Could you check this for me? ' if how=='polite_query' else '   ' if how=='quoted' else '')+q) for k,q in qs]
    return a,nq,changed,move
def predict():
    if (DST/'receipt.json').exists():return
    if sha(ROOT/'agent/scale_link.py')!=read(VROOT/'lock.json')['code']['agent/scale_link.py']:raise ValueError('frozen code changed')
    if not (VROOT/'results.json').exists():raise ValueError('original primary must be frozen')
    import agent.scale_link as link
    algo=read(VROOT/'lock.json')['arms']['main']
    assert algo['method']=='trees';model=fit(*fit_frozen(),'trees')
    track='scale_anchor_free';ss,qs=load_public(track,'test')
    # Temporarily inject an in-memory public stream in the existing Python module. No source modifications.
    override=link.load_public;receipt={}
    for how in CASES:
        if (OUT/'STOP').is_file():return
        file=DST/(how+'.jsonl.gz');info=DST/(how+'.json')
        if file.exists() and info.exists() and sha(file)==read(info)['hash'] and read(info).get('source')==sha(Path(__file__)):
            receipt[how]=read(info);continue
        t0=time.monotonic();z,q2,changed,move=transform(ss,qs,how,184)
        names={t[0]:r[0] for r,t in zip(qs,q2)}
        inverse={identifier('swap/184/'+k):k for k,*_ in ss} if how=='opaque_ids' else {k:k for k,*_ in ss}
        try:
            link.load_public=lambda *a:(z,q2)
            c,records,meta=link.build(track,'test')
        finally:link.load_public=override
        p={'trees':probabilities(model,records) if any(r['cand'] for r in records) else {}}
        out=[dict(query_id=names[r['id']],ranking=[inverse[i] for i in c.identifiers(order(c,r,algo,p))]) for r in records]
        write_rows(file,out)
        report=dict(source=sha(Path(__file__)),hash=sha(file),seconds=round(time.monotonic()-t0,3),changed=changed,reordered=move,unparsed_docs=meta['unmatched'],unparsed_questions=meta['unparsed_query'])
        save(info,report);receipt[how]=report
        print('stress',how,changed,move,report['seconds'],flush=True)
    save(DST/'receipt.json',dict(time=now(),files=receipt,source=sha(Path(__file__)),protocol=sha(ROOT/'ROBUSTNESS.md'),lock=sha(VROOT/'lock.json')))
def score():
    from .scale_study import load_truth,metric,avg
    rc=read(DST/'receipt.json')
    assert rc['source']==sha(Path(__file__)) and rc['protocol']==sha(ROOT/'ROBUSTNESS.md') and rc['lock']==sha(VROOT/'lock.json')
    tr='scale_anchor_free';ref=load_truth(tr,'test')
    ss,qs=load_public(tr,'test');values={k:unpack(t)[2] for k,t,*_ in ss}
    original={r['query_id']:r['ranking'] for r in rows(VROOT/'submission'/tr/'main.jsonl')}
    results={}
    for tag in CASES:
        path=DST/(tag+'.jsonl.gz');assert sha(path)==rc['files'][tag]['hash']
        pred=rows(path);assert len(pred)==2904 and {z['query_id'] for z in pred}==ref.keys()
        result=[]
        for q in pred:
            i=q['query_id'];r=q['ranking']
            assert set(r)<=values.keys() and len(set(r))==len(r)==5
            m=metric(r,ref[i],values)
            m.update(different=int(r!=original[i]),top_different=int(r[0]!=original[i][0]));result.append(m)
        agg=avg(result);results[tag]=agg;print(tag,round(agg['current@1'],4),round(agg['value_recall'],4),round(agg['top_different'],4),flush=True)
        if tag=='opaque_ids':assert not agg['different']
    return results
if __name__=='__main__':
    low_priority()
    with single_lock(DST/'lock'):
        predict()
        if (DST/'receipt.json').is_file():
            current=score();target=DST/'results.json'
            if target.exists():assert current==read(target)
            else:save(target,current)

