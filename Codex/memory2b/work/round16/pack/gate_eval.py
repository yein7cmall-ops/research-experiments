"""Verify frozen postprocessor and rerun it against recorded answers; Python standard library only."""
import sys,json,hashlib,collections,random
from pathlib import Path
from check_cancel import review,ask
BASE=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
hist=read(BASE/'confirm_policy.json')
assert sha(BASE/'selector.py')==hist['selector'] and sha(BASE/'check_cancel.py')==hist['check']
def measures(records):
    groups=collections.defaultdict(list)
    hist=collections.Counter()
    for item in records:
        s=item['stage'];row=item['row'];old=row['answers']['full']
        before=old['act'];after=item['review']['action'];correct=row['correct']
        hist['n']+=1;hist['start']+=int(before==correct);hist['end']+=int(after==correct)
        hist['cancelStart']+=int(before=='CANCEL' and correct=='ASK');hist['cancelEnd']+=int(after=='CANCEL' and correct=='ASK')
        hist['gain']+=int(after==correct and before!=correct);hist['loss']+=int(after!=correct and before==correct)
        hist['changed']+=int(before!=after);hist['tokens']+=old['tokens'];hist['miss']+=int(correct=='WRITE' and after!='WRITE')
        hist['good']+=int(correct=='WRITE' and after=='WRITE');hist['bad']+=int(correct!='WRITE' and after=='WRITE')
        hist['askedBefore']+=int(before=='ASK');hist['askedAfter']+=int(after=='ASK')
        hist['needed']+=int(correct=='ASK');hist['unnecessary']+=int(after=='ASK' and before!='ASK' and correct!='ASK')
        hist['leftUnresolved']+=int(before!=after and correct=='WRITE')
        groups[row['group']].append(int(after==correct)-int(before==correct))
    rng=random.Random(1616);diff=[]
    effects=list(groups.values());assert len(set(map(len,effects)))==1 or not records
    for i in range(10000):
        z=rng.choices(effects,k=len(effects))
        diff.append(round(100*sum(map(sum,z))/sum(map(len,z)),4))
    hist['groups']=len(groups);hist['ci']=[sorted(diff)[249],sorted(diff)[9749]]
    return dict(hist)
seen=set()
for sub in ['','validation','regression','blind']:
    root=BASE/sub
    if not (root/'records.json').exists():continue
    if sub=='blind':
        assert read(root/'policy.json')['gate']==hist['check']
        assert sha(root/'check_cancel.py')==hist['check']
    records=read(root/'records.json')
    v=[]
    for case in records:
        uid=case['id'];assert uid not in seen;seen.add(uid)
        q={k:case[k] for k in ('target','other','claim','sentences','lang')}
        action=case['answers']['full']['act'];a=review(q,action)
        assert (a['action']=='WRITE')==(action=='WRITE')
        if a['action']!=action:assert (action,a['action'])==('CANCEL','ASK')
        if a['action']=='ASK':a['question']=ask(q)
        v.append(dict(row=case,review=a,stage=sub or 'development'))
    summary={name:measures(selected) for name,selected in ([('all',v)] if sub else [('main',[x for x in v if x['row']['source']!='hard']),('hard',[x for x in v if x['row']['source']=='hard'])])}
    d=dict(summary=summary,decisions={x['row']['id']:x['review'] for x in v})
    if '--make' in sys.argv:(root/'reviewed.json').write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
    else:assert read(root/'reviewed.json')==d
    print(sub or 'first',summary)
    print('changes',[(x['row']['id'],x['review']['reason'],x['row']['correct']) for x in v if x['review']['reason']!='keep'])
print('Verified',len(seen))
