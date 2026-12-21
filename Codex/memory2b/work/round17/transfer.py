from pathlib import Path
from sample import *
import time
app=here/'product';sys.path.insert(0,str(app))
from memory2b import Memory,MiniCPM,decide
from memory2b.scope import independent
from memory2b.local import prompt
def key(q):return h(prompt(q))
def run():
    protocol=get(here/'holdout_lock.json');manifest=get(here/'new_manifest.json')
    for k,v in protocol['files'].items():assert sha_file(app/'memory2b'/k)==v
    assert sha_file(here/'new_inputs.json')==manifest['inputs']
    rows=get(here/'new_inputs.json');seen={}
    plan=lock(here/'transfer_plan.json',dict(manifest=sha_file(here/'new_manifest.json'),code=sha_file(Path(__file__)),program=sha_file(here/'holdout_lock.json')))
    for x in rows:
        q=x['q'];seen[key(q)]=q;z,_=independent(q);seen[key(z)]=z
    net=MiniCPM();order=sorted(seen);cache={}
    for j in range(0,len(order),48):
        if (here/'STOP').exists():raise InterruptedError
        take=order[j:j+48];p=here/'transfer_batch'/('%04d.json'%j);p.parent.mkdir(exist_ok=True)
        if not p.exists():
            scores=net.predict_many([seen[k] for k in take],batch_size=12)
            lock(p,dict(plan=plan,records=dict(zip(take,scores,strict=True))))
        part=get(p);assert part['plan']==plan and sorted(part['records'])==take;cache.update(part['records'])
        if j%192==0:print('New inputs',len(cache),len(order),flush=True)
        time.sleep(.10)
    lock(here/'transfer_logits.json',cache)
    rec=[];writes=invalidated=0
    for x in rows:
        q=x['q'];k=key(q);z,why=independent(q);l=key(z)
        result={}
        for side in ('T','F'):
            obs={}
            def read(t):
                nonlocal active
                active=key(t)
                return cache[active]
            active=None
            for a in ('raw','prior','protected'):
                v=decide(q,cache[k],policy=a,write_when=side)
                obs[a]=[v['action'],v['tokens'],v['reason']]
            for use,tag in [(False,'memory'),(True,'isolated')]:
                with Memory(':memory:',reader=read) as db:
                    s='this-test';db.set_permission(s,True);names=[];versions=[]
                    for i,text in enumerate(q['sentences']):
                        name='source.'+str(i);names.append(name);versions.append(db.remember(s,name,text)['version'])
                    db.remember(s,'other.field','unchanged')
                    out=db.from_memory(s,'result','proposal',sources=names,target=q['target'],claim=q['claim'],lang=q['lang'],other=q['other'],
                        separate_records=use,write_when=side,auto_commit=True)
                    assert active==(l if use else k)
                    written=db.get(s,'result');act='WRITE' if out['action']=='COMMITTED' else out['action']
                    assert bool(written)==(act=='WRITE')
                    if not use:assert act==obs['protected'][0]
                    if written:
                        writes+=1
                        ix=next(i for i,v in enumerate(q['sentences']) if v in (z if use else q)['sentences'])
                        db.withdraw(s,names[ix],versions[ix]);assert db.get(s,'result') is None
                        assert db.get(s,'other.field')['value']=='unchanged';invalidated+=1
                    obs[tag]=[act,out['detail']['tokens'],out['detail']['reason']]
            result[side]=obs
        rec.append(dict(id=x['id'],results=result,why=why,full=k,part=l))
    lock(here/'transfer_predictions.json',dict(plan=plan,hash=sha_file(here/'transfer_logits.json'),writes=writes,invalidated=invalidated,records=rec))
    print('Complete',len(rec),writes,invalidated,flush=True)
if __name__=='__main__':run()
