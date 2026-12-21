"""Rebuild write and selective-review comparisons. No inference, no external I/O."""
import sys,math,hashlib,json,gzip,random,statistics
from collections import Counter
from pathlib import Path
from extract import ROOT,sha,load,get,stable
from learn_write import score,paired,qualify,CONTROL
from memory2b import Memory,normalize
from memory2b.risk import softmax
from write_guard import GuardedMemory
from collect_write import exercise,verify_program
from cycle2 import fit,record_replay
from resume_x2 import clean_input
from triage import queue,combine
ACTION={'T':'WRITE','F':'CANCEL','U':'ASK'}
def verify(k,root=ROOT):
    verify_program();sealed=get(root/(k+'_sealed.json'));manifest=get(root/(k+'_manifest.json'))
    pred=root/(k+'_predictions.json.gz')
    assert hashlib.sha256(gzip.decompress(pred.read_bytes())).hexdigest()==sealed['predictions']
    assert manifest['input']==sha(root/(k+'_input.json')) and sealed['lock']==sha(root/(k+'_predlock.json'))
    if k=='natural':assert manifest['gold']==sha(root/'natural_gold.json')
    else:assert get(root/(k+'_unseal.json'))['labels']==sha(root/(k+'_gold.json'))
    rows=get(root/(k+'_input.json'));answers=get(root/(k+'_gold.json'));predictions=load(pred)
    assert len(rows)==len(answers)==sealed['count']
    if k=='x2':
        assert get(root/'record_policy.json')==fit()
        assert get(root/'x2_amend.json')['review']==sha(root/'review_commit.json')
        assert get(root/'review_commit.json')['plan']==sha(root/'review_plan.json')
        assert get(root/'review_plan.json')['source']==sha(root/'x2_input.json')
        marks=get(root/'review_commit.json')['marks']
        assert set(marks)==set(answers)
    out=[];jobs=[]
    for row,p in zip(rows,predictions,strict=True):
        if k=='x2':row=clean_input(row)
        uid=row['id'];q=row['q'];y=answers[uid]
        assert uid==p['id'] and p['freeze']==sealed['lock']
        z=dict(id=uid,group=y['group'],kind=y['kind'],gold=y['gold'],lang=q['lang'],tokens=p['base']['tokens'],calls=len(p['reads']),
               margin=p['base'].get('gap'),reason=p['base']['reason'],rule=p['guard'].get('guard',None),cost={})
        for arm,cl,policy in [('base',Memory,None),('static',GuardedMemory,CONTROL),('guard',GuardedMemory,None)]:
            d=exercise(cl,uid,q,p['reads'],policy)
            assert d==p[arm]
            z[arm]=d['action'];z['cost'][arm]=[d['tokens'],len(p['reads'])]
        if k=='natural':z['q']=q
        else:
            raw=p['bare'];_,tag,gap=softmax(raw['scores'])
            assert tag==raw['tag'] and abs(gap-raw['gap'])<1e-7
            z['direct']=ACTION[tag];z['bare']='ASK' if tag=='T' and gap<.10 else ACTION[tag]
            z['cost']['bare']=z['cost']['direct']=[raw['tokens'],1]
            z['gap']=gap
            for mode in ('verify','isolate'):
                d=record_replay(row,p,mode)
                if k=='x2':assert p[mode]==d
                z[mode]=d['action'];z['cost'][mode]=[d['tokens'],d['calls']]
            if k=='x2':
                z['me']=ACTION[marks[uid]]
                jobs.append(dict(id=uid,q=row['bare'],scores=raw['scores']))
        out.append(z)
    if k=='x2':
        ordered=queue(jobs,len(jobs))
        random_order=sorted(ordered,key=lambda x:hashlib.sha256(('memory-review-v1/'+x['id']).encode()).digest())
        risk=[t['id'] for t in ordered];rand=[t['id'] for t in random_order]
        budget=len(jobs)//4;task=queue(jobs,budget)
        vote=[dict(id=d['id'],key=d['key'],tag=marks[d['id']]) for d in task]
        both=combine(jobs,task,vote)
        for r,x in zip(out,both,strict=True):
            assert x['id']==r['id']
            r['risk_rank']=risk.index(r['id'])+1;r['random_rank']=rand.index(r['id'])+1
            r['mixed']=ACTION[x['tag']]
            r['random']=r['me'] if r['random_rank']<=budget else r['direct']
            assert r['mixed']==(r['me'] if r['risk_rank']<=budget else r['direct'])
    return out
def summarize(rows,arm):
    z=[{**v,'tokens':v['cost'].get(arm,v['cost'].get('direct',[0,0]))[0],'calls':v['cost'].get(arm,v['cost'].get('direct',[0,0]))[1]} for v in rows]
    d=score(z,arm)
    if arm=='me':d['tokens']=d['calls']=None
    d['veto_ceiling']=d['ok']+sum(x[arm]=='WRITE' and x['gold']=='ASK' for x in z)
    return d
def set_report(rows):
    keys=['base','static','guard']
    if 'direct' in rows[0]:keys+=['verify','isolate','bare','direct']
    if 'me' in rows[0]:keys+=['me','mixed','random']
    total={k:summarize(rows,k) for k in keys}
    def splits(group):
        return {part:{key:summarize([r for r in rows if r[group]==part],key) for key in keys} for part in sorted({r[group] for r in rows})}
    compare={k:paired(rows,'base',k) for k in keys if k not in ('base','me','mixed','random','bare','direct')}
    return dict(totals=total,comparisons=compare,passed=qualify(rows),by_kind=splits('kind'),by_lang=splits('lang'),rows=rows)
def main(root=ROOT):
    allsets={}
    for k in ('natural','x','x2'):
        z=verify(k,root);r=set_report(z);allsets[k]=r
        print(k,[(arm,d['ok'],d['good'],d['bad'],d['miss'],d['tokens']) for arm,d in r['totals'].items()],flush=True)
        print(k,r['comparisons']['guard'])
    x2=allsets['x2']['rows'];n=len(x2);budget=n//4
    rng=random.Random(61215);base=sum(r['direct']==r['gold'] for r in x2)
    gain=[int(r['me']==r['gold'])-int(r['direct']==r['gold']) for r in x2]
    vals=sorted(base+sum(rng.sample(gain,budget)) for _ in range(10000))
    analysis=dict(budget=budget,oracle_union=sum(x['gold'] in (x['direct'],x['me']) for x in x2),
       risk_gain=paired(x2,'direct','mixed'),random_average=round(statistics.mean(vals),2),random_interval=[vals[249],vals[9749]],
       agree=sum(x['direct']==x['me'] for x in x2),both_wrong=sum(x['gold'] not in (x['direct'],x['me']) for x in x2),
       me_wrong_ask=sum(x['me']=='ASK' and x['gold']!='ASK' for x in x2),
       mixed_won=sum(x['mixed']==x['gold'] and x['direct']!=x['gold'] for x in x2),
       mixed_lost=sum(x['mixed']!=x['gold'] and x['direct']==x['gold'] for x in x2))
    print(analysis,flush=True)
    stable(root/'write_results.json',dict(sets=allsets,review=analysis))
if __name__=='__main__':main()
