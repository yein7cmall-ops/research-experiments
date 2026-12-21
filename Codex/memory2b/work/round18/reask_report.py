from extract import ROOT,get,sha,stable,load
from memory2b.risk import softmax
from learn_write import score
from collections import Counter
def measure(rows,policy):
    changed=[];out=[];extra=0;checks=0;won=lost=0
    for row in rows:
        y=row['gold'];p=row['prior'];m=p
        if policy and row['recheck']:
            checks+=1;extra+=row['extra']
            if row['margin']>=policy[0] and (row['alternate']=='WRITE' or row['alternate']=='CANCEL' and policy[1]):m=row['alternate']
        if p!=m:
            changed.append(row['id']);won+=int(m==y);lost+=int(p==y)
        out.append(dict(gold=y,pred=m,tokens=row['tokens'],calls=0))
    d=score(out,'pred');d['tokens']+=extra;d['calls']=checks
    return dict(**d,ids=changed,won=won,lost=lost,extra=extra)
def choose(rows):
    baseline=measure(rows,None);best=(baseline['ok'],0,1.,False);chosen=None
    for t in (.25,.5,.75,.90):
        for both in (False,True):
            d=measure(rows,(t,both))
            value=(d['ok'],-len(d['ids']),t,not both)
            if d['bad']<=baseline['bad'] and value>best:chosen=(t,both);best=value
    return chosen
def report(root=ROOT):
    for k,h in get(root/'reask_lock.json').items():assert sha(root/k)==h
    historical=get(root/'historical_native.json')
    records=get(root/'reask_votes.json');votes={z['id']:z['vote'] for z in records}
    assert len(votes)==len(get(root/'reask_input.json'))==len(records)
    assert all(z['lock']==sha(root/'reask_lock.json') for z in records)
    for v in votes.values():
        _,tag,gap=softmax(v['scores']);assert tag==v['tag'] and abs(v['gap']-gap)<1e-7
    diff=[k for k,x in historical.items() if votes[k]['tag']!={'YES':'T','NO':'F','UNKNOWN':'U'}[x['relation']] or votes[k]['tokens']!=x['tokens']]
    data={k:[] for k in ('old','probe','x','x2')}
    for x in load(root/'exam.json.gz'):
        if x['suite']=='nli':continue
        label=x['gold'];p=x['answers']['full'];uid=x['id'];a='ASK';v=votes.get(uid)
        if v:
            assert p['action']=='ASK' and x['state']=='READ'
            rule=x['rule'];a={'T':rule['yes'],'F':rule['no'],'U':'ASK'}[v['tag']]
            cand=next(d for d in x['candidates'] if d['action']==a)
            if a==label['action']:assert cand==label
        if p['action']==label['action']:assert p==label
        data[x['suite']].append(dict(id=uid,gold=label['action'],prior=p['action'],alternate=a,recheck=bool(v),
                                 margin=v['gap'] if v else 0,extra=v['tokens'] if v else 0,tokens=x['tokens']))
    for key in ('x','x2'):
        for x in get(root/'write_results.json')['sets'][key]['rows']:
            v=votes.get(x['id']);assert bool(v)==(x['bare']=='ASK')
            data[key].append(dict(id=x['id'],gold=x['gold'],prior=x['bare'],alternate={'T':'WRITE','F':'CANCEL','U':'ASK'}[v['tag']] if v else 'ASK',
                   recheck=bool(v),margin=v['gap'] if v else 0,extra=v['tokens'] if v else 0,tokens=x['cost']['bare'][0]))
    result={}
    for key,rows in data.items():
        result[key]=dict(base=measure(rows,None),write=measure(rows,(.50,False)),both=measure(rows,(.50,True)))
        print(key,[(a,z['ok'],z['good'],z['bad'],z['miss'],z['over'],z['tokens'],z['calls']) for a,z in result[key].items()])
    folds={};tot=Counter()
    for letter in 'ABCDEFGH':
        tr=[x for x in data['old'] if x['id'][0]!=letter];te=[x for x in data['old'] if x['id'][0]==letter]
        c=choose(tr);r=measure(te,c);folds[letter]=dict(selected=c,metrics=r);tot.update({k:v for k,v in r.items() if k!='ids'})
    stable(root/'reask_results.json',dict(mismatch=diff,runs=result,folds=folds,held=tot,rows=data))
    print('category holdout',tot,'native discrepancies',diff)
if __name__=='__main__':report()
