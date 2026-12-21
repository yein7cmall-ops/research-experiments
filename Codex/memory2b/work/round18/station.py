"""Local evaluation API. Host chooses a scope, sources, authorization and keys. No network calls."""
from __future__ import annotations
import argparse,collections,copy,hashlib,json,math,sys
from pathlib import Path
from attribution_v2 import ExplicitSubjectMemory,confirmed_other
from memory2b import Memory,MiniCPM,normalize,assess
from write_guard import signals,apply_guard,GuardedMemory
from learn_write import score
from recall import recall,search,clean
from triage import queue,combine
from extract import ROOT,load,get
def propose_only(db,scope,key,value,condition,request_id):
    """Pass a suggestion to the trusted host for approval. Never auto-commit."""
    return db.propose(scope,key,value,condition,request_id=request_id,auto_commit=False)
def demo(live=False):
    # Replay the actual saved model trace for the named fixture or explicitly request fresh local inference.
    samples=get(ROOT/'v2_input.json');saved={a['id']:a for a in load(ROOT/'v2_predictions.json.gz')}
    entry=next(x for x in samples if x['id']=='V02-1')
    calls=collections.deque(copy.deepcopy(saved[entry['id']]['reads']))
    def replay(z):
        part=calls.popleft()
        if z!=part['q']:raise ValueError('请求和保存的模型记录不一致')
        return part['response']
    reader=MiniCPM() if live else replay
    with ExplicitSubjectMemory(':memory:',reader) as db:
        db.set_permission('demo',True)
        db.remember('demo','旅行','周末的海边旅行坐火车。')
        db.remember('demo','会议','项目会议已经改到周五下午。')
        db.remember('demo','历史','旧版计划是周二。')
        db.set_permission('other',True);db.remember('other','会议','其他用户的项目会议在周一。')
        recalled=recall(db,'demo','项目会议什么时候开？',['旅行','会议'],k=1)
        d=propose_only(db,'demo','变更','已换号码',entry['q'],'review-1')
        assert db.get('demo','变更') is None
        return dict(mode='本机原模型' if live else '回放已保存的 2B 读数',retrieved=recalled['data'],
                  evidence=entry['q']['sentences'],claim=entry['q']['claim'],before=saved[entry['id']]['base'],
                  after=d['action'],why=d['detail']['reason'],prompt=d['detail'].get('question'),stored=False)
def predict(cases,reader):
    answers=[]
    for row in cases:
        q=normalize(row['q']);verdict=assess(q,reader)
        pred=verdict['action']
        if pred=='WRITE' and verdict.get('tag')=='T' and confirmed_other(q):pred='ASK'
        answers.append(dict(id=row['id'],base=verdict['action'],patched=pred,tokens=verdict['tokens'],calls=verdict.get('calls',0),
                       reasons=sorted(signals(q,verdict)),first_reason=verdict['reason']))
    return answers
def check_cases(rows):
    known=set()
    for r in rows:
        uid=r['id']
        if not isinstance(uid,str) or not uid or len(uid)>120 or uid in known:raise ValueError('题号须为不重复的短文本')
        known.add(uid)
        if not isinstance(r['group'],str) or not r['group'].strip():raise ValueError('缺少场景编号')
        if r['gold'] not in ('ASK','WRITE','CANCEL'):raise ValueError('仅支持 WRITE、CANCEL、ASK')
        q=normalize(r['q'])
        if not q['other']:raise ValueError('这一组测双对象条件，请同时提供 target 和 other')
    if not rows:raise ValueError('题包为空')
def infer(rows,reader):
    check_cases(rows)
    queries=[dict(id=r['id'],q=r['q']) for r in rows]
    preds=predict(queries,reader)
    for p,r in zip(preds,rows,strict=True):
        if p['id']!=r['id']:raise ValueError('题号不一致')
        p.update(group=r['group'],gold=r['gold'])
    return preds
def stats(rows,k):
    s=score(rows,k)
    return {j:s[j] for j in ('n','ok','good','bad','miss','over','tokens','calls')}
def summarize(rows):
    return dict(before=stats(rows,'base'),patched=stats(rows,'patched'),changed=[x['id'] for x in rows if x['base']!=x['patched']],
                wrong=[x['id'] for x in rows if x['patched']!=x['gold']])
def adapt(rows):
    """Bounded search on new topic groups. The returned rules are proposals, never deployed automatically."""
    import itertools
    ids=sorted({x['group'] for x in rows},key=lambda s:hashlib.sha256(('fit/v1/'+s).encode()).digest())
    if len(ids)<12:raise ValueError('自动筛选至少需要 12 个不同场景，以便把开发、校验、复测分开')
    part1=len(ids)//2;part2=part1+len(ids)//4
    splits={g:('fit' if i<part1 else 'validate' if i<part2 else 'test') for i,g in enumerate(ids)}
    def part(k):return [r for r in rows if splits[r['group']]==k]
    train=part('fit');val=part('validate');test=part('test')
    for row in rows:row['proposal']=row['base']
    history=[];rules=[]
    for step in range(8):
        options={}
        for x in train:
            if x['proposal']!='WRITE' or x['gold']=='WRITE':continue
            for m in [1,2]:
                for terms in itertools.combinations(x['reasons'],m):options[terms]=None
        supported=[]
        def reached(terms,bank):return [x for x in bank if x['proposal']=='WRITE' and set(terms)<=set(x['reasons'])]
        for terms in sorted(options):
            touched=reached(terms,train)
            groups=len({x['group'] for x in touched})
            if groups<2 or any(r['gold']=='WRITE' for r in touched):continue
            corrected=sum(r['gold']=='ASK' for r in touched)
            if not corrected:continue
            supported.append((groups,corrected,-len(terms),terms))
        if not supported:break
        terms=max(supported)[-1];rules.append(terms)
        for x in reached(terms,train):x['proposal']='ASK'
        history.append(dict(step=step+1,rule=terms,remaining=stats(train,'proposal')['bad']))
    def report(part):
        before=stats(part,'base');after=stats(part,'proposal')
        passed=after['good']>=before['good'] and after['bad']<before['bad'] and after['miss']<=before['miss'] and after['ok']>=before['ok'] and after['tokens']<=before['tokens']
        return dict(before=before,after=after,passed=passed)
    for group in (val,test):
        for t in rules:
            for x in reached(t,group):x['proposal']='ASK'
    check=report(val);final=report(test)
    return dict(rules=rules,trace=history,groups=splits,training=report(train),validation=check,test=final,
            eligible_for_manual_preview=bool(check['passed'] and final['passed']),automatically_installed=False)
def save(file,x):
    if file is None:print(json.dumps(x,ensure_ascii=False,indent=2))
    else:
        with Path(file).open('x',encoding='utf8') as f:json.dump(x,f,ensure_ascii=False,indent=2)
        print('已保存到',file)
def sample():
    data=get(ROOT/'v2_input.json');truth=get(ROOT/'v2_gold.json')
    return [dict(id=x['id'],q=x['q'],gold=truth[x['id']]['gold'],group=truth[x['id']]['group']) for x in data]
def replay_saved():
    rows=sample();rec={x['id']:x for x in load(ROOT/'v2_predictions.json.gz')}
    checks=collections.deque(z for r in rows for z in rec[r['id']]['reads'])
    def reader(q):
        row=checks.popleft()
        if row['q']!=q:raise ValueError('读取器输入不一致')
        return row['response']
    measured=infer(rows,reader)
    if checks:raise ValueError('尚有未核验读数')
    return measured
def main():
    ap=argparse.ArgumentParser(description='拾忆本机诊断工具。默认只预览。')
    ap.add_argument('command',choices=['demo','sample','evaluate','adapt','template'],nargs='?',default='demo')
    ap.add_argument('--live',action='store_true',help='离线演示改用本机真实 2B')
    ap.add_argument('--input',type=Path);ap.add_argument('--output',type=Path);ap.add_argument('--model-dir')
    args=ap.parse_args()
    if args.command=='demo':return save(args.output,demo(args.live))
    if args.command=='template':
        if not args.output:ap.error('请用 --output 指定新题包文件名')
        with args.output.open('x',encoding='utf8') as f:
            for x in sample():f.write(json.dumps(x,ensure_ascii=False)+'\n')
        return
    if args.command=='sample':preds=replay_saved()
    else:
        if not args.input:ap.error('请提供 --input 标注题包.jsonl')
        rows=[json.loads(t) for t in args.input.read_text('utf-8-sig').splitlines() if t.strip()]
        check_cases(rows);preds=infer(rows,MiniCPM(model_dir=args.model_dir))
    stats_=summarize(preds)
    if args.command=='adapt':stats_['search']=adapt(preds)
    if args.output:stats_['rows']=preds
    save(args.output,stats_)
if __name__=='__main__':main()
