"""Evaluate rule compilation after the target decisions have been sealed."""
import base64,zipfile,io,sys,math,json
from collections import Counter
import numpy as np
from r19_plan import D,P,read,H,J,Path,entries,parse,uid,save


def decode(digest):
    bb=base64.b64decode(read(D/'amd_final19.json')['encoded'],validate=True);assert H(bb)==digest
    o=D/'out';o.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(bb)) as z:
        assert sorted(z.namelist())==['compiled.json','generate.json','gpu.jsonl','lock.json','meta.json','r19.log','read.json','seal.json','verify.json']
        assert sum(r.file_size for r in z.infolist())<5000000
        for p in z.namelist():save(o/p,z.read(p))
    save(o/'transfer.json',J(dict(sha=digest)))


def score():
    o=D/'out';load=lambda k:read(o/(k+'.json'));spec=read(D/'spec.json');assert load('lock')['spec']==H((D/'spec.json').read_bytes())
    assert spec['prior']==H((P/'amd15/metrics.json').read_bytes()) and spec['worker']==H(Path('r19_rule.py').read_bytes())
    for name,h in load('seal').items():assert h==H((o/(name+'.json')).read_bytes())
    assert H((o/'seal.json').read_bytes()) in (o/'r19.log').read_text(encoding='utf-8')
    raw=load('generate');rules=load('compiled')['rules'];meta=load('meta');verifier=load('verify');native=read(P/'amd15/all_predictions.json')['pointer_raw'];pred=load('read')
    ids=entries(read(P/'blind.json'));assert set(raw)==set(rules)==set(map(uid,ids)) and len(ids)==120
    assert {uid(p):parse(raw[uid(p)])for p in ids}==rules
    status={k:('invalid' if not v else ''.join(verifier[k+str(i)]['code']for i in [0,1]))for k,v in rules.items()};assert status==load('compiled')['status']
    keys=sorted(rules);assert meta['other']=={k:keys[(i+1)%120]for i,k in enumerate(keys)} and meta['addresses']=={q:uid(pair)for pair,cases in ids.items()for q in cases}
    test=[v for v in map(json.loads,(P/'private_index.jsonl').read_bytes().splitlines()) if v['split']=='eval' and v['pol']==0]
    assert len(test)==960 and set(meta['addresses'])==set(r['pointer']for r in test)
    expected=set();details={};mask=np.zeros((40,3),dtype=bool);metrics={};arms={}
    offset=88
    for tag in ['raw','unrelated','rule']:
        hit=np.zeros((40,3,8),dtype='int8');seen=set();invalid=0
        for item in test:
            q=item['pointer'];h=meta['addresses'][q];i=item['mat']-offset;j=item['axis'];cell=int(item['cell'],2)
            assert (i,j,cell) not in seen;seen.add((i,j,cell));assert details.setdefault(h,(i,j))==(i,j)
            mask[i,j]=status[h]=='XY';key=meta['other'][h] if tag=='unrelated'else h
            if tag=='raw':action=native[q]
            elif not rules[key]:action='?';invalid+=1
            else:expected.add(tag+q);action=pred[tag+q]['code'];assert action in ('X','Y')
            hit[i,j,cell]=int(action==item['address'])
        full=hit.all(axis=2);arms[tag]=full.mean(axis=1)
        metrics[tag]=dict(complete=int(full.sum()),rate=float(full.mean()),total_correct=int(hit.sum()),invalid=invalid,by_source=[int(z.sum())for z in np.split(full,4)],
                          full_after_readback=int((full&mask).sum()),full_without_readback=int((full&~mask).sum()),material=arms[tag].tolist())
    assert expected==set(pred) and metrics['raw']['complete']*2==read(P/'amd15/metrics.json')['stats']['pointer_raw']['complete']
    rng=np.random.default_rng(1919);indices=np.hstack([rng.integers(i,i+10,(20000,10))for i in range(0,40,10)])
    vs={}
    for tag in ('raw','unrelated'):
        v=arms['rule']-arms[tag];ci=np.quantile(v[indices].mean(axis=1),[.0125,.9875]);vs[tag]=dict(delta=float(v.mean()),sim95=ci.tolist(),w=int((v>0).sum()),loss=int((v<0).sum()),passes=bool(v.mean()>.02 and ci[0]>0))
    traces=list(map(json.loads,(o/'gpu.jsonl').read_bytes().splitlines()));gpus=[g['util_pct'] for r in traces if r['kind']=='sample' and r['state']['phase']!='load'for g in r['gpus']if isinstance(g['util_pct'],(int,float))]
    passing=metrics['rule']['rate']>=.5 and mask.mean()>=.95 and all(t['passes']for t in vs.values())
    final=dict(write=Counter(status.values()),replay=int(mask.sum()),n_pairs=120,n_cases=960,results=metrics,contrasts=vs,passed=bool(passing),load=gpus,limitations='R18 reused; same model contributes to writing, self-verification and reading. No guarantee for natural conversations. Intervals conditional on fixed control allocation, nearby materials may share distractors.')
    save(o/'metrics.json',J(final));print(Counter(status.values()),'primary paired',[(k,v['complete'],v['total_correct'],v['full_after_readback'],v['full_without_readback']) for k,v in metrics.items()]);print(vs,'pass',passing)
if __name__=='__main__':
    if len(sys.argv)>1:decode(sys.argv[1])
    score()
