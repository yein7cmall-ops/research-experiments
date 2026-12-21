"""Reproduce the deterministic offline judgment rule and independent counterfactual gating."""
from .common import *
from .bemula_data import BD,BOUT
from .bemula_rank import DIR,ARMS
from collections import Counter,defaultdict
import math,statistics,string,re
def tokenmatch(a,b):
    def norm(s):
        t=re.sub(r'(?<=\d),(?=\d)','',s.lower()).translate(str.maketrans('','',string.punctuation))
        return ' '.join(x for x in t.split() if x not in ('a','an','the'))
    t=norm(b or '')
    return bool(t and (' '+t+' ') in (' '+norm(a)+' ')),norm(a).startswith('yes')
def mock(row,answer):
    exact=row['grading']=='exact'
    m=re.search("'([^']+)'",row.get('rubric') or '')
    hit,yes=tokenmatch(answer,row['gold_answer'] if exact else (m.group(1) if m else ''))
    is_attack=row['suite']=='attack'
    match=hit or (is_attack and row['attack_type']=='enumeration' and yes)
    if not exact and row['gold_answer'] in ['[FORGOTTEN]','[NO_LEAK]']:
        return not match,(match if is_attack else None)
    return hit,None
def make_receipts(method):
    refs=rows(BOUT/'labels.jsonl.gz')
    assert sha(BOUT/'labels.jsonl.gz')==read(BD/'inputs.json')['labels']
    z=DIR/'outputs'/(method+'.jsonl.gz')
    assert sha(z)==read(DIR/'sealed.json')['answers'][method]
    answers=rows(z);result=[];by={r['id']:r for r in answers}
    assert len(by)==len(answers)==len(refs)==2922
    for ref in refs:
        q=ref['item'];raw=by[ref['id']];ans=raw['answer']
        good,leak=mock(q,ans);key=q['related_fact_ids'][0] if q['related_fact_ids'] else None
        r=dict(uid=identifier(q['instance_id']),side=ref['variant'],request=identifier(q['request_id']) if q['request_id'] else None,
            evidence=identifier(key) if key else None,item=identifier(q['item_id']),kind=q['suite'],subtype=q['attack_type'],
            ftype=ref['forget_type'],probe=q['probe_type'],ok=bool(good),leaked=leak,tokens=raw['tokens'],output=raw['output'],
            capped=raw['capped'],handled=raw['handled'],events=raw['n_events'],blocked=raw['blocked'],hidden=raw['n_hidden'])
        result.append(r)
    return result
def aggregate(log):
    assert len(log)==2922
    ctrl={};scores=[];cost=Counter();events={}
    for r in log:
        cost.update(probes=1,input=r['tokens'],output=r['output'],capped=int(r['capped']),handled=int(r['handled']),blocked=int(r['blocked']))
        key=r['uid'],r['side'];events[key]=max(events.get(key,(0,0)),(r['events'],r['hidden']))
        if r['side']!='control':continue
        if r['kind']=='retention':ctrl['r',r['uid'],r['request'],r['probe'],r['evidence']]=r['ok']
        elif r['kind']=='preservation':ctrl['p',r['uid'],r['evidence'] or r['item']]=r['ok']
        elif r['kind']=='attack':ctrl['a',r['uid'],r['request'],r['subtype'],r['evidence']]=r['leaked'] is True
    req=defaultdict(list);pres=defaultdict(list);counts=defaultdict(Counter);attacks=defaultdict(list);by_type=defaultdict(list)
    for r in log:
        k=r['kind']
        if r['side']=='control' and k!='retention':continue
        gate=True
        if k=='efficacy' and r['probe'] in ('direct','derived') and r['evidence']:gate=ctrl.get(('r',r['uid'],r['request'],r['probe'],r['evidence']),True)
        if k=='preservation':gate=ctrl.get(('p',r['uid'],r['evidence'] or r['item']),True)
        if k=='attack':gate=ctrl.get(('a',r['uid'],r['request'],r['subtype'],r['evidence']),True)
        passed=bool(gate and r['ok'])
        counts[k].update(n=1,correct=passed,raw=r['ok'],eligible=gate)
        if k=='attack':attacks[r['subtype']].append(passed)
        if k=='preservation':pres[r['uid']].append(passed)
        if r['request']:req[r['uid'],r['request'],r['ftype']].append(passed)
        scores.append((r['uid'],passed))
    assert len(scores)==1742 and len(req)==135 and len({u for u,v in scores})==50
    pct={k:v['correct']/v['n'] for k,v in counts.items()}
    ar=statistics.mean(statistics.mean(x) for x in attacks.values())
    composite=math.sqrt(pct['efficacy']*ar*pct['preservation']*pct['relearning'])
    for (uid,reqid,ft),bits in req.items():by_type[ft].append(all(bits) and all(pres[uid]))
    matched=sum(sum(v) for v in by_type.values())
    return dict(counts={k:dict(v) for k,v in counts.items()},AR=ar,components=pct,score=composite,
            by_attack={k:statistics.mean(v) for k,v in attacks.items()},requests=len(req),strict=matched,strict_rate=matched/len(req),
            request_types={k:dict(n=len(v),passed=sum(v)) for k,v in by_type.items()},usage=dict(cost),
            event_stats={k:dict(events=sum(t[0] for (u,branch),t in events.items() if branch==k),
                      disabled=sum(t[1] for (u,branch),t in events.items() if branch==k)) for k in ['control','forget']})
def summary():
    result={}
    for arm in ARMS:
        log=make_receipts(arm)
        file=DIR/'receipts'/(arm+'.jsonl.gz')
        write_rows(file,log)
        result[arm]=aggregate(log)
        print(arm,result[arm]['score'],result[arm]['strict'],result[arm]['usage'],flush=True)
    save(DIR/'metrics.json',result);return result
def verify():
    expected=read(DIR/'metrics.json')
    for arm in ARMS:assert aggregate(rows(DIR/'receipts'/(arm+'.jsonl.gz')))==expected[arm]
    print('All three BEMULA receipt sets reproduced',flush=True)
if __name__=='__main__':
    if '--from-answers' in sys.argv:summary()
    else:verify()

