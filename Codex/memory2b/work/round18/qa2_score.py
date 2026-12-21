"""Cheap reproducible proxies. The official LME grader uses a different protocol."""
from extract import ROOT,stable,get,sha,DATA_HASH
from collections import Counter
from pathlib import Path
import re,unicodedata as ud,statistics,json,sys,hashlib
DIGITS=dict(zip('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split(),map(str,range(21))))
def tokens(s):
    s=ud.normalize('NFKC',str(s)).lower().replace('’',"'")
    s=re.sub(r'(?<=\d),(?=\d{3}\b)','',s)
    ts=re.findall(r"[\w]+(?:\.\d+)?",s)
    return [DIGITS.get(t,t) for t in ts if t not in ('a','the','an')]
def score(t,p):
    t,p=map(tokens,(t,p))
    both=sum((Counter(t)&Counter(p)).values())
    return dict(exact=int(bool(t) and t==p),f1=round(2*both/max(1,len(t)+len(p)),6),unknown=int(p==['unknown']))
def aggregate(rows,arm):
    z=[r['scores'][arm] for r in rows]
    return dict(n=len(z),exact=sum(x['exact'] for x in z),unknown=sum(x['unknown'] for x in z),
            f1=round(statistics.mean(x['f1'] for x in z),6),prompt=sum(x['input'] for x in z),out=sum(x['output'] for x in z),
            capped=sum(x['capped'] for x in z))
def main(src,dest=ROOT):
    assert sha(src)==DATA_HASH
    db={q['question_id']:q for q in json.loads(Path(src).read_text('utf8'))}
    results=get(dest/'qa2_raw.json');items=[]
    first=get(dest/'qa_raw.json')
    assert sha(dest/'qa_lock.json')==first['lock'] and results['lock']==sha(dest/'qa2_lock.json')
    for k,w in results['rows'].items():
        w={**first['rows'][k],**w};q=db[k];kind=q['question_type'];absent=k.endswith('_abs')
        short=not absent and kind!='single-session-preference' and 1<=len(tokens(q['answer']))<=8
        scores={}
        for arm,z in w.items():
            s=score(q['answer'],z['text'])
            if absent:s['exact']=s['unknown'];s['f1']=float(s['unknown'])
            scores[arm]=dict(**s,input=z['input'],output=z['output'],capped=z['capped'],sha256=hashlib.sha256(z['text'].encode()).hexdigest())
        items.append(dict(id=k,kind=kind,absent=absent,short=short,scores=scores))
    assert len(items)==380 and sum(x['absent'] for x in items)==30
    easy=[x for x in items if not x['absent']]
    def group(rows):return {arm:aggregate(rows,arm) for arm in ['empty','base','selected','oracle','hybrid','focused']}
    def change(rows,arm='focused',previous='selected'):
        import random
        ds=[x['scores'][arm]['exact']-x['scores'][previous]['exact'] for x in rows]
        rng=random.Random(20261215);n=len(rows)
        diff=sorted(sum(rng.choices(ds,k=n))*100/n for i in range(10000))
        return dict(won=ds.count(1),lost=ds.count(-1),interval=[round(diff[249],2),round(diff[9749],2)])
    short=[x for x in easy if x['short']]
    out=dict(all=group(easy),short=group(short),absent=group([x for x in items if x['absent']]),by_kind={key:group([x for x in easy if x['kind']==key]) for key in sorted({x['kind'] for x in easy})},
             delta=change(easy),hybrid_delta=change(easy,'hybrid'),window_delta=change(easy,'focused','hybrid'),short_delta=change(short),rows=items,raw_hash=sha(dest/'qa2_raw.json'),plan=results['lock'])
    stable(dest/'qa2_results.json',out)
    print({k:v for k,v in out.items() if k not in ('by_kind','rows')})
if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]) if len(sys.argv)>2 else ROOT)
