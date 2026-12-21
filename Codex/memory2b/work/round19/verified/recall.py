"""Offline retrieval. Only role/text pairs are features. No generative model is required."""
from __future__ import annotations
import unicodedata as ud, math, re, json, hashlib
from collections import Counter
from pathlib import Path
from functools import lru_cache
from statistics import mean

WORDS=re.compile(r"[a-zÀ-ÿ0-9]+|[\u3400-\u9fff]+")
IGNORE=set("a about after again all also am an and another any are as at back be been before being between both but by can could did do does doing during each for from gave get give going got had has have he her here him his how i if in into is it its just last like many me might more most much my of on one only or our out please recently s say said she should so some such t tell than that the their them then there these they this those through to too up us use was we were what when where which who why will with would you your d ll m ve re should could you gave previously earlier previously".split())
ZH=set('了的我你是在吗呀呢和也有到就那这啊')
def stem(w):
    if w.endswith('ies') and len(w)>4:return w[:-3]+'y'
    if w.endswith('ing') and len(w)>6:
        w=w[:-3]
        if w[-1]==w[-2]:w=w[:-1]
    elif w.endswith('ed') and len(w)>5:w=w[:-2]
    elif w.endswith('s') and len(w)>3 and not w.endswith(('us','ss','is')):w=w[:-1]
    if w.endswith('e') and len(w)>4:w=w[:-1]
    return w
def tokenize(text):
    for w in WORDS.findall(ud.normalize("NFKC",text).lower()):
        if '\u3400'<=w[0]<='\u9fff':
            yield from (w[i:i+2] for i in range(len(w)-1))
            yield from (i for i in w if i not in ZH)
        elif w not in IGNORE:yield stem(w)
def clean(session):
    if isinstance(session,str):session=[('user',session)]
    result=[]
    for turn in session:
        if isinstance(turn,dict):r,t=turn['role'],turn['content']
        else:r,t=turn
        if r not in ('user','assistant','system','tool') or not isinstance(t,str):raise ValueError('invalid role/content')
        result.append((r,t))
    return tuple(result)
def compile_session(pairs):
    turns=tuple((r,tuple(tokenize(t))) for r,t in pairs)
    alltf=Counter();user=Counter();assistant=Counter();first=Counter();bigrams=set();ub=set()
    for r,terms in turns:
        alltf.update(terms)
        if r=='user':
            if not first:first.update(terms)
            user.update(terms);ub.update(zip(terms,terms[1:]))
        if r=='assistant':assistant.update(terms)
        bigrams.update(zip(terms,terms[1:]))
    digest=hashlib.sha256(json.dumps(pairs,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    channels=(alltf,user,assistant,first)
    return (channels,tuple(t.total() for t in channels),turns,bigrams,ub,digest)
NAMES=['bm25','user','assistant','first','all_cover','user_cover','first_cover','pair','user_pair',
       'best_turn','best_user','best_assistant','compact','user_compact','rarest','rare_user','numeric','role_match','phrase_user','short_answer','user_turns','two_turns']
BASE=[1.]+[0.]*(len(NAMES)-1)
STRONG=[1.,1.,0.,0.,0.,.5,0.,.3,.3,0.,.5]+[0.]*(len(NAMES)-11)
def matrix(query,docs):
    """Matrix in input order. Ties use a hash of role/text, not session metadata."""
    if not isinstance(query,str) or not query.strip():raise ValueError('请输入非空问题')
    if not docs:return []
    seq=tuple(tokenize(query));q=tuple(dict.fromkeys(seq));unique=set(q);pairs=set(zip(seq,seq[1:]))
    focus=bool(re.search(r"\b(?:you|your|recommended|suggested|advice|suggestions?)\b|你(?:的|说|推荐|建议)",query,re.I))
    n=len(docs)
    means=[max(1.,sum(d[1][k] for d in docs)/n) for k in range(4)]
    idfs=[]
    for k in range(4):
        idfs.append({w:math.log((n+1)/(.5+sum(w in d[0][k] for d in docs))) for w in q})
    idf=idfs[0];den=sum(idf.values()) or 1.
    digits={w for w in q if w.isdigit()}
    out=[]
    for channels,lens,turns,bigrams,ub,_ in docs:
        scores=[]
        for k,tf in enumerate(channels):
            factor=1.2*(.25+.75*lens[k]/means[k])
            scores.append(sum(idfs[k][w]*tf[w]*2.2/(tf[w]+factor) for w in q if w in tf))
        cov=lambda tf:sum(idf[w] for w in q if w in tf)/den
        top=[0.,0.,0.];near=[0.,0.];hits=0;two=[]
        for r,words in turns:
            if not unique.intersection(words):continue
            with_pos=[(i,w) for i,w in enumerate(words) if w in unique]
            terms={w for i,w in with_pos};val=cov(terms)
            x=1 if r=='user' else 2
            top[0]=max(top[0],val);top[x]=max(top[x],val)
            if r=='user':hits+=val>=.45
            two.append(val)
            for j,(idx,w) in enumerate(with_pos):
                window={w}
                for i,u in with_pos[j+1:]:
                    if i-idx>12:break
                    window.add(u)
                fine=cov(window)
                near[0]=max(near[0],fine)
                if x==1:near[1]=max(near[1],fine)
        rare=max(idf.values(),default=0)
        a,u,b,f=channels
        order=lambda tf:max((idf[w] for w in q if w in tf),default=0.)/(rare or 1)
        big=lambda ts:len(ts&pairs)/max(1,len(pairs))
        out.append(scores+[cov(a),cov(u),cov(f),big(bigrams),big(ub),*top,*near,order(a),order(u),
           len(digits.intersection(a))/max(1,len(digits)),scores[2 if focus else 1],big(ub)*cov(u),
           top[1]/(1+math.log1p(lens[1])*.2),math.log1p(hits),sum(sorted(two,reverse=True)[:2])])
    # One common divisor per feature for each query. BM25 ordering is unchanged.
    scale=[max(col) or 1. for col in zip(*out)]
    return [[round(v/s,8) for v,s in zip(row,scale,strict=True)] for row in out]
def rank(x,weights):
    if len(weights)!=len(NAMES) or not all(type(v) in (float,int) and math.isfinite(v) for v in weights):
        raise ValueError('invalid ranking coefficients')
    return sorted(range(len(x)),key=lambda i:-sum(a*b for a,b in zip(x[i],weights,strict=True)))
def policy():
    d=json.loads(Path(__file__).with_name('ranking.json').read_text('utf8'))
    if d['features']!=NAMES:raise ValueError('wrong feature version')
    return d['selected']
def search(query,sessions,k=5,weights=None):
    if type(k)!=int or not 1<=k<=256:raise ValueError('k 须为 1 到 256')
    docs=[compile_session(clean(s)) for s in sessions]
    ix=sorted(range(len(docs)),key=lambda i:docs[i][-1])
    x=matrix(query,[docs[i] for i in ix])
    w=policy() if weights is None else weights
    # Do not send zero-overlap entries to a real memory client.
    return [ix[i] for i in rank(x,w) if x[i][0]>0][:k]
def recall(db,scope,query,keys,*,k=5,max_bytes=2048,weights=None):
    """Restrict retrieval to an explicit allowlist of active keys in one scope."""
    if not isinstance(keys,(tuple,list)):raise ValueError('请给出允许读取的字段')
    active=db.snapshot(scope,keys);names=list(active)
    docs=[str(n)+' '+json.dumps(active[n]['value'],ensure_ascii=False,sort_keys=True) for n in names]
    picks=[names[i] for i in search(query,docs,k=k,weights=weights)]
    ctx=db.context(scope,picks,max_bytes=max_bytes)
    if any(active[n]['version']!=ctx['versions'].get(n) for n in picks if n not in ctx['skipped']):
        raise RuntimeError('检索期间记录发生变化，请重试')
    return ctx
