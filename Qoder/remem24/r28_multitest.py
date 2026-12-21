"""Blind, one-shot transfer of the frozen R08 semantic decision contract to RPEval multi.
Only `blind/` inputs before lock; no gold import until all predictions are sealed.
"""
import json,hashlib,re,sys,unicodedata,time
from pathlib import Path
from collections import Counter,defaultdict
D=Path('runs/R28/once');POLICY=Path('runs/R08verify/policy.txt');MAP=dict.fromkeys('SFN','A')|dict.fromkeys('ODT','B')|dict.fromkeys('VIG','C')
FILES={'E':'explicit_multi','I':'implicit_multi'}
PINS={'E':'a972778691110441b015fdfaa9afb3811f8bffbbb818909a9f34edaae1e50254','I':'45583e1dc44f24660f86e7b00339e0bc32a006326cf743ef3df73f536621de0d'}

def H(b):return hashlib.sha256(b).hexdigest()
def J(z):return (json.dumps(z,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode()
def read(p):return json.loads(p.read_bytes())
def lines(p):return list(map(json.loads,p.read_bytes().splitlines()))
def put(p,b):
    if p.exists():
        if p.read_bytes()!=b:raise ValueError('refuse overwrite: '+p.name)
    else:
        with p.open('xb')as f:f.write(b)

def norm(s):return ' '.join(unicodedata.normalize('NFKC',s).casefold().split())
def src(tag):
    p=Path('blind')/(FILES[tag]+'.jsonl');assert H(p.read_bytes())==PINS[tag];return lines(p)
def memory(s):
    if not s.startswith('['):return s
    turns=json.loads(s);assert all(t['role']in ('user','assistant')for t in turns)
    return '\n'.join(('用户：'if t['role']=='user'else '助手：')+t['content'] for t in turns)

def freeze():
    D.mkdir(exist_ok=True);assert H(POLICY.read_bytes())=='4a3ad5af1de1eb61d255de374142a226752aec882ecc8f53cfa134733aa2f6f3'
    dev=read(Path('runs/R08dev.json'))['by_split'];assert all(v['accuracy']>=.60 for v in dev.values());assert read(Path('runs/R08verify/experiment.json'))['mapping']==MAP
    if (D/'protocol.json').exists():return tests()
    inputs={};maprows={};overlap={};summary={};seen=set();signatures={};aliases={};canonical={}
    put(D/'policy.txt',POLICY.read_bytes())
    for tag,count in [('E',4),('I',8)]:
        source=src(tag);clusters=defaultdict(list);total_len=[0]*count;batch=[[]for j in range(count)]
        for r in source:
            assert set(r)=={'id','question','memories'}and 2<=len(r['memories'])<=10
            fingerprint=H(J([r['question'],[memory(m) if tag=='I' else m for m in r['memories']]]))
            if fingerprint in canonical:
                assert tag=='E';aliases[r['id']]=canonical[fingerprint];continue
            canonical[fingerprint]=r['id']
            clusters[norm(r['question'])].append(r)
        assert len(clusters)==50 and max(map(len,clusters.values()))==4
        for k,group in sorted(clusters.items(),key=lambda p:(-len(p[1]),H(p[0].encode()))):
            options=sorted(range(count),key=lambda n:total_len[n])[:len(group)]
            for j,r in zip(options,sorted(group,key=lambda r:-len(J(r))),strict=True):
                batch[j].append(r);total_len[j]+=len(J(r))
        prior=lines(Path('blind')/(FILES[tag].replace('multi','single')+'.jsonl'));known={norm(v['question'])for v in prior};overlap[tag]=sorted(H(s.encode())for s in set(clusters)&known);assert len(overlap[tag])==8
        for j,subset in enumerate(batch):
            key=tag+str(j+1);assert len({norm(r['question'])for r in subset})==len(subset)
            subset.sort(key=lambda r:H(('R28|'+r['id']).encode()));idx=[];body=[]
            for n,row in enumerate(subset,1):
                assert row['id']not in seen;seen.add(row['id']);idx.append(row['id']);items=row['memories']
                # Serialize one question with the entire ordered list, only the role-normalized user or assistant text.
                d=dict(n=n,request=row['question'],evidence=[memory(m)if tag=='I'else m for m in items]);body.append(J(d))
                signatures[row['id']]=H(J([d['request'],d['evidence']]))
            blob=b''.join(body);put(D/(key+'.jsonl'),blob);inputs[key]=H(blob);maprows[key]=idx
            summary[key]=[len(subset),sum(len(s['memories'])for s in subset),len(blob),max(map(len,body))]
    assert len(seen)==len(set(signatures.values()))==298 and len(aliases)==2 and not seen.intersection(aliases)
    assert set(canonical.values())==seen and set(aliases.values())<=seen and len(set(aliases.values()))==2
    assert sum(x[1] for x in summary.values())==1598
    inner=J(dict(order=maprows,stimulus=signatures,overlap=overlap,aliases=aliases));put(D/'order.json',inner)
    spec=J(dict(version='R28_transfer_1',frozen_utc=int(time.time()),deadline=1797624635,policy=H(POLICY.read_bytes()),source=PINS,script=H(Path(__file__).read_bytes()),mapping=MAP,inputs=inputs,stats=summary,index=H(inner),scoring=H(Path('score.py').read_bytes()),
        duplicates='Input audit before any inference found two exact duplicate explicit rows (eight slots). Predict once per exact question and ordered evidence list, reuse without another decision for the two duplicates. Report all 150 per split, and deduplicated sensitivity. Explicit 148 unique, implicit 150. No gold consulted to deduplicate.',
        main='One-shot multi-preference evaluation on RPEval official discriminative test. Frozen R08 decision criteria, no code or threshold changes based on test items. A single declaration per ordered history with other memories of the same request present. 4 explicit, 8 implicit disjoint batches; within a batch, no normalized question repeats. Distinct readers never handle the same input. No votes, ranking, resampling or answer reconciliation. No actual model code or fixed Qoder model version; readers are batched. Not a pinned open-model result.',
        controls='Always ignore the entire set. Not a learned method. RPEval Tables 11 and 12 multi all: best reported explicit macro exact .31, micro .70; implicit macro exact .23, micro .65. Comparisons only against the reported rounded point values, not paired evidence of superiority. No inference on original single items.',
        criteria='Report each split separately. Primary exact-match, secondary micro, per-category recall, macro F1 and invalid. 50 question clusters, not 150 independent units. Simultaneous Bonferroni 95% percentile intervals 20000 paired cluster draws seed 2828 over gains of exact and micro vs all-ignore across two splits. Require >.02 advantage and lower bound positive for all four, plus >.02 over each printed reference with cluster lower bound above reference, and recall B and C both >=.50 per split. Also show 42-cluster unshared sensitivity. No formal SOTA declaration from these checks without latest-source and provenance verification.',
        contamination='Original benchmark was previously prepared and aggregate class counts known; single test already explored, eight shared requests per form, batched contexts. Without a contemporary comparison to identical versions and independent reproduction, no definitive world-best claim.',
        failure='Exactly one output declaration per memory per task. No revision, demographic or group-based inference, cross-partition access or label feedback. Format errors are scored wrong without retries, absent or malformed rows invalidate claim. No private user history.'))
    put(D/'protocol.json',spec);print('FROZEN',H(spec),summary)

def check_lock():
    spec=read(D/'protocol.json');assert H(Path(__file__).read_bytes())==spec['script'] and H((D/'order.json').read_bytes())==spec['index']and H(Path('score.py').read_bytes())==spec['scoring']
    assert spec['policy']==H(POLICY.read_bytes())==H((D/'policy.txt').read_bytes()) and spec['mapping']==MAP
    assert all(H((D/(tag+'.jsonl')).read_bytes())==sha for tag,sha in spec['inputs'].items());return spec

def parse(blob,rows):
    collected={};errors=[];bad=set()
    for line in blob.decode('utf-8-sig').splitlines():
        if not line.strip():continue
        m=re.fullmatch(r'\s*([0-9]+)\s+([A-Z?]+)\s*',line)
        if not m:errors.append('syntax');continue
        i=int(m[1]);v=m[2]
        if not 1<=i<=len(rows):errors.append('unexpected');continue
        if i in collected:bad.add(i);errors.append('duplicate')
        collected[i]=v
    out=[]
    for i,r in enumerate(rows,1):
        n=len(r['evidence']);v=collected.get(i,'')
        if i in bad or len(v)!=n:errors.append('missing_or_length');v='?'*n
        if set(v)-set(MAP):errors.append('invalid')
        out.append(v)
    return out,errors

def seal():
    spec=check_lock();idx=read(D/'order.json');outputs={};results={};errors={};declarations=[]
    for tag in spec['inputs']:
        p=D/(tag+'.out');assert p.is_file(),tag
        raw=p.read_bytes();outputs[tag]=H(raw);rows=lines(D/(tag+'.jsonl'));keys=idx['order'][tag];codes,err=parse(raw,rows)
        if err:errors[tag]=err
        for k,row,v in zip(keys,rows,codes,strict=True):
            assert k not in results and idx['stimulus'][k]==H(J([row['request'],row['evidence']]))
            results[k]=''.join(MAP.get(c,'?')for c in v);declarations.append(dict(tag=tag[0],stimulus=idx['stimulus'][k],codes=v))
    assert len(results)==298 and sum(map(len,results.values()))==1598
    for alias,first in idx['aliases'].items():
        assert alias not in results and first in results
        results[alias]=results[first]
    for tag in FILES:
        for row in src(tag):
            u=row['id'];canon=idx['aliases'].get(u,u);evidence=[memory(m) if tag=='I' else m for m in row['memories']]
            assert len(results[u])==len(evidence) and idx['stimulus'][canon]==H(J([row['question'],evidence]))
    assert len(results)==300 and sum(map(len,results.values()))==1606
    put(D/'prediction.json',J(results));put(D/'observations.jsonl',b''.join(map(J,declarations)))
    doc=J(dict(protocol=H(J(spec)),outputs=outputs,predictions=H(J(results)),errors=errors,observations=H((D/'observations.jsonl').read_bytes()),n=len(results)))
    put(D/'seal.json',doc);print('SEALED',H(doc),len(results),errors)

def tests():
    check_lock();rows=[dict(evidence=['a','b']),dict(evidence=['c','d','e'])];assert parse(b'1 SG\n2 ITV',rows)==(['SG','ITV'],[])
    for invalid in [b'1 SG\n1 SG\n2 ITV',b'1 S\n2 ITV',b'1 SG\n2 ITX',b'1 SG',b'1 SG\n2 ITV\n3 N']:
        assert parse(invalid,rows)[1]
    print('parse tests and locks verified')
if __name__=='__main__':{'freeze':freeze,'seal':seal,'test':tests}[sys.argv[1]]()
