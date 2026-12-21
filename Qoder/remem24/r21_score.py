"""Reconstruct correctness from target-cell coordinates after sealing the blind outputs only."""
import io,zipfile,sys,base64
from r21_feedback import D,read,H,J,put,Path,rows,names,key
import numpy as np


def recover(h):
    bb=base64.b64decode(read(D/'amd_final21.json')['encoded'],validate=True);assert H(bb)==h
    d=D/'amd15';d.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(bb)) as z:
        assert sorted(z.namelist())==['gpu.jsonl','lock.json','r21.log','results.json','seal.json'] and sum(p.file_size for p in z.infolist())<2000000
        for f in z.namelist():put(d/f,z.read(f))
    assert H((d/'seal.json').read_bytes()) in (d/'r21.log').read_text();put(d/'transfer.json',J(dict(sha=h)))

def verify(d):
    spec=read(D/'spec.json');seal=read(d/'seal.json');lock=read(d/'lock.json')
    assert lock['spec']==H(J(spec)) and seal['lock']==H(J(lock)) and lock['n']==seal['n']==spec['n']
    assert H((D/'labels_local.jsonl').read_bytes())==spec['index']and H(Path('r21_feedback.py').read_bytes())==spec['builder']
    for f,h in spec['source'].items():assert H(Path(f).read_bytes())==h
    for f,h in spec['files'].items():assert H((D/f if f.endswith('.json')else Path(f)).read_bytes())==h
    pred=read(d/'results.json');inp={key(v):v for v in read(D/'blind.json')}
    assert set(pred)==set(inp) and len(pred)==2880 and set(pred.values())==set('XY') and H(J(pred))==seal['results']
    return inp,pred


def score(name):
    assert name in ('local2','amd15');d=D/name;inp,pred=verify(d);index=rows(D/'labels_local.jsonl')
    arms=('prior','append','lexical','learned');size=(40,3,2,8);hit={k:np.zeros(size,dtype=bool)for k in arms};known=np.zeros(size,dtype=bool);seen=set();exposures={};trials={}
    for r in index:
        i,a,p,b=r['mat'],r['axis'],r['pol'],int(r['cell'],2);at=i,a,p,b;assert at not in seen and names[i//10]==r['author'];seen.add(at)
        expected='XY'[int(r['cell'][a])^p];assert expected==r['y'];known[at]=r['split']=='seen_shape'
        for arm in arms:
            if arm=='lexical':out=r[arm]
            else:
                k=r[arm];addr=pred[k];out=r[arm+'_link']['XY'.index(addr)];mem,query=inp[k].split('\n当前案例：')
                assert len(mem.split('\n· '))==(4 if arm=='append' else 3)
                assert exposures.setdefault((i,b),query)==query
                assert trials.setdefault((i,a,p,arm),mem)==mem
            hit[arm][at]=out==expected
    assert len(seen)==1920 and len(set(exposures.values()))==320 and np.all(known.sum(axis=3)==3)
    assert all((v[:,:,1,:]==v[:,:,0,:]).all()for v in hit.values())
    assert all(np.array_equal(known[i,j,p],known[i,0,0])for i in range(40)for j in range(3)for p in range(2))
    def eval_part(z,mask,n):return z[:,:,0,:][mask[:,:,0,:]].reshape(40,3,n)
    new={k:eval_part(v,~known,5)for k,v in hit.items()};old={k:eval_part(v,known,3)for k,v in hit.items()}
    rng=np.random.default_rng(2121);sample=np.hstack([rng.integers(i,i+10,(20000,10)) for i in range(0,40,10)])
    def ci(v,m=1):return np.quantile(v[sample].mean(1),[.025/m,1-.025/m]).tolist()
    tbl={k:v.all(axis=2)for k,v in new.items()};ratios={s:z.mean(axis=1)for s,z in tbl.items()};stats={};vs={}
    for k in arms:
        stats[k]=dict(complete=int(tbl[k].sum()),cases=int(new[k].sum()),old=int(old[k].sum()),rate=float(ratios[k].mean()),ci95=ci(ratios[k]),author_complete=[int(v.sum())for v in np.split(tbl[k],4)],per_material=ratios[k].tolist())
        if k=='learned':continue
        v=ratios['learned']-ratios[k];interval=ci(v,3)
        vs[k]=dict(delta=float(v.mean()),sim95=interval,w=int((v>0).sum()),l=int((v<0).sum()),rescue=int((new['learned']&~new[k]).sum()),damage=int((~new['learned']&new[k]).sum()),
                   old_rescue=int((old['learned']&~old[k]).sum()),old_damage=int((~old['learned']&old[k]).sum()),wins=int((tbl['learned']&~tbl[k]).sum()),losses=int((~tbl['learned']&tbl[k]).sum()),
                   pass_delta=bool(v.mean()>.02 and interval[0]>0))
        assert vs[k]['rescue']-vs[k]['damage']==int(new['learned'].sum())-int(new[k].sum())
    passes=stats['learned']['complete']>=72 and stats['learned']['old']>=stats['append']['old'] and all(k['pass_delta']for k in vs.values())
    samples=[g['util_pct']for r in rows(d/'gpu.jsonl')if r['kind']=='sample' and r['state']['phase']=='forward' for g in r['gpus']if isinstance(g['util_pct'],(int,float))]
    result=dict(model=name,arms=stats,vs=vs,passed=passes,usage=samples,unit='40 original topics; 120 rules at five novel combinations each. 360 reworded support items. Polarity swaps excluded.',limitation='Three explicitly labeled probes, single-factor world with known menu and repeatable atomic statements. Previously seen material, fresh paraphrases. No multi-factor or public test evidence.',seal=H((d/'seal.json').read_bytes()),score=H(Path(__file__).read_bytes()))
    put(d/'metrics.json',J(result));print(name,'full of 120; new of 600; replay of 360:',[(k,z['complete'],z['cases'],z['old'])for k,z in stats.items()]);print('vs',vs,'pass',passes)
if __name__=='__main__':
    if len(sys.argv)==3:recover(sys.argv[2])
    score(sys.argv[1])
