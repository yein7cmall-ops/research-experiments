"""Independent blind evaluation including mandatory erasure and location controls."""
import io,sys,base64,zipfile,math
from collections import Counter
import numpy as np
from r20_scope import *
D=Path('runs/R20');P=Path('runs/R18');O=D/'out'

def import_results(h):
    b=base64.b64decode(read(D/'amd_final20.json')['encoded'],validate=True);assert H(b)==h;O.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(b))as z:
        assert sorted(z.namelist())==['address.json','diagnostic.json','gpu.jsonl','lock.json','r20.log','seal.json','selected.json']
        assert sum(e.file_size for e in z.infolist())<5000000
        for f in z.namelist():put(O/f,z.read(f))
    assert H((O/'seal.json').read_bytes()) in (O/'r20.log').read_text();put(O/'transfer.json',J(dict(sha=h)))

def lexical(pair,lines):
    def vector(s):return Counter(list(s)+[s[i:i+2] for i in range(len(s)-1)])
    v=vector(''.join(pair));score=[]
    for s in lines:
        w=vector(s);score.append(sum(v[k]*w[k]for k in w)/math.sqrt(sum(a*a for a in w.values())*sum(a*a for a in v.values())))
    return score.index(max(score))

def main():
    spec=read(D/'spec.json');assert H(Path('r20_scope.py').read_bytes())==spec['engine'] and read(O/'lock.json')['spec']==H(J(spec))
    for k,h in spec['sources'].items():assert H((Path('runs')/k).read_bytes())==h
    for k,h in read(O/'seal.json').items():assert H((O/(k+'.json')).read_bytes())==h
    sel=read(O/'address.json');active=read(O/'selected.json');diag=read(O/'diagnostic.json');assert not set(active)&set(diag);outs=active|diag
    tests=inputs(read(P/'blind.json'));assert set(tests)==set(sel)
    gold=[r for r in map(json.loads,(P/'private_index.jsonl').read_bytes().splitlines())if r['split']=='eval' and r['pol']==0];assert len(gold)==960
    raw=read(P/'amd15/all_predictions.json')['pointer_raw'];rules=read(Path('runs/R19/out/compiled.json'))['rules']
    authors=['north','east','south','west'];originals=sum([list(map(json.loads,(P/(a+'.jsonl')).read_bytes().splitlines()))for a in authors],[])
    widths=(40,3,8);scores={s:np.zeros(widths,dtype=bool) for s in ['selected','full','lexical','privileged','erased','compiled_privileged']}
    chosen=np.zeros(widths,dtype=bool);lexhits=0;seen={};audit=Counter();nunique=set();expected=set();orderproof=set();facts={}
    for r in gold:
        u=r['pointer'];a=r['axis'];i=r['mat']-88;b=r['cell'];at=(i,a,int(b,2));assert at not in seen;seen[at]=u
        orig=originals[i];h,p,q=split(tests[u]);fac=orig['abc'[a]];assert set(p)==set(fac[:2])
        target=fac[int(b[a])+2];position=q.index(target);want='XY'[p.index(fac[int(b[a])])];assert want==r['address']
        j='ABC'.index(sel[u]);lex=lexical(p,q);lexhits+=int(lex==position);chosen[at]=(j==position)
        def query(pair,lines,active_only=False):
            ident=key(readcase(h,pair,lines));expected.add(ident)
            if active_only:orderproof.add(ident)
            return (active if active_only else outs)[ident]
        rule=rules[key(p)]
        answer=dict(selected=query(p,[q[j]],True),full=raw[u],lexical=query(p,[q[lex]]),privileged=query(p,[target]),erased=query(p,q[:position]+q[position+1:]),compiled_privileged=query(rule,[target]) if rule else '?')
        for s,code in answer.items():scores[s][at]=code==want
        for j2 in range(3):
            query(p,[q[j2]]);query(p,q[:j2]+q[j2+1:]);
            if rule:query(rule,[q[j2]])
        facts.setdefault((i,a,b[a]),set()).add((answer['privileged'],want));nunique.add(key(readcase(h,p,[target])))
        audit[('address_ok'if chosen[at]else 'address_miss')+('_correct'if scores['selected'][at]else '_wrong')]+=1
    assert expected==set(outs) and orderproof==set(active) and len(nunique)==len(facts)==240 and all(len(v)==1 for v in facts.values())
    assert len(seen)==960 and scores['erased'].sum()==480 and scores['erased'].all(axis=-1).sum()==0
    assert scores['full'].sum()==694 and scores['full'].all(axis=-1).sum()==32
    rng=np.random.default_rng(2020);idx=np.hstack([rng.integers(i,i+10,(20000,10))for i in range(0,40,10)])
    mats={k:a.all(axis=2).mean(axis=1)for k,a in scores.items()};stats={};vs={}
    for k,a in scores.items():
        stats[k]=dict(correct=int(a.sum()),complete=int(a.all(axis=2).sum()),by_source=[int(aa.all(axis=2).sum()) for aa in np.split(a,4)],material=mats[k].tolist(),rescued=int((a&~scores['full']).sum()),damaged=int((~a&scores['full']).sum()))
    for k in ['full','lexical']:
        v=mats['selected']-mats[k];ci=np.quantile(v[idx].mean(axis=1),[.0125,.9875]);vs[k]=dict(delta=float(v.mean()),sim95=ci.tolist(),passed=bool(v.mean()>.02 and ci[0]>0))
    passed=bool(mats['selected'].mean()>=.5 and all(v['passed']for v in vs.values()))
    result=dict(arms=stats,vs=vs,audit=audit,selection_hits=int(chosen.sum()),all_addresses=int(chosen.all(axis=-1).sum()),lexical_hits=lexhits,independent_facts_correct=int(scores['privileged'].sum())//4,independent_facts=240,materials=40,tables=120,cells=960,passes=passed,scorer=H(Path(__file__).read_bytes()),pilot_only=True)
    put(O/'metrics.json',J(result));print('tables/120, cases/960, rescue, harm',[(k,v['complete'],v['correct'],v['rescued'],v['damaged'])for k,v in stats.items()]);print('address success',chosen.sum(),lexhits,'all',chosen.all(axis=-1).sum(),audit,'tests',vs,passed)
if __name__=='__main__':
    if len(sys.argv)>1:import_results(sys.argv[1])
    main()
