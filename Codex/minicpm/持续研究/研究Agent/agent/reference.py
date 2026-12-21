"""Follow-up on ordinal coreference. Previously used validation facts, new names and surface forms."""
from .common import *
set_local(1)
from . import mention_chain as prev
from .role_task import R,CONCEPTS,CN
from .mention_chain import TRACK,ar,FOCUS,unpack,normalize,_RULES
from collections import Counter,defaultdict
import numpy as np,re
D=OUT/'reference';MODES=('prior','last','scope')
ORIGINAL=re.compile(r'\b(first|former|earlier|second|latter|later)\b|前者|后者|前一个|后一个|第一(?:位|个|项)|第二(?:位|个|项)|前一位|后一位|前一项|后一项',re.I)
NEG=re.compile(r'(?:\bnot|\bexcept|\bexclude|\bexcluding|\bskip|\bignore|\bapart from|\brather than|\bwithout)\s+(?:(?:the|that)\s+)?$|(?:不是|排除|不查|除去|别选|不要|非|不含|不看|跳过|不选)\s*$|(?:不问|别查|别问)\s*$',re.I)
def ordinal(text,kind):
    options=[]
    for m in ORIGINAL.finditer(text):
        word=m[0].lower();choose=int(word in ('second','latter','later') or word.startswith(('第二','后')))
        if kind=='scope' and NEG.search(text[max(0,m.start()-28):m.start()]):choose=1-choose
        options.append(choose)
    return options[-1] if options else None
def resolve(c,text,model,mode):
    if mode=='prior':return prev.resolve(c,text,model,'model')
    s=normalize(text);names=prev.names_in(c,s)
    if len(names)!=2:return prev.resolve(c,text,model,'model')
    ordered=sorted(names,key=lambda n:s.find(n))
    q=ordinal(s,mode)
    if q is None:return prev.resolve(c,text,model,'model')
    who=ordered[q];rels=[k for k,n in c.question_lookup[0][ar.signature(who)] if n==who]
    if not rels:return prev.resolve(c,text,model,'model')
    rel=max(sorted(rels),key=lambda k:ar.relscore(s,who,k))
    return _RULES[rel][0].format(who)
def phrasing(sp,tag,lang,a,b,what,side):
    if sp=='dev':
        x,y=(['first','second'] if lang=='en' else ['前者','后者'])
        word,other=(x,y) if side==0 else (y,x)
        if lang=='en':
            lead=f'Entries {a} and {b}. I need the {what}. '
            return lead+[f'Take the {word} one.',f'Exclude the {other} entry.',f'I initially chose the {other}. Correction, I need the {word}.',
                        f'Please check {a if not side else b} specifically.'][tag]
        lead=f'名单上有 {a} 和 {b}，现在核对{what}。'
        return lead+[f'选择{word}。',f'排除{other}。',f'原来选了{other}，我改主意了，要{word}。',f'请查 {a if not side else b} 的信息。'][tag]
    if lang=='en':
        word,other=(('former','latter') if not side else ('latter','former'))
        lead=f'For the {what}, I see two files in this order, {a} followed by {b}. '
        return lead+[f'Report on the {word}, please.',f'Proceed with the one that is not the {other}.',
                    f'The {other} was my original pick. On reflection use the {word} instead.',
                    f'Please use the file for {a if not side else b}.'][tag]
    word,other=(('第一位','第二位') if not side else ('第二位','第一位'))
    lead=f'要核实{what}。候选依次为 {a}、{b}。'
    return lead+[f'这次是名单上的{word}。',f'这回不要{other}。',f'先前报过{other}，最新决定改用{word}。',
                f'请核实 {a if not side else b} 的那份资料。'][tag]
def generate():
    _,test=ar.load_public(TRACK,'test');_,val=ar.load_public(TRACK,'val')
    used={unpack(q,True)[1] for i,q in test};pairs=defaultdict(list);seen=set();excluded=Counter();data=defaultdict(list);refs=defaultdict(list)
    counts=Counter(unpack(q,True)[:2] for i,q in val)
    for qid,q in sorted(val,key=lambda z:digest(['ordinal',z[1]])):
        k,n,_=unpack(q,True)
        if n in used:excluded['test']+=1
        elif counts[k,n]!=1:excluded['collision']+=1
        elif n in seen:excluded['repeat']+=1
        else:seen.add(n);pairs[k].append((n,qid))
    splitnames=defaultdict(set)
    for rel,items in sorted(pairs.items()):
        excluded['odd']+=len(items)%2
        for j in range(0,len(items)-1,2):
            (a,x),(b,y)=items[j:j+2]
            if a in b or b in a:excluded['nested']+=2;continue
            group=identifier('re-ordinal/'+a+'/'+b)
            split='dev' if int(group[:8],16)%3==0 else 'check';tag=int(group[8:],16)%4
            splitnames[split].update((a,b))
            for lang,words in (('en',CONCEPTS),('zh',CN)):
                for side in [0,1]:
                    q=phrasing(split,tag,lang,a,b,words[R.index(rel)],side)
                    uid=identifier(group+'/'+lang+'/'+str(side));data[split].append(dict(id=uid,text=q))
                    refs[split].append(dict(id=uid,pair=group,case=tag,lang=lang,qid=(x,y)[side]))
    assert not splitnames['dev']&splitnames['check'] and not used&seen
    assert sum(len(v) for v in splitnames.values())+sum(excluded.values())==len(val)
    out=dict(excluded=dict(excluded),test_name_overlap=0,development_check_name_overlap=0,parts={})
    for sp in ['dev','check']:
        d=D/sp
        for fname,z in [('queries',data[sp]),('gold',refs[sp])]:
            assert len(z)==len({r['id'] for r in z})
            write_rows(d/(fname+'.jsonl.gz'),sorted(z,key=lambda r:r['id']))
        out['parts'][sp]=dict(names=len(splitnames[sp]),n=len(data[sp]),queries=sha(d/'queries.jsonl.gz'),gold=sha(d/'gold.jsonl.gz'))
    save(D/'dataset.json',out);print('prepared ordinal study',out,flush=True)
def provenance():
    return {p.relative_to(ROOT).as_posix():sha(p) for p in [ROOT/'REFERENCE.md',Path(__file__),D/'dataset.json',
        ROOT/'agent/mention_chain.py',ROOT/'agent/role_study.py',ROOT/'agent/ask_route.py',FOCUS/'frozen.json',ar.VROOT/'lock.json',
        ar.VROOT/'fit_values.npz',ST/f'statements_{TRACK}_val.jsonl',ST/f'queries_{TRACK}_val.jsonl']}
def predict(sp):
    d=D/sp;file=d/'submitted.json'
    if file.exists():return
    if sp=='check':assert read(D/'selection.json')['source']==provenance()
    q=d/'queries.jsonl.gz';assert sha(q)==read(D/'dataset.json')['parts'][sp]['queries']
    raw=rows(q);assert all(set(t)=={'id','text'} for t in raw)
    docs=rows(ST/f'statements_{TRACK}_val.jsonl')
    public=sorted([(r['id'],r['text'],int(r['year']),float(r['t'])) for r in docs],key=lambda z:z[3])
    corpus=ar.prepare(public);model=read(FOCUS/'frozen.json')['model'];mdl,spec=ar.local_model()
    req={};mapping={};hashes={}
    for arm in MODES:
        ids=[]
        for x in raw:
            s=resolve(corpus,x['text'],model,arm);t=digest(s);req[t]=s;ids.append((x['id'],t))
        mapping[arm]=ids
    queue=sorted(req.items());answers={}
    for j in range(0,len(queue),650):
        if (OUT/'STOP').exists():raise InterruptedError()
        sub=queue[j:j+650];path=d/'chunks'/(digest(sub)[:18]+'.jsonl.gz')
        if not path.exists():write_rows(path,ar.predict(corpus,sub,'original',mdl,spec))
        pred=rows(path);assert [(z['query_id'],z['recovered']) for z in pred]==sub
        answers.update({v['query_id']:v['ranking'] for v in pred})
    for name,index in mapping.items():
        f=d/(name+'.jsonl.gz');write_rows(f,[dict(id=i,ranking=answers[k]) for i,k in index]);hashes[name]=sha(f)
    save(file,dict(inputs=provenance(),locked=sha(D/'selection.json') if sp=='check' else None,outputs=hashes,when=now()))
def grade(sp):
    from .scale_study import load_truth
    d=D/sp;seal=read(d/'submitted.json');assert seal['inputs']==provenance()
    if sp=='check':assert seal['locked']==sha(D/'selection.json')
    meta=read(D/'dataset.json')['parts'][sp];assert meta['gold']==sha(d/'gold.jsonl.gz') and meta['queries']==sha(d/'queries.jsonl.gz')
    refs=rows(d/'gold.jsonl.gz');y=load_truth(TRACK,'val');valid={x['id'] for x in rows(ST/f'statements_{TRACK}_val.jsonl')}
    results={};accuracy={}
    for arm in MODES:
        f=d/(arm+'.jsonl.gz');assert sha(f)==seal['outputs'][arm]
        by=defaultdict(Counter);pairs=defaultdict(list);z=defaultdict(list)
        for i,r in zip(rows(f),refs,strict=True):
            assert i['id']==r['id'] and len(i['ranking'])==len(set(i['ranking']))==5 and set(i['ranking'])<=valid
            v=i['ranking'][0];hit=v in y[r['qid']][1];z[r['pair']].append(int(hit))
            for code in ['all',r['lang'],'task'+str(r['case'])]:
                by[code].update(n=1,correct=hit,stale=v in y[r['qid']][0]-y[r['qid']][1])
                pairs[code,r['pair'],r['lang']].append(hit)
        for (code,_,_),bits in pairs.items():
            assert len(bits)==2;by[code].update(pairs=1,both=all(bits))
        results[arm]={k:dict(v) for k,v in by.items()};accuracy[arm]=z
    out=dict(methods=results,seal=sha(d/'submitted.json'))
    if sp=='check':
        selected=read(D/'selection.json')['leader'];ids=sorted(accuracy['prior'])
        rng=np.random.default_rng(1393);idx=rng.integers(0,len(ids),size=(5000,len(ids)))
        diff=np.array([(sum(accuracy[selected][k])-sum(accuracy['prior'][k]))/4. for k in ids])
        out.update(leader=selected,delta=float(diff.mean()),ci=np.quantile(diff[idx].mean(1),[.025,.975]).tolist())
    else:out['leader']=max(MODES,key=lambda k:(results[k]['all']['both'],results[k]['all']['correct']))
    f=d/'results.json'
    if f.exists():assert read(f)==out
    else:save(f,out)
    print(sp,out['leader'],[(k,z['all']) for k,z in results.items()],flush=True)
    return out
def run():
    if not (D/'dataset.json').exists():generate()
    predict('dev');chosen=grade('dev')
    if not (D/'selection.json').exists():save(D/'selection.json',dict(source=provenance(),leader=chosen['leader'],dev=sha(D/'dev/results.json'),when=now()))
    assert read(D/'selection.json')['leader']==chosen['leader']
    predict('check');return grade('check')
if __name__=='__main__':
    low_priority()
    with single_lock(D/'session.lock'):run()
