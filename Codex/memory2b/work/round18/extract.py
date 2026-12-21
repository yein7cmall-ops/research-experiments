"""LongMemEval-S representation, independent of selection. Public content is never included in the cache."""
from __future__ import annotations
import sys,time,hashlib,json,collections,statistics,gzip,os
from pathlib import Path
from functools import lru_cache
from recall import clean,matrix,compile_session,NAMES
ROOT=Path(__file__).resolve().parent
DATA_HASH="d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442"
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def stable(p,ob):
    raw=json.dumps(ob,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False).encode()
    if p.exists():assert p.read_bytes()==raw, str(p)+' already frozen'
    else:p.write_bytes(raw)
    return sha(p)
def salt(qid):return hashlib.sha256(('memory-rsi-v1/'+qid).encode()).digest()
def emit(p,rows):
    b=json.dumps(rows,separators=(',',':'),sort_keys=True,ensure_ascii=False,allow_nan=False).encode()
    if p.exists():assert gzip.decompress(p.read_bytes())==b
    else:p.write_bytes(gzip.compress(b,compresslevel=6,mtime=0))
    return hashlib.sha256(b).hexdigest()
def get(p):return json.loads(p.read_text('utf8'))
def load(p):return json.loads(gzip.decompress(p.read_bytes()))
def main(p,out):
    assert sha(p)==DATA_HASH,'partial or unrecognized file'
    arr=json.loads(p.read_text('utf8'))
    ids=[x['question_id'] for x in arr]
    assert len(ids)==len(set(ids))==500
    valid=sorted([x for x in arr if not x['question_id'].endswith('_abs')],key=lambda x:salt(x['question_id']))
    assert len(valid)==470
    out.mkdir(parents=True,exist_ok=True)
    regions=[('propose',valid[:80]),('select',valid[80:120]),('test',valid[120:])]
    enc=lru_cache(maxsize=1400)(compile_session)
    source_meta={};material={};checks={};cost={};index={};known=set()
    for fold,items in regions:
        results=[];lat=[];empty=[];overlaps=[];sup=set();all_hash=set();noled=0;dupes=0;missing=0
        for j,x in enumerate(items):
            ident=x['question_id'];beg=time.perf_counter()
            # strip *all* non-text metadata before scoring, including turn annotations
            ss=[clean(s) for s in x['haystack_sessions']]
            docs=[enc(s) for s in ss]
            order=sorted(range(len(ss)),key=lambda k:docs[k][-1])
            orderdocs=[docs[k] for k in order]
            t0=time.perf_counter()
            a=matrix(x['question'],orderdocs)
            t1=time.perf_counter()
            assert len(a)==len(ss) and all(len(z)==len(NAMES) for z in a)
            # Only the separate scoring layer may access annotations.
            original=x['haystack_session_ids'];assert len(original)==len(ss)
            gold=set(x['answer_session_ids']);assert gold
            dupes+=int(len(set(original))!=len(original))
            missing+=int(not gold.issubset(set(original)))
            rel=[ii for ii,idx in enumerate(order) if original[idx] in gold]
            all_hash.update(doc[-1] for doc in docs)
            sup.update(orderdocs[k][-1] for k in rel)
            if known.intersection(orderdocs[k][-1] for k in rel):noled+=1
            if not any(r[0]>0 for r in a):empty.append(ident)
            lat.append(((t1-beg)*1000,(t1-t0)*1000))
            row=dict(id=ident,fold=fold,kind=x['question_type'],gold=rel,total=len(gold),x=a,
                     age=order,chars=[sum(len(t) for _,t in ss[k]) for k in order])
            if not gold.issubset(set(original)):
                row['absent']=sorted(gold-set(original))
            if len(set(original))!=len(original):
                row['unique']=[original.index(original[k]) for k in order]
            results.append(row)
            if (j+1)%50==0:print(fold,j+1,'/',len(items),enc.cache_info(),flush=True)
        overlaps=dict(shared_docs=len(all_hash&known),shared_gold_docs=len(sup&known),shared_gold_queries=noled)
        source_meta[fold]=dict(n=len(items),docs=len(all_hash),gold_docs=len(sup),duplicate_questions=dupes,
                          absent_questions=missing,no_lexical_match=empty,**overlaps)
        known.update(all_hash)
        cost[fold]=dict(elapsed_ms=round(sum(k[0] for k in lat),2),
                     processing_median_ms=round(statistics.median(k[0] for k in lat),3),
                     rank_features_median_ms=round(statistics.median(k[1] for k in lat),3),
                     rank_features_p95_ms=round(sorted(k[1] for k in lat)[int(.95*len(items))],3))
        checks[fold]=emit(out/(fold+'.json.gz'),results)
        print(fold,'saved',len(results),checks[fold][:12],flush=True)
    stable(out/'retrieval_manifest.json',dict(source=DATA_HASH,code=sha(Path(__file__)),scorer=sha(ROOT/'recall.py'),
               features=NAMES,checks=checks,counts=source_meta,skipped=len(arr)-len(valid)))
    (out/'timing.json').write_text(json.dumps(cost,indent=2),'utf8')
    print(source_meta,cost)
if __name__=='__main__':
    main(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'longmemeval_s_cleaned.json',Path(sys.argv[2]) if len(sys.argv)>2 else ROOT)
