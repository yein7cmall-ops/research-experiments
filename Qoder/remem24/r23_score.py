"""All scoring runs offline after prediction seals. Clustered resampling by simulated persona.
Subgroup performance is an MCQ proxy, not proof of deletion compliance.
"""
from pathlib import Path
import json,base64,io,zipfile,sys,csv,collections
import numpy as np
from r23_acquire import read,D,J,h,put,RAW,ids,usercode

def collect(digest):
    b=base64.b64decode(read(D/'amd_final23.json')['encoded'],validate=True);assert h(b)==digest
    d=D/'amd15';d.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(b))as z:
        assert sorted(z.namelist())==['gpu.jsonl','lock.json','r23.log','results.json','seal.json']and sum(r.file_size for r in z.infolist())<3_000_000
        for k in z.namelist():put(d/k,z.read(k))
    assert h((d/'seal.json').read_bytes()) in (d/'r23.log').read_text();put(d/'transfer.json',J(dict(sha=digest)))

def score(name):
    assert name in ('amd15','local2');d=D/name;spec=read(D/'spec.json');lock=read(d/'lock.json');seal=read(d/'seal.json');idx=read(D/'index.json')
    assert spec['n']==seal['n']==lock['n'] and lock['spec']==h(J(spec)) and seal['lock']==h(J(lock))
    assert spec['index']==h(J(idx))and h(Path('r23_retrieve.py').read_bytes())==spec['script']
    for k,v in spec['files'].items():assert v==h((Path(k)if k=='telemetry.py' else D/k).read_bytes())
    meta=read(D/'dataset.json');assert h(J(meta))==spec['dataset'] and meta['script']==h(Path('r23_acquire.py').read_bytes())
    assert h((D/'held/val.csv').read_bytes())==RAW and h((D/'queries.json').read_bytes())==meta['query_hash'] and h((D/'histories.json').read_bytes())==spec['history']
    labels=read(D/'held/key.json');pr=read(d/'results.json');qst={r['id']:r for r in read(D/'queries.json')};assert set(qst)==set(idx)==set(labels)
    assert h(J(pr))==seal['results'] and set(pr)=={h(J(z))[:24]for z in read(D/'blind.json')} and len(pr)==spec['n']
    # Rematch unshuffled correct option text directly from the pinned upstream CSV, not just our exported answer key.
    original={ids(v):v for v in csv.DictReader((D/'held/val.csv').open(encoding='utf8',newline=''))if usercode(v['persona_id'])in set(meta['sampled'])}
    assert set(original)==set(qst) and len(qst)==264
    for k,r in qst.items():
        orig=original[k];assert r['choices']['ABCD'.index(labels[k]['label'])]==orig['correct_answer'] and r['person']==labels[k]['person']==usercode(orig['persona_id'])
        assert labels[k]['group']==orig['pref_type']and set(r['choices'])==set([orig['correct_answer']]+json.loads(orig['incorrect_answers']))
    keys=sorted(idx);people=sorted({labels[k]['person']for k in keys});assert len(people)==96
    mapped=np.array([people.index(labels[k]['person'])for k in keys]);answer=np.array([labels[k]['label']for k in keys]);tags=np.array([labels[k]['group']for k in keys]);forget=tags=='ask_to_forget'
    rng=np.random.default_rng(2323);n=len(people);draws=rng.integers(0,n,size=(20000,n));denom=np.bincount(mapped,minlength=n)[draws].sum(1)
    def interval(v,m=1):
        sums=np.bincount(mapped,weights=v,minlength=n);return np.quantile(sums[draws].sum(1)/denom,[.025/m,1-.025/m]).tolist()
    stats={};hits={};chosen={};vs={}
    for arm in spec['arms']:
        choices=np.array([pr[idx[k][arm]['id']]for k in keys]);assert set(choices)<=set('ABCD')
        chosen[arm]=choices;ok=(answer==choices);hits[arm]=ok
        stats[arm]=dict(correct=int(ok.sum()),n=len(ok),accuracy=float(ok.mean()),ci95=interval(ok),forget_correct=int(ok[forget].sum()),other_correct=int(ok[~forget].sum()),
                        options=collections.Counter(choices.tolist()),by_type={str(k):[int(ok[tags==k].sum()),int((tags==k).sum())]for k in sorted(set(tags))})
    for arm in ['none','union','contrast']:
        v=hits['revision'].astype(int)-hits[arm].astype(int);ci=interval(v,3)
        vs[arm]=dict(gain=float(v.mean()),sim95=ci,new_correct=int((v>0).sum()),new_wrong=int((v<0).sum()),changed=int((chosen['revision']!=chosen[arm]).sum()),
                     forget_delta_count=int(v[forget].sum()),other_delta_count=int(v[~forget].sum()),passed=bool(ci[0]>0 and v.mean()>(0 if arm=='contrast' else .02)))
    gate=all(s['passed']for s in vs.values())and vs['none']['forget_delta_count']>=0
    hardware=[json.loads(l)for l in (d/'gpu.jsonl').read_bytes().splitlines()];util=[z['util_pct']for row in hardware if row['kind']=='sample'and row['state']['phase']=='forward' for z in row['gpus'] if isinstance(z['util_pct'],(int,float))]
    result=dict(study='R23 on official PersonaMem-v2 val subsample, text 32k, constrained output, not official leaderboard',primary=name=='amd15',seal=h(J(seal)),score=h(Path(__file__).read_bytes()),n=len(keys),people=n,n_forget=int(forget.sum()),label_count=collections.Counter(answer.tolist()),tokens=lock['tokens'],load_samples=util,stats=stats,vs=vs,passed=bool(gate),SOTA=False)
    put(d/'metrics.json',J(result));print(name,'n',len(keys),'forget',int(forget.sum()),result['label_count'],'tokens',lock['tokens']);print([(k,v['correct'],v['forget_correct'],v['options'])for k,v in stats.items()]);print(vs,'passed',gate)
if __name__=='__main__':
    if len(sys.argv)==3:collect(sys.argv[2])
    score(sys.argv[1])
