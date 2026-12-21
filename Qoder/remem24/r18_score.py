"""Offline only. Separate readouts with same numbers of observations and calls. Each prediction is an individual row."""
import json,sys,io,zipfile,base64,math
from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
from r18_plan import D,rows,NAMES
from r18_cache import H,pack,safe,read


def recover(count,sha):
    bb=b''.join(base64.b64decode(read(D/f'amd_res18_{i}.json')['encoded'],validate=True) for i in range(count))
    assert H(bb)==sha;out=D/'amd15';out.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(bb))as z:
        assert sorted(z.namelist())==['direct.npz','gpu.jsonl','lock.json','pointer.npz','r18.log','seal.json'] and sum(p.file_size for p in z.infolist())<32000000
        for k in z.namelist():safe(out/k,z.read(k))
    assert H((out/'seal.json').read_bytes()) in (out/'r18.log').read_text()
    safe(out/'transfer.json',pack({'sha':sha,'parts':count}))


def compute(name):
    assert name in ['amd15','local2'];d=D/name;spec=read(D/'spec.json');lock=read(d/'lock.json');seal=read(d/'seal.json');refs=read(D/'reference.json')
    assert lock['spec']==H((D/'spec.json').read_bytes()) and H((d/'lock.json').read_bytes())==seal['lock'] and lock['n']==spec['n']==seal['n']
    assert lock['model']==('minicpm5_moe' if name=='amd15' else 'llama')
    assert H((D/'private_index.jsonl').read_bytes())==spec['local_hash']
    for k,v in spec['inputs'].items():assert H((D/(k+'.jsonl')).read_bytes())==v
    for k,v in spec['code'].items():assert H(Path(k).read_bytes())==v
    for k,v in spec['files'].items():assert H((Path(k)if k.endswith('.py') else D/k).read_bytes())==v
    train=[r for r in rows(D/'private_index.jsonl') if r['split']=='fit'];assert len(train)==704
    # Only reference labels used to fit. Predictions for every encoded row sealed first.
    texts={H(pack(z))[:24]:z for z in read(D/'blind.json')};pr={};common=None
    for arm in ['direct','pointer']:
        p=d/(arm+'.npz');assert H(p.read_bytes())==seal['exports'][arm]
        with np.load(p,allow_pickle=False) as f:
            ids=f['ids'].tolist();ref=f['columns'].tolist();L=f['logits'];G=f['gram'].astype('float64')
        assert ref==refs[arm] and G.shape==(len(texts),704) and np.isfinite(G).all() and np.isfinite(L).all()
        assert set(ids)==set(texts) and len(ids)==len(texts);index={k:i for i,k in enumerate(ids)}
        if common is not None:assert ids==common[0] and np.array_equal(L,common[1])
        common=ids,L
        labels={r[arm]:(1 if r['address' if arm=='pointer' else 'y']=='Y' else -1)for r in train}
        assert set(ref)==set(labels) and sum(labels.values())==0
        A=G[[index[q]for q in ref]];assert np.max(np.abs(np.diag(A)-1))<1e-4 and np.max(np.abs(A-A.T))<1e-4
        W=np.linalg.solve(A+.25*np.eye(len(A)),[labels[q]for q in ref]);z=G@W
        assert np.isfinite(z).all();pr[arm+'_fit']={k:'XY'[int(v>0)]for k,v in zip(ids,z,strict=True)}
        pr[arm+'_raw']={k:'XY'[j]for k,j in zip(ids,L.argmax(axis=1),strict=True)}
        b=io.BytesIO();np.savez(b,dual=W,ref=np.array(ref));safe(d/(arm+'_alpha.npz'),b.getvalue())
    def grams(s):return Counter(list(s)+[s[i:i+2]for i in range(len(s)-1)])
    def lexical(s):
        prev,q=s.split('\n当前案例：');vals={x.split(' → ')[1]:grams(x.split(' → ')[0]) for x in prev.split('\n· ')[1:]};c=grams(q.split('\n')[0]);assert sorted(vals)==['X','Y']
        f=lambda v:sum(v[k]*c[k] for k in v)/math.sqrt(sum(n*n for n in v.values())*sum(n*n for n in c.values()))
        return 'Y' if f(vals['Y'])>f(vals['X']) else 'X'
    pr['pointer_lex']={k:lexical(s) for k,s in texts.items()};safe(d/'all_predictions.json',pack(pr))
    test=[r for r in rows(D/'private_index.jsonl') if r['split']=='eval'];assert len(test)==1920 and not {z[a]for z in test for a in ['pointer','direct']}&set(sum(refs.values(),[]))
    rng=np.random.default_rng(1818);ix=np.hstack([rng.integers(i,i+10,(20000,10))for i in range(0,40,10)])
    def ci(v,k=1):return np.quantile(v[ix].mean(1),[.025/k,1-.025/k]).tolist()
    results={};tables={};comparisons={}
    for name_arm,answer in pr.items():
        ref=name_arm.split('_')[0];correct=np.zeros((40,3,2,8),dtype='int64');out=correct.copy();seen=set()
        for r in test:
            i=r['mat']-88;j=r['axis'];p=r['pol'];k=int(r['cell'],2);key=(i,j,p,k);assert key not in seen;seen.add(key)
            assert r['source']==NAMES[i//10] and r['y']=='XY'[int(r['cell'][j])^p] and r['code']['XY'.index(r['address'])]==r['y']
            code=answer[r[ref]];pred=r['code']['XY'.index(code)] if ref=='pointer' else code
            correct[key]=int(pred==r['y']);out[key]=int(pred=='Y')
        assert len(seen)==correct.size
        passed=correct.all(axis=3);mat=passed.mean(axis=(1,2));tables[name_arm]=mat
        flips=int((out[:,:,0]!=out[:,:,1]).sum());both=int((correct[:,:,0]*correct[:,:,1]).sum())
        if ref=='pointer':assert flips==960 and (correct[:,:,0]==correct[:,:,1]).all()
        results[name_arm]=dict(complete=int(passed.sum()),rate=float(mat.mean()),ci95=ci(mat),decisions=int(correct.sum()),flips=flips,both=both,material=mat.tolist(),sources=[float(s.mean()) for s in np.split(mat,4)],constant=int((np.ptp(out,axis=3)==0).sum()))
    for base in ['direct_raw','pointer_raw','direct_fit']:
        v=tables['pointer_fit']-tables[base];interval=ci(v,3)
        comparisons[base]=dict(gain=float(v.mean()),sim95=interval,w=int((v>0).sum()),l=int((v<0).sum()),tie=int((v==0).sum()),passed=bool(v.mean()>.02 and interval[0]>0))
    tr=rows(d/'gpu.jsonl');ut=[g['util_pct'] for x in tr if x['kind']=='sample' and x['state']['done']>0 for g in x['gpus']if isinstance(g['util_pct'],(float,int))]
    rec=dict(primary=name=='amd15',spec=lock['spec'],seal=H((d/'seal.json').read_bytes()),predict=H((d/'all_predictions.json').read_bytes()),scorer=H(Path(__file__).read_bytes()),n=lock['n'],tokens=lock['tokens'],gpu_samples=ut,stats=results,contrasts=comparisons,
             gate=bool(results['pointer_fit']['rate']>=.5 and all(v['passed']for v in comparisons.values())),n_tables=240,paired_rules=120,materials=40,actions=1920,swaps=960,public_claim=False)
    safe(d/'metrics.json',pack(rec));print(name,[(s,z['complete'],z['decisions'],z['flips'],z['both'],z['constant'])for s,z in results.items()],comparisons,rec['gate'])
if __name__=='__main__':
    if sys.argv[1]=='recover':recover(int(sys.argv[2]),sys.argv[3]);compute('amd15')
    else:compute(sys.argv[1])
