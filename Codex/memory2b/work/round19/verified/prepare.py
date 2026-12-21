"""Prepare an anonymised audit set from the frozen round-18 features, without changing the old results."""
from pathlib import Path
import hashlib,unicodedata,json,sys,re,gzip,collections
here=Path(__file__).resolve().parent
src=here.parent/'round18'
sys.path.insert(0,str(src))
from extract import DATA_HASH,load,sha,emit,stable,get
from recall import clean
from dense import digest
def h(s):return hashlib.sha256(s.encode('utf8')).hexdigest()
def norm(s):return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',s).casefold()).strip()
def main():
    path=src/'longmemeval_s_cleaned.part';assert sha(path)==DATA_HASH
    features={};scores={};phase={}
    manifest=get(src/'retrieval_manifest.json');dense_manifest=get(src/'dense_manifest.json')
    for key in ('propose','select','test'):
        p=src/(key+'.json.gz');f=src/(key+'_dense.json.gz')
        assert hashlib.sha256(gzip.decompress(p.read_bytes())).hexdigest()==manifest['checks'][key]
        assert hashlib.sha256(gzip.decompress(f.read_bytes())).hexdigest()==dense_manifest['folds'][key]
        scores.update(load(f))
        for x in load(p):features[x['id']]=x
    answer=[];reuse=[]
    for x in get(path):
        uid=x['question_id']
        if uid.endswith('_abs'):continue
        d=features[uid]
        sessions=[clean(s) for s in x['haystack_sessions']]
        ix=sorted(range(len(sessions)),key=lambda i:digest(sessions[i]))
        assert d['age']==ix
        assert [i for i,j in enumerate(ix) if x['haystack_session_ids'][j] in x['answer_session_ids']]==d['gold']
        full=[];uonly=[]
        for j in ix:
            s=sessions[j]
            full.append(h(json.dumps([(r,norm(t)) for r,t in s],ensure_ascii=False)))
            uonly.append(h(json.dumps([norm(t) for r,t in s if r=='user' and t.strip()],ensure_ascii=False)))
        out=dict(d,dense=scores[uid],qhash=h(norm(x['question'])),full=full,user=uonly)
        answer.append(out)
    assert len(answer)==470==len({r['id'] for r in answer})
    data=emit(here/'features.json.gz',answer)
    print('features',data,len(answer),collections.Counter(x['kind'] for x in answer),flush=True)
    for k in ['learn.py','recall.py','extract.py','report_recall.py','dense_fit.py']:
        p=src/k;t=here/k
        if not t.exists():t.write_bytes(p.read_bytes())
        assert sha(p)==sha(t)
    for n in ['v2_results.json','reask_results.json','write_results.json','recall_results.json','overlap.json','dense_results.json']:
        obj=get(src/n)
        if n=='v2_results.json':save=dict(rows=obj['rows'],totals=obj['totals'])
        elif n=='reask_results.json':save=dict(runs=obj['runs'],held=obj['held'])
        elif n=='write_results.json':save={key:item['totals'] for key,item in obj['sets'].items()}
        elif n=='recall_results.json':save=dict(sets=obj['sets'],comparisons=obj['comparisons'])
        elif n=='overlap.json':save=dict(unseen=obj['unseen'])
        elif n=='dense_results.json':save=dict(clean=obj['clean'],test=obj['test'])
        stable(here/n,save)
    stable(here/'input_receipt.json',dict(data=data,raw=DATA_HASH,feature_manifest=manifest['checks'],dense_manifest=dense_manifest['folds'],
        originals={n:sha(src/n) for n in ['learn.py','recall.py','extract.py','report_recall.py','dense_fit.py','v2_results.json','reask_results.json','write_results.json','recall_results.json','overlap.json','dense_results.json']}))
if __name__=='__main__':main()
