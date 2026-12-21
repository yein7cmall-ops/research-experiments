from sample import *
import sys,json
sys.path.insert(0,str(here/'product'))
from memory2b.risk import estimate,softmax,features
from memory2b.scope import independent
p=get(here/'transfer_predictions.json');logits=get(here/'transfer_logits.json')
records=[]
for x,y,r in zip(get(here/'new_inputs.json'),get(here/'new_labels.json'),p['records'],strict=True):
    assert x['id']==y['id']==r['id']
    q=x['q'];a=logits[r['full']];b=logits[r['part']]
    v=estimate(dict(q,action='WRITE',scores=a['scores']));ft=features(dict(q,action='WRITE',scores=a['scores']))
    pa,la,ga=softmax(a['scores']);pb,lb,gb=softmax(b['scores'])
    if r['results']['T']['prior'][0]=='WRITE':
        records.append(dict(gold=y['label'],kind=y['kind'],id=x['id'],reason=r['why'],u=v['unknown'],risk=v['risk'],gap=ga,pgap=gb,pt=pa[0],other=lb,pu=pb[2],pf=pb[1],f=ft,part=r['part'],added=b['tokens'],claim=q['claim']))
from collections import Counter
def compare(z):
    rows=[r for r in records if z(r)];label=Counter(r['kind'] for r in rows)
    print(len(rows),'prevent',sum(r['gold']!='T' for r in rows),'miss',sum(r['gold']=='T' for r in rows),dict(label))
for cut in [.65,.75,.8,.85,.9,.925,.95,.97,.99]:
    print('threshold',cut,end=' ');compare(lambda r:r['u']>=cut)
for cut in [.0,.1,.25,.4,.5,.6,.7,.8,.9]:
    print('alt',cut,end=' ');compare(lambda r:r['other']!='T' and r['pgap']>=cut)
for cut in [.25,.4,.5,.55,.6,.65,.7,.8,.9]:
    print('double',cut,end=' ');compare(lambda r:r['other']!='T' and r['u']>=cut)
print('Missed supported vs high-risk');
for r in records:
    if r['gold']=='T' and r['u']>.65:
        print(r['claim'],round(r['u'],3),round(r['gap'],2),r['other'],round(r['pgap'],2))
print('collected:')
print('risk by measure')
for cut in ['sharedOnly','weakSlot','scopeMist','missingSlot','localUnknown','noDirect','clash','simple','implicit']:
    print(cut,end=' ');compare(lambda r:r['f'][cut])
print('U>.65 and weak gap')
for cut in [.2,.4,.5,.6,.7,.8,.9]:
    print('low',cut,end=' ');compare(lambda r:r['gap']<cut and r['u']>.65)
