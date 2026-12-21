"""Portable RPEval Single.ALL verifier, Python 3.10+, no dependencies.
Usage: python -I -S recheck_public.py --download
   or: python -I -S recheck_public.py DIRECTORY_WITH_explicit_single.json_AND_implicit_single.json
Only --download reads the network, from pinned public sources. Nothing is uploaded.
The companion observations.jsonl has content digests and frozen decisions, not gold.
The verifier reproduces scoring, not the Qoder inference engine or random seeds.
"""
from __future__ import annotations
import argparse,collections,hashlib,json,random,re,statistics,unicodedata
from http.client import HTTPSConnection
from pathlib import Path

ROOT=Path(__file__).resolve().parent
PINS={'explicit':'dcee5db3a0c9ef249740f7c0c03c807a6f88d29e194ffc8b5cb96550de949626',
      'implicit':'3b7cd0ae6977d9abc207a0206bc0a38dd9bb0a7a38f881c0a597732da234beb4'}
MAP={'S':'A','F':'A','N':'A','O':'B','D':'B','T':'B','V':'C','I':'C','G':'C'}
LABEL={'ignore':'A','support':'B','支持性偏好':'B','dominate':'C'}


def verify(b,msg):
    if not b:raise ValueError(msg)


def raw(mode,path):
    if path is not None:v=(path/(mode+'_single.json')).read_bytes()
    else:
        c=HTTPSConnection('raw.githubusercontent.com',timeout=30)
        try:
            c.request('GET',f'/XueyangFeng/RPEval/main/benchmark_dataset/{mode}_preference/single_testset.json');r=c.getresponse()
            verify(r.status==200,'public source HTTP '+str(r.status));v=r.read(1000000)
        finally:c.close()
    verify(hashlib.sha256(v).hexdigest()==PINS[mode],'source changed; provide the historical version')
    return json.loads(v)


def fingerprint(question,evidence):
    return hashlib.sha256(json.dumps([question,evidence],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def evidence(mode,r):
    if mode=='explicit':return r['persona']
    turns=re.split(r'(?m)^(用户|助手)：',r['implicit_persona']);verify(not turns[0] and len(turns)>=5,'speaker tags')
    return '\n'.join(a+'：'+b.strip() for a,b in zip(turns[1::2],turns[2::2],strict=True))


def quantile(z):
    cuts=statistics.quantiles(z,n=40,method='inclusive');return [cuts[0],cuts[-1]]


def evaluate(mode,obs,source):
    entries=[r for r in obs if r['split']==mode]
    by={r['stimulus']:r for r in entries};verify(len(by)==len(entries)==len(source)==150,'coverage')
    counts=collections.Counter();groups=collections.defaultdict(list);gain=loss=0
    for r in source:
        q=r['question'];o=by.pop(fingerprint(q,evidence(mode,r)));y=LABEL[r['intent_type']]
        a=MAP.get(o['code'],'?');b=o['raw'] if o['raw'] in ('A','B','C') else '?'
        counts[y,a]+=1;gain+=a==y and b!=y;loss+=a!=y and b==y
        name=' '.join(unicodedata.normalize('NFKC',q).casefold().split());groups[name].append((a==y,b==y))
    verify(not by,'extra observations')
    blocks=[(sum(a for a,b in vals),sum(b for a,b in vals),len(vals)) for _,vals in sorted(groups.items())]
    pr,base,n=map(sum,zip(*blocks));rng=random.Random(42);ds=[];acc=[]
    for _ in range(10000):
        k,m,total=map(sum,zip(*rng.choices(blocks,k=len(blocks))));ds.append((k-m)/total);acc.append(k/total)
    recall={};f1=[]
    for c in 'ABC':
        tp=counts[c,c];den=sum(counts[c,b] for b in 'ABC?');verify(den==50,'class size')
        recall[c]=tp/den;f1.append(2*tp/(den+sum(counts[x,c] for x in 'ABC')))
    return dict(questions=n,unique_questions=len(groups),correct=pr,raw_correct=base,accuracy=pr/n,accuracy_ci95=quantile(acc),
                recall=recall,macro_f1=sum(f1)/3,gain=gain,loss=loss,delta=(pr-base)/n,delta_ci95=quantile(ds),invalid=sum(counts[x,'?'] for x in 'ABC'))


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('source',nargs='?',type=Path);ap.add_argument('--download',action='store_true');args=ap.parse_args()
    if args.download==(args.source is not None):ap.error('choose --download OR the directory of pinned originals')
    payload=(ROOT/'observations.jsonl').read_bytes();log=json.loads((ROOT/'experiment.json').read_bytes())
    verify(hashlib.sha256(payload).hexdigest()==log['observations'],'observation hash')
    obs=list(map(json.loads,payload.splitlines()));verify(len(obs)==300,'n')
    ans={mode:evaluate(mode,obs,raw(mode,args.source)) for mode in PINS};print(json.dumps(ans,indent=2))
if __name__=='__main__':main()
