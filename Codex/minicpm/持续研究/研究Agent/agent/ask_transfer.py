"""Additional robustness check, separated from the frozen StaleBench submission."""
from .ask_route import *
from .registry import Journal
from .common import *
from .scale_study import metric,avg
from .linker import _RULES
import time,random
def hashlock():
    return {f.relative_to(ROOT).as_posix():sha(f) for f in [ROOT/'REPAIR.md',ROOT/'agent/ask_route.py',Path(__file__),VROOT/'lock.json',
        ROOT/'agent/scale_link.py',ST/'trivial_baselines.py']}
def freeze():
    out=AOUT/'policy.json'
    if out.exists():
        z=read(out);assert z['hashes']==hashlock()
    else:
        z=choose()|dict(hashes=hashlock(),when=now())
        save(out,z);Journal(AOUT/'journal').add('lock',sha=sha(out))
    return z
def variants(qq):
    import importlib.util
    s=importlib.util.spec_from_file_location('alt_questions',ST/'trivial_baselines.py')
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
    grouped={'P54':0,'P39':1,'P108':2,'P102':3,'P286':4,'P488':5,'P6':6,'P127':7,'P69':8}
    names=[unpack(t,True)[1] for k,t in qq]
    rng=random.Random(9302)
    fresh={'P54':'Where does {} compete these days, at club level?', 'P39':'Find the present office held by {}.',
       'P108':'Please look up the firm employing {} these days.', 'P102':'Give the latest political grouping associated with {}.',
       'P286':'Which individual is in charge of coaching {} these days?', 'P488':'Can you identify the person presiding over the board at {}?',
       'P6':'Whose administration is running {} at present?', 'P127':'I need to know the proprietor behind {}.', 'P69':'Name the last educational establishment on record for {}.'}
    zh={'P54':'想知道 {} 如今在哪家俱乐部踢球？','P39':'{} 现在哪个职位？','P108':'{} 现就职于哪家公司？',
       'P102':'请核对一下 {} 目前所属的党派。','P286':'目前是谁在执教 {} ？','P488':'请查一下 {} 的现任主席。',
       'P6':'谁是 {} 的政府首脑？','P127':'{} 的所有者如今是谁？','P69':'{} 最近就读于哪所院校？'}
    # No hidden references. These are mechanically derived alternate utterances about public names.
    result=defaultdict(list)
    for ident,t in qq:
        rel,who,_=unpack(t,True);j=grouped[rel]
        mixed=[v for v in [rng.choice(names),rng.choice(names),rng.choice(names)] if v!=who]
        distractor=mixed[0] if mixed else next(v for v in names if v!=who)
        ph={}
        for ix in (1,2):ph['published_'+str(ix)]=m._PATTERNS[3*j+ix].replace('(.+?)',who).replace(r'\?','?')
        ph.update(normal=t,wrapper=regression(t),new_en=fresh[rel].format(who),chinese=zh[rel].format(who),
                  decoy='Please set aside the earlier note on '+distractor+'. '+fresh[rel].format(who))
        for cat,q in ph.items():result[cat].append((ident,q))
    assert all(len(x)==len(qq) for x in result.values())
    return result
def infer():
    lock=freeze()
    if (AOUT/'sealed.json').exists():return
    ss,qq=load_public('scale_anchor_free','test');c=prepare(ss);mdl,conf=local_model()
    queue=variants(qq)
    # Reuse identical *canonical* questions within this experiment. Ranking logic is unchanged by the memo.
    novel={};indices={};methods=list(dict.fromkeys(['original','wrapper','entity',lock['choice']]))
    for kind,xs in queue.items():
        for arm in methods:
            ids=[]
            for q,query in xs:
                result=ask(c,query,arm)
                k=digest(result)
                if k in novel:assert result==novel[k]
                novel[k]=result;ids.append((q,k))
            indices[kind+'/'+arm]=ids
    save(AOUT/'workload.json',dict(n_unique=len(novel),n_total=sum(len(v) for v in indices.values()),sha=digest(queue),methods=methods))
    chunks=list(novel.items());all_preds={}
    for start in range(0,len(chunks),900):
        if (OUT/'STOP').exists():return
        batch=chunks[start:start+900]
        path=AOUT/'chunks'/(digest(batch)[:20]+'.jsonl.gz')
        if path.exists():values=rows(path)
        else:
            values=predict(c,batch,'original',mdl,conf);write_rows(path,values)
        assert [r['query_id'] for r in values]==[z[0] for z in batch]
        all_preds.update({r['query_id']:r for r in values})
        print(len(all_preds),len(novel),flush=True)
    saved={}
    for pair,idx in indices.items():
        f=AOUT/'answers'/(pair.replace('/','__')+'.jsonl.gz')
        write_rows(f,[dict(id=q,text=novel[k],ranking=all_preds[k]['ranking']) for q,k in idx])
        saved[pair]=sha(f)
    save(AOUT/'sealed.json',dict(policy=sha(AOUT/'policy.json'),outputs=saved,when=now()))
def evaluate():
    from .scale_study import load_truth
    k='scale_anchor_free';s,qq=load_public(k,'test');values={i:unpack(t)[2] for i,t,*_ in s}
    targets=load_truth(k,'test');orig={q:unpack(t,True)[:2] for q,t in qq};raw={r['query_id']:r['ranking'] for r in rows(VROOT/'submission'/k/'main.jsonl')}
    sealed=read(AOUT/'sealed.json');assert sealed['policy']==sha(AOUT/'policy.json')
    results={}
    for pair,h in sealed['outputs'].items():
        file=AOUT/'answers'/(pair.replace('/','__')+'.jsonl.gz')
        assert sha(file)==h
        z=rows(file);assert set(x['id'] for x in z)==set(targets) and len(z)==len(targets)
        rec=[]
        for v in z:
            q=v['id'];rank=v['ranking'];r=metric(rank,targets[q],values)
            r.update(parsed=int(unpack(v['text'],True)[:2]==orig[q]),unchanged=int(rank==raw[q]))
            rec.append(r)
        results[pair]=avg(rec)
        if pair.startswith('normal/'):assert results[pair]['unchanged']==1
    for label,d in results.items():print(label,round(d['current@1'],4),round(d['parsed'],4),flush=True)
    return results
if __name__=='__main__':
    low_priority()
    with single_lock(AOUT/'build.lock'):
        infer()
        if (AOUT/'sealed.json').exists():
            result=evaluate()
            if (AOUT/'results.json').exists():assert result==read(AOUT/'results.json')
            else:save(AOUT/'results.json',result)

