"""Precommit, one embedding pass, and blind prediction with pre-existing references."""
from dataclasses import replace
from functools import lru_cache
from itertools import product
from pathlib import Path
import io,json,time,sys,subprocess
import numpy as np
from contrast_run import check,stable,pack,digest,filehash,read,unique,encode_texts,tokenizer,ROOT,phrase
from referential import LocalZero,Episode,Revision,apply_edit,choose_all,lexical,ARMS

D=ROOT/'runs/R15'
POLICY='4ef2f7fcf636c3ae79a2c6527f32151b4df1eaacd6552cf0cc0ad21ce1c54d15'
SPEC=read(D/'protocol.json')
CODE=['r15_run.py','r15_check.py','referential.py','contrast_rule.py','contrast_run.py','test_r15.py','telemetry.py','adapt.py']


def lines(p):return [json.loads(s,object_pairs_hook=unique) for s in p.read_bytes().splitlines()]


def sources():
    check(filehash(D/'protocol.json')==POLICY,'changed plan')
    cases=[];texts=[]
    for k in 'abcd':
        records,history,bank=[lines(D/f'{name}_{k}.jsonl')for name in ['new','past','bank']]
        check(len(records)==len(history)==len(bank)==10,'partial material')
        for r,old,samples in zip(records,history,bank,strict=True):
            check(set(r)=={'topic','a','b'} and all(len(r[t])==4 for t in 'ab'),'schema')
            check(old==dict(topic=r['topic'],a=r['a'][:2],b=r['b'][:2]),'reference source differs')
            check(isinstance(samples,list) and len(samples)==4,'reference count')
            check(all(isinstance(s,str) and 8<=len(s)<=30 for s in r['a']+r['b']+samples),'clause')
            samples=tuple(sorted(map(phrase,samples)));axes=tuple(tuple(map(phrase,r[t]))for t in 'ab')
            texts.extend(axes[0]+axes[1]+samples);cases.append((k,r['topic'],axes,samples))
    check(len(set(x[1] for x in cases))==SPEC['n']==len(cases),'case coverage')
    check(len(set(texts))==len(texts)==SPEC['max_unique'],'leakage or duplicate text')
    return cases,sorted(texts,key=lambda s:digest(s.encode()))


def hashes():
    return {**{name:filehash(ROOT/name) for name in CODE},**{p.name:filehash(p) for p in D.glob('*_?.jsonl')},'protocol':POLICY}


def lock():
    v=read(D/'lock.json');check(hashes()==v['files'],'source drift');return v,filehash(D/'lock.json')


def prepare():
    subprocess.run([sys.executable,'-B','-m','unittest','test_r15','test_contrast'],cwd=ROOT,check=True)
    cases,words=sources();root,tok,t,hf=tokenizer();seq=encode_texts(tok,words)
    total=sum(map(len,seq));check(total<=SPEC['max_tokens'],'budget')
    previous=read(ROOT/'runs/R14/lock.json');check(previous['model_config']==filehash(root/'config.json'),'backbone drift')
    m=dict(files=hashes(),token_sha=digest(pack(seq)),token_count=total,config=previous['model_config'],torch=str(t.__version__),hf=hf.__version__,layer=31,
           text_sha=digest(pack(words)),stage='fresh authored diagnostic only, roles and clause boundaries supplied',budget=SPEC['budget_seconds'])
    stable(D/'lock.json',pack(m));print('precommit',filehash(D/'lock.json'),'tokens',total,'unique',len(words))


def encode():
    start=time.monotonic();cfg,key=lock();max_time=cfg['budget'];end=read(ROOT/'clock.json')['deadline']
    check(time.time()<end-max_time,'deadline');_,words=sources();check(digest(pack(words))==cfg['text_sha'],'words')
    if (D/'cache.json').exists():get_vectors();print('verified cache; no recompute');return
    import telemetry
    root,tok,t,hf=tokenizer();seq=encode_texts(tok,words)
    check(filehash(root/'config.json')==cfg['config'] and digest(pack(seq))==cfg['token_sha'] and hf.__version__==cfg['hf'] and str(t.__version__)==cfg['torch'],'environment')
    order=sorted(range(len(words)),key=lambda i:len(seq[i]));todo=[]
    for i in range(0,len(order),48):
        dest=D/f'chunk{i:03}.npz';ids=order[i:i+48]
        if dest.exists():
            with np.load(dest,allow_pickle=False)as z:check(str(z['key'])==key and z['ids'].tolist()==ids and np.isfinite(z['v']).all(),'corrupt chunk')
        else:todo.append((dest,ids))
    state=dict(job='R15',phase='load',device=t.cuda.get_device_name(),restored=len(words)-sum(len(k) for _,k in todo),total=len(words))
    state['done']=state['restored'];t.manual_seed(SPEC['seed']);stop=telemetry.start(D/'gpu.jsonl',lambda:state.copy())
    try:
        model=hf.AutoModelForCausalLM.from_pretrained(root,local_files_only=True,dtype=t.bfloat16,device_map={'':0},attn_implementation='sdpa').eval().requires_grad_(False)
        state.update(phase='encode');tic=time.monotonic()
        with t.inference_mode():
            for dest,ids in todo:
                check(time.monotonic()-start<max_time and time.time()<end-10,'time budget')
                lens=[len(seq[i]) for i in ids];width=max(lens)
                x=t.tensor([seq[i]+[tok.pad_token_id]*(width-len(seq[i])) for i in ids],device='cuda')
                mask=(t.arange(width,device='cuda')[None,:]<t.tensor(lens,device='cuda')[:,None]).long();out=[]
                def capture(module,args,z):
                    v=z[0] if isinstance(z,tuple) else z
                    out.append(t.nn.functional.normalize((v.float()*mask[:,:,None]).sum(1)/mask.sum(1,keepdim=True),dim=-1))
                hook=model.model.layers[cfg['layer']].register_forward_hook(capture)
                try:model.model(input_ids=x,attention_mask=mask,use_cache=False,return_dict=True)
                finally:hook.remove()
                check(len(out)==1,'missing feature');v=out[0].cpu().numpy()
                check(np.isfinite(v).all() and np.allclose(np.linalg.norm(v,axis=1),1,atol=1e-5),'nonfinite')
                b=io.BytesIO();np.savez(b,key=np.array(key),ids=np.array(ids),v=v);stable(dest,b.getvalue());state['done']+=len(ids)
                print(state['done'],len(words),flush=True)
        state.update(peak_gib=round(t.cuda.max_memory_allocated()/2**30,3),elapsed_s=round(time.monotonic()-start,3),forward_s=round(time.monotonic()-tic,3))
        stable(D/'cache.json',pack(dict(key=key,files={p.name:filehash(p)for p in sorted(D.glob('chunk*.npz'))},state=state)))
        print('cached',state)
    finally:stop()


def get_vectors():
    cfg,key=lock();_,words=sources();meta=read(D/'cache.json');check(meta['key']==key,'wrong run');out={}
    for name,h in meta['files'].items():
        check(filehash(D/name)==h,'bad shard')
        with np.load(D/name,allow_pickle=False)as z:
            check(str(z['key'])==key and np.isfinite(z['v']).all(),'bad values')
            for j,v in zip(z['ids'],z['v'],strict=True):
                check(0<=j<len(words) and words[j] not in out,'extra or repeated record');out[words[j]]=v.astype('float64')
    check(len(out)==len(words),'missing input');return out


def past(axes,f,p,c):
    def build(i,x,y):
        return Episode(str(i),'p','move','user',tuple(sorted((axes[0][x],axes[1][y]))),('keep','adjust')[(x if f==0 else y)^p])
    return [build(i,i%2,i%2)for i in range(8)]+[build(8,c,1-c)]


def checks(log,q,bank,sem,proposal):
    pre=log[:-1];msg=log[-1];cancel=Revision('9','p','move','user','8');undo=Revision('10','p','move','user','9');original={'move':'defer','fixed':'keep'}
    other='adjust' if msg.choice=='keep' else 'keep'
    tests={'no_feedback':pre,'assistant':pre+[replace(msg,role='assistant')],'wrong_project':pre+[replace(msg,owner='elsewhere')],
        'withdrawn':log+[cancel],'wrong_field':pre+[replace(msg,field='other')],'reinstated':log+[cancel,undo],
        'repeat':log+[replace(log[0],uid='9')],'conflict':log+[replace(msg,uid='9',choice=other)],'empty':[]}
    errors=[]
    for k,h in tests.items():
        should=proposal if k in ['repeat','reinstated'] else None
        if apply_edit(h,'p','move',original,q,bank,sem,one_factor=True)!=dict(original,move=should or 'defer'):errors.append(k)
    return errors,apply_edit(log,'p','move',original,q,bank,sem,one_factor=False)['move']


def predict():
    cfg,key=lock();cases,_=sources();v=get_vectors();records=[]
    @lru_cache(None)
    def sim(a,b):return float(v[a]@v[b])
    sem=LocalZero(sim);lex=LocalZero(lexical)
    for i,(tag,name,axes,bank) in enumerate(cases):
        placebo=cases[i-1][-1]
        for f,p,c in product(range(2),repeat=3):
            log=past(axes,f,p,c)
            for x,y in product(range(2),repeat=2):
                q=tuple(sorted((axes[0][x+2],axes[1][y+2])))
                # No test alternatives or semantic labels available to the policy.
                arms=choose_all(log,q,bank,placebo,sem,lex)
                check(set(arms)==set(ARMS) and set(arms.values())<={'keep','adjust',None},'unexpected output')
                errors,open_action=checks(log,q,bank,sem,arms['relative'])
                records.append(dict(id=[i,f,p,c,x,y],arms=arms,control_errors=errors,unrestricted=open_action))
    check(len(records)==len(set(tuple(r['id'])for r in records))==1280,'coverage')
    stable(D/'predictions.jsonl',b''.join(map(pack,records)))
    stable(D/'seal.json',pack(dict(lock=key,cache=filehash(D/'cache.json'),predictions=filehash(D/'predictions.jsonl'))));print('sealed',len(records))

if __name__=='__main__':{'prepare':prepare,'encode':encode,'predict':predict}[sys.argv[1]]()
