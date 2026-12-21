"""Local only. Compute a digest from the unmodified K01 model, not from GPU outputs."""
from pathlib import Path
import sys,struct,hashlib,json
import k01_smoke as sample
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import experiment as X

def reference():
    parts=[[] for _ in range(7)]
    totals=[0,0,0]
    for index,(c,q) in enumerate(sample.cases()):
        c=dict(c,pair=1+index//2,variant='reverse' if index%2 else 'base')
        pages=X.simulate(c,q);a=X.score(c,q,pages)
        assert a['teacher']['passed']
        for m in range(2):parts[m].extend(e[3][m] for e in a['teacher']['exam'][:16])
        parts[2].extend(2*y+m for _,m,y in a['teacher']['attempts'])
        for i,name in enumerate(X.ARMS):
            parts[3].extend(a['tokens'][name])
            for row in a['retained'][name]:parts[4].extend(row)
            parts[5].extend(e[name]['score'][1] for e in a['questions'])
            parts[6].extend(e[name]['motor'] for e in a['questions'])
            totals[i]+=a['counts'][name]['strict']
    buf=b''.join(struct.pack('<%di'%len(x),*x) for x in parts)
    return dict(sha=hashlib.sha256(buf).hexdigest(),int32_values=len(buf)//4,strict=totals,per_arm=sample.N*24)
if __name__=='__main__':
    r=reference();cpu=sample.run('cpu');print('reference',r,'CPU',cpu,flush=True);assert cpu['sha']==r['sha']
    print('script sha',X.sha(Path(sample.__file__)))
    with Path(__file__).with_name('local_reference.json').open('x') as f:json.dump(dict(reference=r,local_tensor=cpu,script_sha=X.sha(Path(sample.__file__))),f,indent=1)
