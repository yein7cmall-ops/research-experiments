"""Frozen R16. prepare -> cache -> write -> revise_metrics.py. Local development only.
No evaluation keys are used in this file. Each stage predicts before its own write.
"""
from __future__ import annotations
import json,io,time,sys,subprocess,os
from pathlib import Path
import numpy as np
from revision_memory import DecisionMemory,ensure,ridge,targets
from methods import history
from readout import norm,extract,features
from worker import dump,stable,sha
from score import unique_object

ROOT=Path(__file__).resolve().parent
D=ROOT/'runs/R16'
PLAN='cc4819d60017ce2c725705b450cfc5c5339e0398143e6fc70581afae4cab57d3'
HEAD=ROOT/'runs/R03/single_head.npz'
SOURCE=ROOT/'runs/R07data/train.jsonl'
STAGES=('home','art','work')
ARMS=('protected','free','pooled','fixed')
NEW=('train_dev/rich_train.jsonl','unseen_policy.jsonl')
OLD=('train_dev/train_explicit.jsonl','train_dev/train_implicit.jsonl','teach.jsonl')
DEV=('train_dev/dev_explicit.jsonl','train_dev/dev_implicit.jsonl','transfer_eval.jsonl')
CODE=('revision_memory.py','revise_stream.py','revise_metrics.py','test_revise.py','highdim.py','readout.py','methods.py','worker.py','telemetry.py','score.py')


def read(p):return json.loads(p.read_bytes(),object_pairs_hook=unique_object)
def rows(p):return [json.loads(raw,object_pairs_hook=unique_object)for raw in p.read_bytes().splitlines()]
def fingerprint(p):return sha(p.read_bytes())


def protocol():
    p=D/'protocol.json';ensure(fingerprint(p)==PLAN,'changed rule');m=read(p)
    ensure(tuple(m['chronology'])==STAGES and m['limits']['lambda']==.25,'wrong plan');return m


def base_hashes():
    plan=protocol();paths=CODE+NEW+OLD+DEV+tuple('train_dev/interventions_'+p+'.jsonl' for p in STAGES)
    h={f:fingerprint(ROOT/f) for f in paths};h.update(head=fingerprint(HEAD),train=fingerprint(SOURCE),protocol=PLAN)
    for name in ('state2','R03extra'):
        q=ROOT/'runs'/name;meta=read(q/'manifest.json');h[name]=fingerprint(q/'manifest.json')
        ensure(read(ROOT/'runs/R03/freeze.json')['inputs'][name]==h[name],'old manifest')
        for k,digest in meta['files'].items():
            p=k if (ROOT/k).exists() else 'train_dev/'+k
            ensure(h.get(p)==digest,'historical data or source mismatch: '+p)
        for f in sorted(q.glob('chunk*.npz')):h[name+'/'+f.name]=fingerprint(f)
    ensure(h['head']=='dbd356d5cf657746bc7d8ab770f8536d25ffa74ab40aa28f58c5ce4b6289c70f','not end516')
    ensure(h['train']==read(ROOT/'runs/R07data/isolation.json')['train'],'training input changed')
    return h


def stimuli():
    index={};by_file={}
    for file in OLD+DEV+NEW:
        batch=rows(ROOT/file);by_file[file]=[]
        for r in batch:
            ensure(set(r)=={'id','question','memories'} and len(r['memories'])==1 and r['id'] not in index,'bad stimulus')
            index[r['id']]=(r['question'],history(r['memories'][0]));by_file[file].append(r['id'])
    ensure(len(index)==len(set(index.values()))==1470,'duplicate text')
    seen={v for f in OLD+(NEW[0],) for v in by_file[f]};valid=set(index)-seen
    for j in (0,1):ensure(not {index[k][j] for k in seen}&{index[k][j] for k in valid},'overlap: '+str(j))
    ensure(len(seen)==1056 and len(valid)==414 and sum(len(by_file[x]) for x in NEW)==684,'bad split size')
    return index,by_file


def init():
    index,buckets=stimuli();mapping={v:k for k,v in index.items()}
    staging={k:[] for k in ('old',)+STAGES};source={}
    for tag in STAGES:
        a=rows(ROOT/('train_dev/interventions_'+tag+'.jsonl'))
        for j,e in enumerate(a):
            q=e['q'];ensure(q not in source,'intervention overlap');source[q]=(tag,j)
    for triple in rows(SOURCE):
        for form in ('explicit','implicit'):
            ids=[mapping[(r['q'],history(r[form]))] for r in triple]
            if triple[0]['q'] in source:
                tag,group=source[triple[0]['q']];ensure(len({r['q'] for r in triple})==1,'unmatched group')
                ensure(all(v in buckets[NEW[0]] for v in ids),'foreign intervention')
            else:tag='old';group=None
            staging[tag].append(dict(form=form,group=group,ids=ids))
    allids=[i for v in staging.values()for meta in v for i in meta['ids']]
    ensure(len(allids)==len(set(allids))==1056,'train coverage')
    ensure(set(allids)=={z for f in OLD+(NEW[0],)for z in buckets[f]},'nontrain id')
    for tag in STAGES:
        g=staging[tag];ensure(len(g)==60 and len({(x['group'],x['form'])for x in g})==60,'missing triple')
        # Predictive phase sees arbitrary order IDs only, never position in a triple or target.
        order=sorted((k for e in g for k in e['ids']),key=lambda i:sha(i.encode()))
        stable(D/(tag+'_queue.json'),dump(order))
    for tag,body in staging.items():stable(D/(tag+'_train.json'),dump(body))
    evalu=[i for f in DEV+(NEW[1],) for i in buckets[f]];stable(D/'diag_queue.json',dump(sorted(evalu)))
    return {p.name:fingerprint(p) for p in sorted(D.glob('*_queue.json'))+sorted(D.glob('*_train.json'))}


def validate():
    spec=read(D/'lock.json');ensure(spec['source']==base_hashes(),'drift')
    for f,h in spec['queues'].items():ensure(fingerprint(D/f)==h,'queue drift')
    return fingerprint(D/'lock.json')


def normalized(name,params):
    ids,h,l=extract(name);ensure(all(j==0 for _,j in ids),'non-singletons')
    z=norm((features(h,l,'end')-params['mu'])/params['scale']).astype('float64')
    ensure(np.isfinite(z).all(),'nonfinite');return {pair[0]:row for pair,row in zip(ids,z,strict=True)}


def historical(params):
    z=normalized('state2',params)|normalized('R03extra',params)
    ref=rows(ROOT/'runs/R03/end516.jsonl')
    ensure(len(ref)==len({r['id']for r in ref})==270 and len(z)==786,'old coverage')
    ensure(all('ABC'[(z[r['id']]@params['w']).argmax()]==r['pred'] for r in ref),'not reproducible')
    return z


def prepare():
    subprocess.run([sys.executable,'-B','-m','unittest','test_revise','test_score'],check=True,cwd=ROOT)
    with np.load(HEAD,allow_pickle=False)as p:z=historical(p)
    idx,b=stimuli();ensure(set(z)=={i for f in OLD+DEV for i in b[f]},'old mismatch')
    queues=init();spec=dict(source=base_hashes(),queues=queues,old_verified=270,new_rows=684,old_reused=786,
        chronology='home, art, work. Within each block: record predictions, seal, then update. Do not use the evaluation keys.',
        head_origin='R03 identically normalized, linear scores. No orientation changes at inference.')
    stable(D/'lock.json',dump(spec));print('locked',validate(),'old outputs reproduced',270,'new encodings',684)


def cache():
    key=validate();seconds=protocol()['limits']['gpu_seconds'];ensure(time.time()<read(ROOT/'clock.json')['deadline']-seconds,'deadline')
    if not (ROOT/'runs/R16cache/done.json').exists():
        cmd=[sys.executable,'-B','-u','highdim.py','R16cache',*NEW,'--local','--tokens','3600','--batch','20']
        subprocess.run(cmd,cwd=ROOT,check=True,timeout=seconds)
    path=ROOT/'runs/R16cache';m=read(path/'manifest.json');old=read(ROOT/'runs/state2/manifest.json')
    ensure(all(m[n]==old[n] for n in ('config','layers','method','weights','torch','transformers','opts','seed','tokens','batch')),'incompatible encoder')
    ensure(m['files']=={Path(s).name:fingerprint(ROOT/s) for s in NEW+('highdim.py','methods.py','worker.py','telemetry.py')},'foreign input')
    _,b=stimuli();ids,_,_=extract('R16cache');ensure(set(ids)=={(k,0)for f in NEW for k in b[f]},'cache not complete')
    stable(D/'cache.json',dump(dict(lock=key,hashes={p.name:fingerprint(p) for p in path.glob('*')if p.name!='gpu.jsonl'})))
    print('cache sealed',len(ids))


def samples(z,tag):
    triples=read(D/(tag+'_train.json'));ids=[v for record in triples for v in record['ids']]
    x=np.stack([z[k] for k in ids]);y=np.tile([0,1,2],len(triples))
    return x,y,ids


def predict(z,ids,policies):
    x=np.stack([z[k] for k in ids]);ensure(len(set(ids))==len(ids),'duplicate request')
    return {k:{i:'ABC'[a] for i,a in zip(ids,(x@w).argmax(1),strict=True)}for k,w in policies.items()}


def write():
    key=validate();index,_=stimuli();store=read(D/'cache.json');ensure(store['lock']==key,'unexpected cache')
    for f,h in store['hashes'].items():ensure(fingerprint(ROOT/'runs/R16cache'/f)==h,'damaged cache')
    with np.load(HEAD,allow_pickle=False)as p:
        w=p['w'];z=historical(p)|normalized('R16cache',p)
    ensure(set(z)==set(index),'wrong complete population')
    xo,yo,initial=samples(z,'old');old=DecisionMemory.start(w,xo,yo);free=DecisionMemory.start(w,xo,yo)
    matrices={arm:w for arm in ARMS};diag=read(D/'diag_queue.json');seen=set(initial)
    ensure(not set(diag)&seen,'dev in first fit')
    stable(D/'base_diag.json',dump(predict(z,diag,matrices)))
    prior=fingerprint(D/'base_diag.json');hashes={'base_diag.json':prior};log=[]
    for tag in STAGES:
        queue=read(D/(tag+'_queue.json'));ensure(not set(queue)&(seen|set(diag)),'prequential leakage')
        pre=predict(z,queue,matrices);p=D/(tag+'_before.json')
        stable(p,dump(dict(previous=prior,lock=key,pred=pre)));hashes[p.name]=fingerprint(p)
        if tag=='home':ensure(all(pre[a]==pre['fixed']for a in ARMS),'first block must be identical')
        # Train block is opened only after all four policies have been frozen on this source.
        x,y,ids=samples(z,tag);ensure(set(ids)==set(queue),'feedback mismatch')
        old,protected=old.write(x,y,True);free,unrestricted=free.write(x,y,False)
        seen.update(ids);xo=np.vstack((xo,x));yo=np.concatenate((yo,y))
        matrices=dict(protected=old.matrix,free=free.matrix,pooled=ridge(xo,targets(yo)),fixed=w)
        ensure(all(m.shape==w.shape and np.isfinite(m).all() for m in matrices.values()),'changed capacity or invalid score')
        buf=io.BytesIO();np.savez(buf,**matrices);model_file=D/(tag+'_heads.npz');stable(model_file,buf.getvalue());hashes[model_file.name]=fingerprint(model_file)
        post=dict(before=hashes[p.name],head=hashes[model_file.name],diag=predict(z,diag,matrices),train=predict(z,ids,matrices),
                  audits=dict(protected=protected,free=unrestricted),distinct_seen=len(seen))
        path=D/(tag+'_after.json');stable(path,dump(post));prior=fingerprint(path);hashes[path.name]=prior
        print('sealed stage',tag,'N',len(seen),'locked rows',protected['protected_after'],'previous score drift',protected['monitored_max_drift'],flush=True)
    stable(D/'sealed.json',dump(dict(lock=key,cache=fingerprint(D/'cache.json'),outputs=hashes)))
    print('SEALED',fingerprint(D/'sealed.json'))

if __name__=='__main__':
    os.chdir(ROOT);{'prepare':prepare,'cache':cache,'write':write}[sys.argv[1]]()
