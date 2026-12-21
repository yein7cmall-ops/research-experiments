"""Apply every counterbalanced rule after observing enough feedback. No held-out label used during classification."""
from r22_ground import *
import base64, zipfile, io, numpy as np
from functools import lru_cache
O=D/'amd15'

def recover(h):
    b=base64.b64decode(read(D/'amd_final22.json')['encoded'],validate=True);assert H(b)==h;O.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        assert sorted(z.namelist())==['gpu.jsonl','lock.json','r22.log','results.json','seal.json']and sum(p.file_size for p in z.infolist())<3000000
        for k in z.namelist():put(O/k,z.read(k))
    assert H((O/'seal.json').read_bytes()) in (O/'r22.log').read_text();put(O/'transfer.json',J(dict(sha=h)))

@lru_cache(None)
def vec(s):return Counter(list(s)+[s[i:i+2]for i in range(len(s)-1)])
@lru_cache(None)
def cosine(s,t):
    a,b=vec(s),vec(t);return sum(a[k]*b[k]for k in a)/math.sqrt(sum(v*v for v in a.values())*sum(v*v for v in b.values()))

def lookup(q,cases):
    # Compare all joint alternatives in a single deterministic lexical lookup. No language model calls or answer aggregation.
    def score(a):return max(sum(cosine(s,t)for s,t in zip(q,p,strict=True)) for p in itertools.permutations(a))
    return np.argmax([score(a)for a in cases]).item(),np.argmax([cosine(''.join(q),''.join(a))for a in cases]).item()

def main():
    pred=read(O/'results.json');spec=read(D/'spec.json');lock=read(O/'lock.json');seal=read(O/'seal.json');local=read(D/'mapping_local.json')
    assert H(J(lock))==seal['lock'] and H(J(pred))==seal['results'] and H(J(spec))==lock['spec'] and H(J(local))==spec['truth']
    for k,h in spec['code'].items():assert H(Path(k).read_bytes())==h
    for k,h in spec['files'].items():assert H((Path(k)if k=='telemetry.py' else D/k).read_bytes())==h
    assert set(pred)=={key(s)for s in read(D/'blind.json')}=={r['id']for r in local} and len(pred)==320
    arms=('model','aligned','cosine');mapped={k:np.full((40,8),-1)for k in arms};dist=Counter()
    for i,(_,_,old,par)in enumerate(fields()):
        dims,base=basis(old);bridge=dict(zip(old,par,strict=True))
        for k,target in enumerate(base):
            q=arrange([bridge[s]for s in target]);u=key(request(dims,q));m=CODES.index(pred[u]);v,w=lookup(q,base);dist[(m^k).bit_count()]+=1
            for arm,out in zip(arms,[m,v,w],strict=True):mapped[arm][i,k]=out
    test=[];support=[];labels=[];cost=Counter()
    for f in groups[2]:
        queried,h,_=trace(f);assert len(h)==1 and f==h[0];cost[len(queried)]+=1
        labels.append(h[0]);test.append([k not in queried for k in range(8)]);support.append([k in queried for k in range(8)])
    test=np.array(test);support=np.array(support);y=np.array(labels);assert y.shape==(30,8)
    stats={};material={};vs={};rng=np.random.default_rng(2222);ix=np.hstack([rng.integers(i,i+10,(20000,10))for i in range(0,40,10)])
    for k,mat in mapped.items():
        assert (mat>=0).all();hit=np.stack([y[:,z]==y for z in mat]);passed=(hit|support[None]).all(2);material[k]=passed.mean(axis=1)
        stats[k]=dict(states=int((mat==np.arange(8)).sum()),full=int(passed.sum()),unasked=int(hit[:,test].sum()),asked=int(hit[:,support].sum()),by_source=[int(block.sum())for block in np.split(passed,4)],mat=material[k].tolist())
    for control in arms[1:]:
        v=material['model']-material[control];ci=np.quantile(v[ix].mean(1),[.0125,.9875]);vs[control]=dict(delta=float(v.mean()),sim95=ci.tolist(),passes=bool(ci[0]>0))
    summary=dict(arms=stats,vs=vs,states=320,rules=1200,unasked=int(test.sum())*40,asked=int(support.sum())*40,probe_cost=cost,how_many_axes_wrong=dist,
        passed=bool(stats['model']['full']>=1080 and all(z['passes']for z in vs.values())),scorer=H(Path(__file__).read_bytes()),limitation='Only 40 repeated topics, 320 language inputs; counterbalanced outcomes are not independent test examples. Structured deterministic no noise setting. No public claim.')
    put(O/'metrics.json',J(summary));print('full/1200, states/320, new/',summary['unasked'],', old/',summary['asked'],[(k,v['full'],v['states'],v['unasked'],v['asked'])for k,v in stats.items()],vs,'gate',summary['passed'],'distance',dist)
if __name__=='__main__':
    if len(sys.argv)>1:recover(sys.argv[1])
    main()
