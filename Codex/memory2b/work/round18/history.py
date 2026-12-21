"""Read-only ranked views of independent dated conversations. Bound to a caller-selected scope."""
from __future__ import annotations
import json,hashlib,math
from memory2b import Rejected,InvalidRequest
from recall import clean,compile_session,matrix,rank,policy,BASE
from extract import ROOT,get
from passages import pack
from packed_turns import reduced
def validate_snapshot(db,scope,keys,versions):
    now=db.snapshot(scope,keys)
    if {k:r['version'] for k,r in now.items()}!=versions:raise Rejected('候选来源已更新或撤销，请重新检索')
def retrieve(db,scope,keys,question,*,k=5,strategy='lexical',encoder=None,max_chars=3400):
    """Host gives an explicit list of allowed live records. No read of cross-scope or withdrawn content."""
    if not isinstance(keys,(tuple,list)) or len(keys)>256:raise InvalidRequest('请指定本次允许读取的 0 至 256 个键')
    if type(k)!=int or not 1<=k<=256:raise InvalidRequest('k 超出范围')
    if not isinstance(question,str) or not question.strip() or len(question)>2048:raise InvalidRequest('问题无效')
    if strategy not in ('lexical','hybrid','stress','bm25'):raise InvalidRequest('未知检索方式')
    if type(max_chars)!=int or not 256<=max_chars<=20000:raise InvalidRequest('摘录字数限制应在 256 至 20000 之间')
    docs=db.snapshot(scope,keys);versions={n:r['version'] for n,r in docs.items()}
    sessions=[];dates=[];names=[]
    for n,d in docs.items():
        v=d['value']
        if not isinstance(v,dict) or not isinstance(v.get('date'),str) or not v['date'].strip() or len(v['date'])>60 or not isinstance(v.get('turns'),list):
            raise InvalidRequest('每条会话需要 date 文本和 turns 数组')
        if not v['turns']:raise InvalidRequest('会话不能为空')
        sessions.append(clean(v['turns']));dates.append(v['date']);names.append(n)
    if not sessions:return dict(keys=[],excerpt='',versions={},strategy=strategy)
    # Use sortable ISO dates to preserve chronology, independent of the caller's key order.
    chronology=sorted(range(len(names)),key=lambda j:(dates[j],j))
    names=[names[i] for i in chronology];sessions=[sessions[i] for i in chronology];dates=[dates[i] for i in chronology]
    corpus=[compile_session(s) for s in sessions]
    ix=sorted(range(len(names)),key=lambda j:corpus[j][-1]);a=matrix(question,[corpus[j] for j in ix])
    if strategy in ('lexical','bm25'):
        positions=rank(a,policy() if strategy=='lexical' else BASE)
        picks=[ix[i] for i in positions if a[i][0]>0][:k]
        text=pack(question,sessions,dates,picks,limit=max_chars)
    else:
        if encoder is None:raise InvalidRequest('混合检索需要传入已加载的本地编码器')
        from dense import users,qtext
        from dense_fit import rank_scores
        utterances=[users(s) for s in sessions];alltexts=[t for section in utterances for t in section]
        embedding=encoder.encode([qtext(question)]+alltexts);scores=[];p=1
        for u in utterances:
            scores.append([round(float(x),7) for x in embedding[p:p+len(u)]@embedding[0]]);p+=len(u)
        recipe=get(ROOT/('hybrid_policy.json' if strategy=='hybrid' else 'high_noise.json'))['selected']
        positions=rank_scores(a,[max(scores[i]) for i in ix],recipe)
        picks=[ix[i] for i in positions[:k]]
        text=reduced(question,sessions,dates,picks,scores,max_chars)
    if picks and max_chars//len(picks)<100:raise InvalidRequest('每条候选的摘录预算太低，请降低 k 或增大 max_chars')
    if len(text)>max_chars:raise InvalidRequest('摘录预算不足，请减少候选')
    validate_snapshot(db,scope,keys,versions)
    return dict(keys=[names[i] for i in picks],excerpt=text,versions=versions,strategy=strategy)
def answer(db,scope,keys,question,*,k=5,strategy='lexical',encoder=None,max_chars=2600,max_new_tokens=96):
    """Preview only. Revalidate every allowed source before releasing a generated answer."""
    keys=list(keys) if isinstance(keys,(tuple,list)) else keys
    view=retrieve(db,scope,keys,question,k=k,strategy=strategy,encoder=encoder,max_chars=max_chars)
    if not view['keys']:return dict(text='没有相关的当前记录。',sources=[],usage={'input':0,'output':0})
    if not callable(getattr(db.reader,'chat',None)):raise InvalidRequest('需要本地文本生成器')
    r=db.reader.chat(question,{'data':{'excerpts':view['excerpt']}},max_new_tokens=max_new_tokens)
    validate_snapshot(db,scope,keys,view['versions'])
    return {**r,'sources':view['keys'],'versions':view['versions'],'strategy':strategy}
