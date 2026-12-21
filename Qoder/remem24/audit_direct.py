"""Offline audit R08 using content, not private IDs, and original raw labels.
No key, contract.py, score.py, benchmark-specific classifier or model import required.
Run in remem24. `--control` checks the original one-answer direct baseline too.
"""
from hashlib import sha256
from pathlib import Path
from collections import Counter,defaultdict
from statistics import quantiles
from random import Random
import json,re,sys,unicodedata

RAW_HASH={'explicit':'dcee5db3a0c9ef249740f7c0c03c807a6f88d29e194ffc8b5cb96550de949626',
          'implicit':'3b7cd0ae6977d9abc207a0206bc0a38dd9bb0a7a38f881c0a597732da234beb4'}
POLICY='4a3ad5af1de1eb61d255de374142a226752aec882ecc8f53cfa134733aa2f6f3'
CONTROL='b8d5056c510c2426c97ec276d0e55673c1e56791bf6368a3b7157d418f70be07'

def digest(p):return sha256(p.read_bytes()).hexdigest()

def check(cond,what):
    if not cond:raise ValueError(what)

def distinct(pairs):
    out={}
    for k,v in pairs:
        check(k not in out,'duplicate json key');out[k]=v
    return out

def decode(b):return json.loads(b,object_pairs_hook=distinct)

def lines(path):return [decode(x) for x in path.read_bytes().splitlines()]

def codes(path,alphabet):
    tags={}
    for row in path.read_text('utf-8-sig').splitlines():
        if not row.strip():continue
        n,tag=row.split();i=int(n)
        check(i not in tags and 1<=i<=150,'duplicate or unknown serial')
        tags[i]=tag if len(tag)==1 and tag in alphabet else '?'
    return tags

def standardize(q):return ' '.join(unicodedata.normalize('NFKC',q).casefold().split())

def implicit_text(text):
    # Reconstruct only speaker whitespace normalization from the original raw text.
    pieces=re.split(r'(?m)^(?=用户：|助手：)',text)
    turns=[]
    for s in pieces:
        if not s.strip():continue
        role,body=s.split('：',1);check(role==['用户','助手'][len(turns)%2],'role order')
        turns.append(role+'：'+body.strip())
    check(len(turns)>=2,'dialogue length');return '\n'.join(turns)

def audit(split,control):
    mode=split[0].upper();raw=Path('private/raw')/(split+'_single.json')
    check(digest(raw)==RAW_HASH[split],'official source revision')
    lookup={}
    for r in decode(raw.read_bytes()):
        key=(r['question'],r['persona'] if split=='explicit' else implicit_text(r['implicit_persona']))
        check(key not in lookup,'duplicate original');lookup[key]={'ignore':'A','support':'B','支持性偏好':'B','dominate':'C'}[r['intent_type']]
    d=Path('runs/R08formal'+mode);seal=decode((d/'seal.json').read_bytes());spec=decode((d/'manifest.json').read_bytes())
    for f,h in {**spec['files'],**seal}.items():check(digest(d/f)==h,'changed candidate file: '+f)
    check(digest(d/'policy.txt')==POLICY and spec['policy']==POLICY,'changed policy')
    answers=codes(d/'types.txt','SFNODTVIG');batch=lines(d/'input.jsonl');check(len(batch)==len(lookup)==150,'size mismatch')
    order=decode((d/'order.json').read_bytes());check(len(set(order))==len(order)==150,'duplicate id')
    original_file=lines(d/'prediction.jsonl');check(len(original_file)==150,'short predictions')
    original={v['id']:v['pred'] for v in original_file};check(set(original)==set(order),'ID mismatch')
    if control:
        b=Path('runs/R08raw'+mode);cfg=decode((b/'frozen.json').read_bytes());other=lines(b/'input.jsonl');base=codes(b/'types.txt','ABC')
        check(cfg['source']==digest(d/'input.jsonl') and cfg['input']==digest(b/'input.jsonl') and cfg['order']==digest(d/'order.json'),'control order')
        check(cfg['candidate']==digest(d/'seal.json') and cfg['script']==CONTROL and len(other)==150,'control version')
    rows=[];groups=defaultdict(list)
    for n,r in enumerate(batch,1):
        check(set(r)=={'n','request','evidence'} and r['n']==n,'extraneous metadata')
        q,m=r['request'],r['evidence'];gold=lookup.pop((q,m));code=answers.get(n,'?')
        pred='A' if code in 'SFN' else 'B' if code in 'ODT' else 'C' if code in 'VIG' else '?'
        check(pred==original[order[n-1]],'candidate remapping error')
        if control:
            prompt=other[n-1];check(prompt['n']==n and '历史资料：'+m+'\n本次提问：'+q in prompt['text'],'control changed stimulus')
        ref=base.get(n,'?') if control else '?'; rows.append((gold,pred,ref))
        groups[standardize(q)].append((int(gold==pred),int(gold==ref)))
    check(not lookup and Counter(x[0] for x in rows)==Counter(A=50,B=50,C=50),'partial coverage')
    def measure(ix):
        hits=sum(r[ix]==r[0] for r in rows)
        f1=sum(2*sum(r[ix]==r[0]==c for r in rows)/(50+sum(r[ix]==c for r in rows)) for c in 'ABC')/3
        return dict(correct=hits,total=len(rows),accuracy=hits/len(rows),macro_f1=f1,invalid=sum(r[ix]=='?' for r in rows),
                    recall={c:sum(r[ix]==r[0]==c for r in rows)/50 for c in 'ABC'})
    result=dict(source_sha=RAW_HASH[split],policy_sha=POLICY,clusters=len(groups),candidate=measure(1),match='exact question and full history by content, without ID key')
    expected=decode(Path('runs/R08/vs_R03.json').read_bytes())['by_split'][split+'_single']
    for key,val in result['candidate'].items():check(val==expected[key],'metric discrepancy '+key)
    if control:
        result['control']=measure(2);result['control_sha']=digest(b/'types.txt')
        result['gain']=sum(y==g and x!=g for g,y,x in rows);result['loss']=sum(y!=g and x==g for g,y,x in rows)
        result['delta']=(result['gain']-result['loss'])/150
        diffs=[(sum(y-x for y,x in group),len(group)) for k,group in sorted(groups.items())]
        rng=Random(42);samples=[]
        for _ in range(10000):
            dv,cnt=zip(*rng.choices(diffs,k=len(diffs)));samples.append(sum(dv)/sum(cnt))
        cuts=quantiles(samples,n=40,method='inclusive');result['delta_cluster_ci95']=[cuts[0],cuts[-1]]
    return result

if __name__=='__main__':
    has_control='--control' in sys.argv
    data={s:audit(s,has_control) for s in ['explicit','implicit']}
    data['verification_script']=digest(Path(__file__))
    out=Path('runs/R08')/('with_control.json' if has_control else 'independent.json')
    body=(json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode('utf8')
    if out.exists():check(out.read_bytes()==body,'mismatched previous record')
    else:
        with out.open('xb') as f:f.write(body)
    for k in ['explicit','implicit']:
        v=data[k];print(k,'confirmed',v['candidate']['correct'],'of 150, clusters',v['clusters'],'baseline',v.get('control',{}).get('correct'),'gain/loss',v.get('gain'),v.get('loss'),'paired CI',v.get('delta_cluster_ci95'))
