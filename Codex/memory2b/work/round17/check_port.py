from pathlib import Path
import sys,json
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'product'))
from memory2b.gate import decide,preflight
from memory2b.risk import estimate
read=lambda p:json.loads((root/p).read_text(encoding='utf8'))
items=read('memory_inputs.json')
ref={r['id']:r for r in read('review_results.json')['memory']['rows']}
rows=[]
for q in items:
    r=ref[q['id']];p=estimate(q);decision=decide(q,q)
    assert abs(p['unknown']-r['unknown'])<1e-8,(q['id'],p,r)
    assert abs(p['risk']-r['rank'])<1e-8,(q['id'],p,r)
    if decision.get('prior_action')!=q['action']:print('diff',q['id'],decision)
    rows.append((q['id'],q['action'],decision['action'],r['truth']))
print('port',len(rows),sum(a!=b for _,a,b,c in rows),[(i,a,b,c)for i,a,b,c in rows if a!=b])
