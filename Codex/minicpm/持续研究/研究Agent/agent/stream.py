"""Cross-batch policy transfer. Only development data enter proposal and fitting."""
from .common import *
from . import learn as legacy
from .registry import Journal,monitor
from .grammar import apply,parse
from dataclasses import asdict
from collections import Counter
import numpy as np,math,re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics.pairwise import cosine_similarity
SHAPES='one group item outside two_groups two_items paired cross exclude_two all group_except all_but_group all_but_item other_pair first second left right'.split()
SEED=dict(method='cells',options=asdict(legacy.Hypothesis(extra='seed')))
JOINT=dict(method='relative',pool='mix',model='linear',c=5.,floor=0.,word=False)
def shape(r):
    if r['action']!='WRITE':return r['action']
    for k in SHAPES:
        a,t=apply(r['text'],k)
        if a=='WRITE' and t==r['targets']:return k
    return 'HOLD'
def joint(train,visible,cfg):
    fit=(legacy.template_data() if cfg['pool']=='mix' else [])+train
    utter=[parse(r['text'])[0].casefold() for r in fit+visible]
    y=[shape(r) for r in fit];cut=len(y)
    if cfg['word']:
        enc=TfidfVectorizer(token_pattern=r'(?u)\[.*?\]|[a-z0-9]+|[\u4e00-\u9fff]',ngram_range=(1,3),sublinear_tf=True)
    else:enc=TfidfVectorizer(analyzer='char',ngram_range=(1,5),sublinear_tf=True)
    try:
        enc.fit(utter[:cut]);m=enc.transform(utter)
    except ValueError:
        return [(['HOLD',[]],0.) for _ in visible]
    if len(set(y))==1:
        labels=[y[0]]*len(visible);prob=[1.]*len(labels)
    elif cfg['model']=='linear':
        model=LogisticRegression(C=cfg['c'],max_iter=450,solver='lbfgs',random_state=71)
        model.fit(m[:cut],y);p=model.predict_proba(m[cut:]);prob=p.max(1);labels=model.classes_[p.argmax(1)]
    else:
        pred=[];prob=[]
        for start in range(cut,m.shape[0],128):
            sim=cosine_similarity(m[start:start+128],m[:cut])
            for row in sim:
                j=int(np.argmax(row));prob.append(float(row[j]));pred.append(y[j])
        labels=pred
    out=[]
    for label,s,r in zip(labels,prob,visible,strict=True):
        a,t=apply(r['text'],str(label))
        if a=='INVALID':a,t='HOLD',[]
        out.append(([a,t],float(s)))
    return out
def infer(train,visible,c,cache):
    assert all(set(x)=={'id','text'} for x in visible)
    if c['method']=='cells':
        cfg=legacy.Hypothesis(**c['options']);key=legacy.predict_key(cfg)
        if key not in cache:cache[key]=legacy.probabilities(train,visible,cfg)
        return [legacy.decide(x,cfg) for x in cache[key]]
    assert c['method']=='relative'
    key=digest({k:v for k,v in c.items() if k!='floor'})
    if key not in cache:cache[key]=joint(train,visible,c)
    return [(['HOLD',[]] if a[0]=='WRITE' and p<c['floor'] else a) for a,p in cache[key]]
def key(c):return digest(c)[:16]
def evidence(h):
    complete=read(h/'complete.json')
    assert complete['result']==sha(h/'result.json') and complete['policy']==sha(h/'frozen.json')
    chosen=read(h/'frozen.json')
    assert chosen['history']==sha(h/'history.jsonl')
    return chosen,read(h/'result.json')
def prior(home):
    candidates=[]
    for f in sorted(home.parent.glob('*/complete.json')):
        if f.parent==home:continue
        cfg,res=evidence(f.parent)
        if res.get('transfer',False):
            candidates.append((read(f)['when'],f.parent.name,cfg['config'],sha(f)))
    if not candidates:return dict(config=SEED,from_study=None)
    ts,name,c,h=max(candidates)
    return dict(config=c,from_study=name,commit=h)
def propose(hist,previous):
    seen={r['key'] for r in hist}
    initial=[(previous,'以此前通过验收的结构或最初种子为对照'),(SEED,'旧逐格种子模型'),
        (JOINT,'联合学习操作及相对位置，减少不完整的组合'),
        (dict(JOINT,pool='train'),'不用旧模板，检查当前领域迁移'),
        (dict(JOINT,pool='train',model='neighbor'),'用最接近的开发句式作强对照'),
        (dict(JOINT,word=True),'换成词语和位置标记，检验表面差异')]
    for cfg,why in initial:
        if key(cfg) not in seen:return cfg,why
    if len(hist)>=20:return None,'本批 20 轮预算用完'
    if len(hist)>=7 and max(map(legacy.objective,hist[-6:]))<=max(map(legacy.objective,hist[:-6])):
        return None,'连续 6 轮没有改进'
    ranked=sorted([r for r in hist if r['cfg']['method']=='relative'],key=legacy.objective,reverse=True)
    for rec in ranked:
        best=rec['cfg'];m=rec['metrics'];pool=[]
        if m['wrong_write']:
            for th in (.2,.4,.65,.8):pool.append((dict(floor=th),f"比较组误写 {m['wrong_write']} 次，试验写入阈值 {th}"))
        if m['missed'] or m['omitted_cells']:
            for th in [0.,.1]:pool.append((dict(floor=th),'减少转确认，检查完全漏写'))
        if best['model']=='linear':
            for val in (1.,20.):pool.append((dict(c=val),'调整联合分类器正则强度'))
        else:pool.append((dict(model='linear'),'检查近邻与线性方法的差异'))
        pool.extend([(dict(word=not best['word']),'检验词特征与字符特征的差异'),
                       (dict(pool='mix' if best['pool']=='train' else 'train'),'改用另一组训练来源'),
                       (dict(model='neighbor',c=5.),'改用相对位置近邻')])
        for change,why in pool:
            config=best|change
            if key(config) not in seen:return config,why
    return None,'可检验假设已用完'
def lock_inputs(h):
    a=legacy.validation_stats(h);path=h/'stream.json'
    spec=dict(data=sha(h/'study.json'),code={f:sha(ROOT/f) for f in ['CONTINUE.md','agent/stream.py','agent/learn.py','agent/grammar.py']})
    if not path.exists():save(path,spec|dict(prior=prior(h)))
    held=read(path)
    if any(v!=held[k] for k,v in spec.items()):raise ValueError('changed protocol or study')
    src=held['prior'].get('from_study')
    if src and sha(h.parent/src/'complete.json')!=held['prior']['commit']:raise ValueError('changed prior')
    return held['prior']['config']
def select(h,deadline,limit,journal):
    first=lock_inputs(h);file=h/'history.jsonl';fixed=h/'frozen.json'
    hist=rows(file) if file.exists() else []
    for i,r in enumerate(hist):
        d=h/'trials'/r['key']
        if (r['key']!=key(r['cfg']) or r['number']!=i+1 or r!=read(d/'result.json') or
            sha(d/'predictions.jsonl')!=r['predictions']):raise ValueError('development evidence changed')
    if fixed.exists():
        winner=read(fixed)
        if winner['history']!=sha(file) or winner['stream']!=sha(h/'stream.json'):raise ValueError('development selection changed')
        return winner
    train=rows(h/'allowed/train.jsonl');dev=rows(h/'allowed/compare.jsonl')
    visible=[dict(id=r['id'],text=r['text']) for r in dev];cache={};added=0
    while not check_stop(deadline):
        c,why=propose(hist,first)
        if c is None:break
        if added>=limit:return None
        start=time.monotonic();trial=h/'trials'/key(c)
        journal.add('hypothesis',key=key(c),reason=why)
        pred=infer(train,visible,c,cache)
        write_rows(trial/'predictions.jsonl',[dict(id=r['id'],answer=a) for r,a in zip(dev,pred,strict=True)])
        rec=dict(key=key(c),cfg=c,number=len(hist)+1,reason=why,seconds=round(time.monotonic()-start,4),
                 metrics=legacy.measure(pred,dev),predictions=sha(trial/'predictions.jsonl'))
        rec['best']=not hist or legacy.objective(rec)>max(map(legacy.objective,hist))
        hist.append(rec);save(trial/'result.json',rec);write_rows(file,hist);added+=1
        journal.add('decision',trial=rec['key'],metrics=rec['metrics'],incumbent=rec['best'])
        monitor(h,dict(phase='development',pid=os.getpid(),trial=len(hist),current=rec))
        print('research',h.name,rec['number'],why,'correct',rec['metrics']['exact'],'wrong_write',rec['metrics']['wrong_write'],flush=True)
    if check_stop(deadline):return None
    best=max(hist,key=legacy.objective)
    winner=dict(at=now(),selected=best['key'],config=best['cfg'],first=first,n=len(hist),reason=why,history=sha(file),stream=sha(h/'stream.json'))
    save(fixed,winner);journal.add('freeze',digest=sha(fixed));return winner
def infer_final(h,chosen):
    path=h/'audit_predictions.jsonl';commit=h/'audit_commit.json'
    if commit.exists():
        r=read(commit)
        if r['frozen']!=sha(h/'frozen.json') or not path.exists() or r['pred']!=sha(path):raise ValueError('changed sealed decisions')
        return
    train=rows(h/'allowed/train.jsonl')+rows(h/'allowed/compare.jsonl')
    visible=rows(h/'sealed/questions.jsonl');cache={};answers=[dict(id=v['id']) for v in visible]
    for name in ('first','config'):
        preds=infer(train,visible,chosen[name],cache)
        for r,a in zip(answers,preds,strict=True):r[name]=a
    # Recover only if a fully regenerated pre-commit prediction matches. Never trust a leftover alone.
    if path.is_file() and rows(path)!=answers:raise ValueError('interrupted outputs differ from fresh inference')
    write_rows(path,answers)
    save(commit,dict(when=now(),pred=sha(path),n=len(answers),frozen=sha(h/'frozen.json')))
def verdict(raw):
    a,b=[raw['metrics'][x] for x in ('first','config')];reasons=list(raw['why'])
    if b['missed']>a['missed']:reasons.append('完全漏写增加')
    if b['exact']<a['exact']:reasons.append('整题正确数下降')
    if b['good_write']<=a['good_write'] and b['wrong_write']>=a['wrong_write']:reasons.append('没有改善写入质量')
    costs={str(v):round(b['utility']-a['utility']-(v-3)*(b['wrong_write']-a['wrong_write']),6) for v in (1,3,10)}
    return dict(raw,transfer=not reasons,transfer_reasons=reasons,sensitivity=costs,deployment=False)
def run(h,deadline,limit=20):
    with single_lock(h/'session.lock'):
        if (h/'complete.json').exists():evidence(h);return 'complete'
        journal=Journal(h/'journal');chosen=select(h,deadline,limit,journal)
        if not chosen or check_stop(deadline):return 'paused'
        monitor(h,dict(phase='audit',pid=os.getpid(),trial=chosen['n']))
        infer_final(h,chosen)
        if check_stop(deadline):return 'paused'
        result=verdict(legacy.audit(h));save(h/'result.json',result)
        last=journal.entries[-1] if journal.entries else {}
        if last.get('event')!='one_shot_audit':
            journal.add('one_shot_audit',status=result['decision'],transfer=result['transfer'],sha=sha(h/'result.json'))
        elif last['detail']['sha']!=sha(h/'result.json'):raise ValueError('unexpected repeat inspection')
        save(h/'complete.json',dict(result=sha(h/'result.json'),when=now(),policy=sha(h/'frozen.json')))
        monitor(h,dict(phase='complete',decision=result['decision'],transfer=result['transfer']))
        return 'complete'
