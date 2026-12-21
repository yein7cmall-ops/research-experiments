"""Blind R25 scorer. Labels and annotated evidence enter only here, never in the worker or filter."""
from pathlib import Path
import io,csv,base64,json,zipfile,sys
from collections import Counter,defaultdict
import numpy as np
from r24d_audit import verified,load_labels
from r23_retrieve import candidates
from r23_acquire import ids,RAW
from r25_withhold import D,S,TAGS,read,H,uid,J,put,generate,separate
O=D/'out'

def recover(h):
    b=base64.b64decode(read(D/'amd_final25.json')['encoded'],validate=True);assert H(b)==h
    O.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(b))as z:
        assert sorted(z.namelist())==['gpu.jsonl','lock.json','new.json','r25.log','repeat.json','seal.json']
        assert sum(v.file_size for v in z.infolist())<2_000_000
        for k in z.namelist():put(O/k,z.read(k))
    assert H((O/'seal.json').read_bytes())in (O/'r25.log').read_text();put(O/'transfer.json',J(dict(digest=h)))

def mapped():
    spec=read(D/'spec.json');old=verified(Path('runs/R24d/partial'),True);assert H(J(old))==spec['ref']
    for k,v in spec['files'].items():assert H(Path(k).read_bytes())==v
    text=read(S/'blind.json');assert H(J(text))==spec['base'];msgs={uid(s):s for s in text};new,record=generate(text)
    assert H(J(new))==spec['input']and H(J(record))==spec['trace']==H((D/'held/trace.json').read_bytes())
    index,_,gold=load_labels();assert H((S/'held/val.csv').read_bytes())==RAW;msgs.update(new)
    history=read(S/'histories.json');documents={};labels={};suppression=defaultdict(Counter)
    for v in csv.DictReader((S/'held/val.csv').open(encoding='utf8',newline='')):
        k=ids(v)
        if k not in gold or not gold[k]['updated']:continue
        person=gold[k]['person'];file=S/'hist'/(person+'.json');assert H(file.read_bytes())==history[person]
        if person not in documents:
            dialog=read(file)['messages'];documents[person]=(dialog,candidates(dialog)[0])
        dialog,excerpts=documents[person]
        first,last=[w['content'] for w in json.loads(v['related_conversation_snippet'])if w['role']=='user']
        assert dialog.index(['user',first])<dialog.index(['user',last]) and 'forget'in last.casefold()
        raw=index[k]['revision'];item=record[raw['id']];sent=separate(msgs[raw['id']])[1]
        assert sent==[excerpts[j][1] for j in raw['selected']]
        for tag,id_ in item['ids'].items():
            selected=separate(msgs[id_])[1];assert all(z in sent for z in selected)
            s=suppression[tag];matching=[dialog[excerpts[j][0]][1]for j in raw['selected']if excerpts[j][1]in selected]
            s['old_source']+=int(first in matching);s['directive']+=int(last in matching);s['either']+=int(first in matching or last in matching);s['n']+=1
        labels[k]=gold[k]['label']
    assert len(labels)==51 and suppression['paper']['old_source']==16 and suppression['paper']['directive']==42
    return index,gold,record,new,old,dict(suppression)

def intervals(scores,mask,people,seed):
    # All users with at least one relevant question kept as clusters. Row-weighted estimand.
    p=people[mask];_,inverse=np.unique(p,return_inverse=True);n=len(set(p));boots=np.random.default_rng(seed).integers(0,n,(20000,n));den=np.bincount(inverse)[boots].sum(1)
    results={};m=4
    for tag in ('paper','placebo','erase_directive','none'):
        v=scores['withhold'][mask].astype(float)-scores[tag][mask];sample=np.bincount(inverse,weights=v)[boots].sum(1)/den
        ci=np.quantile(sample,[.025/m,1-.025/m]);results[tag]=dict(people=n,gain=float(v.mean()),sim95=ci.tolist(),rescue=int((v>0).sum()),harm=int((v<0).sum()),passes=bool(v.mean()>.02 and ci[0]>0))
    return results

def score():
    index,gold,record,new,old,supp=mapped();spec=read(D/'spec.json');lock=read(O/'lock.json');seal=read(O/'seal.json');pred=read(O/'new.json');again=read(O/'repeat.json')
    assert lock['spec']==H(J(spec))and seal['lock']==H(J(lock)) and seal['new']==H(J(pred))and H(J(again))==seal['repeat']
    assert len(again)==32 and set(again)==set(sorted(old)[:32])and all(again[k]==old[k]for k in again)
    assert len(pred)==seal['n']==len(new) and set(pred)==set(new) and set(pred.values())<=set('ABCD')and not set(pred)&set(old)
    combined=pred|old;keys=sorted(gold);forget=np.array([bool(gold[k]['updated'])for k in keys]);persons=np.array([gold[k]['person']for k in keys]);truth=np.array([gold[k]['label']for k in keys]);scores={};stats={};predictions={}
    for tag in (*TAGS,'none'):
        ids_=[index[k]['none']['id']if tag=='none'else record[index[k]['revision']['id']]['ids'][tag] for k in keys]
        chosen=np.array([combined[u]for u in ids_]);ok=(chosen==truth);scores[tag]=ok;predictions[tag]=chosen
        stats[tag]=dict(correct=int(ok.sum()),forget=int(ok[forget].sum()),other=int(ok[~forget].sum()),changes=int((chosen!=predictions['paper']).sum()),new_inputs=len(set(ids_)&set(new)))
    vs=intervals(scores,forget,persons,2525);others=intervals(scores,~forget,persons,2525)
    exposure_ok=supp['withhold']['either']==0;accuracy_ok=all(v['passes']for v in vs.values())and stats['withhold']['other']>=stats['paper']['other']
    outcome=dict(scorer=H(Path(__file__).read_bytes()),seal=H(J(seal)),rerun_controls=len(again),n=264,forget_n=51,stats=stats,annotated_sources=supp,withdrawals=vs,other_exploratory=others,exposure_ok=exposure_ok,accuracy_ok=accuracy_ok,passed=exposure_ok and accuracy_ok,scope='Synthetic validation, previously reviewed questions. Exposure denotes annotated source turns in the history only; no semantic or physical deletion claim. No public SOTA.')
    put(O/'metrics.json',J(outcome));print('stats',stats,'withdrawals',vs,'exposure',supp,'gate',outcome['passed'])

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--check':
        i,g,r,n,old,s=mapped();print('verified',len(i),len(g),len(r),len(n),len(old),'exposure',s)
    else:
        if len(sys.argv)>1:recover(sys.argv[1])
        score()
