from extract import ROOT,get,sha,stable,load
from dense_fit import mix,order
from report_recall import dcg
import gzip,hashlib
def read(fold):
    p=ROOT/('s2_'+fold+'.json.gz')
    d=get(ROOT/'stress2_manifest.json')
    assert d['plan']==sha(ROOT/'stress2_lock.json')
    assert d['content'][fold]==hashlib.sha256(gzip.decompress(p.read_bytes())).hexdigest()
    return load(p)
def measure(r,raw):
    labels={int(k):v for k,v in r['rel'].items()}
    ix=order(raw);ranks={}
    for j,k in enumerate(ix,1):
        if k in labels:ranks.setdefault(labels[k],j)
    ideal=dcg([1]*min(5,len(labels)))
    return max(ranks.values()),dcg([int(i in labels) for i in ix[:5]])/ideal
def summary(rows,recipe):
    values=[measure(r,mix(r['scores'],recipe)) for r in rows]
    return [sum(a<=5 for a,_ in values),round(sum(b for _,b in values),7),sum(a<=3 for a,_ in values)]
def main():
    tr=read('propose');va=read('select');assert len(tr)==80 and len(va)==40
    choices=[get(ROOT/'hybrid_policy.json')['selected']];history=[]
    for num in range(3):
        now=choices[-1];bank=[];before=summary(tr,now)
        for elem in ('lexical','user','dense','base','role','turn'):
            for offset in (0,4,12,40):
                for w in range(1,11):
                    candidate=now+[[elem,offset,w/10]]
                    bank.append(dict(recipe=candidate,result=summary(tr,candidate)))
        best=max(bank,key=lambda a:a['result'])
        history.append(dict(step=num+1,prior=before,proposed=best,scored=len(bank)))
        if best['result']<=before:break
        choices.append(best['recipe'])
    selection=[(summary(va,c),-i) for i,c in enumerate(choices)]
    ix=-max(selection)[1];selected=choices[ix]
    out=dict(choices=choices,selected=selected,selection=selection,picked=ix,trace=history)
    stable(ROOT/'high_noise.json',out);stable(ROOT/'high_noise_lock.json',{k:sha(ROOT/k) for k in ('high_noise.json','stress2_manifest.json','stress2_lock.json')})
    print(selection,selected,flush=True)
if __name__=='__main__':main()
