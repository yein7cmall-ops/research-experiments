"""Public MEME loader. Strictly separate dialogue-only inputs from the final scoring records."""
from .common import *
set_local(3)
import re,collections
SHA='b3c910f4a00848fa4a4dba5b088208114627dc5a94c457c2888fd98b6b5087a8'
MD=OUT/'meme';VIS=MD/'public';BLIND=MD/'evaluation_only'
def prep(raw):
    if sha(raw)!=SHA:raise ValueError('MEME v1.1 filler32k required')
    docs=read(raw);assert len(docs)==100
    # Developer/test partition is fixed by episode, stratified by domain.
    devset=set()
    for domain in sorted({x['domain'] for x in docs}):
        ids=sorted([x['episode_id'] for x in docs if x['domain']==domain],key=lambda k:identifier('continual/meme/1/'+k))
        assert len(ids)==50
        devset.update(ids[:10])
    for split in ['dev','hold']:
        public=[];oracle=[];c=collections.Counter()
        for x in docs:
            code=x['episode_id']
            if (code in devset)!=(split=='dev'):continue
            sessions=[dict(date=s['timestamp'],turns=[[t['role'],t['content']] for t in s['conversation']]) for s in x['sessions']]
            questions=[]
            for stamp in ['before','after']:
                q=x[stamp+'_questions'];until=q['position_after_session']+1
                assert 1<=until<=len(sessions)
                assert sessions[until-1]['date']==q['timestamp'] if stamp=='before' else (until==len(sessions) and sessions[-1]['date']<=q['timestamp'])
                for j,v in enumerate(q['questions']):
                    task=v['task_type'].split(' (')[0]
                    key=identifier('meme/q/'+code+'/'+stamp+'/'+str(j))
                    questions.append(dict(id=key,query=v['question'],cut=until))
                    oracle.append(dict(id=key,episode=code,phase=stamp,task=task,entities=v['entity_values'],
                        answer=v.get('gold_answer',v.get('expected_answer')),query=v['question']))
                    c[stamp]+=1
            public.append(dict(episode=code,history=sessions,questions=questions))
        write_rows(VIS/(split+'.jsonl.gz'),public);write_rows(BLIND/(split+'.jsonl.gz'),oracle)
        print(split,len(public),dict(c),flush=True)
    record=dict(source_sha=SHA,partitions={f'{sp}/{area.name}':sha(area/(sp+'.jsonl.gz')) for sp in ['dev','hold'] for area in (VIS,BLIND)})
    save(MD/'dataset.json',record)
def public(split):
    if split not in ('dev','hold'):raise ValueError('unknown')
    f=VIS/(split+'.jsonl.gz')
    assert sha(f)==read(MD/'dataset.json')['partitions'][split+'/public']
    x=rows(f)
    for e in x:
        assert set(e)=={'episode','history','questions'}
        for s in e['history']:assert set(s)=={'date','turns'}
        for q in e['questions']:assert set(q)=={'id','query','cut'}
    return x
def passages(e):
    chunks=[]
    for si,s in enumerate(e['history']):
        for ti,(role,body) in enumerate(s['turns']):
            if role!='user' or not body.strip():continue
            # Keep conversation context in each complete user turn. Break very long messages into overlapping windows.
            for start in range(0,len(body),800):
                piece=body[start:start+1050].strip()
                if piece:chunks.append(dict(session=si,turn=ti,part=start,date=s['date'],text=piece))
                if start+1050>=len(body):break
    return chunks
def features(split,root):
    # Dense text embeddings are independent per turn. Similarity rows are sliced at cut BEFORE any ranking.
    import torch,numpy as np,transformers
    from transformers import AutoTokenizer,AutoModel
    assert sha(root/'model.safetensors')=='3c9f31665447c8911517620762200d2245a2518d6e7208acc78cd9db317e21ad'
    torch.set_num_threads(3);torch.set_num_interop_threads(1)
    tok=AutoTokenizer.from_pretrained(root,local_files_only=True,trust_remote_code=False)
    net=AutoModel.from_pretrained(root,dtype=torch.float32,local_files_only=True,trust_remote_code=False).eval()
    rootdir=MD/'dense'/split;rootdir.mkdir(exist_ok=True,parents=True)
    st=time.monotonic()
    def enc(texts):
        result=np.zeros((len(texts),net.config.hidden_size),dtype=np.float32)
        order=sorted(range(len(texts)),key=lambda v:len(texts[v]))
        with torch.inference_mode():
            for k in range(0,len(order),24):
                ix=order[k:k+24];b=tok([texts[i] for i in ix],return_tensors='pt',padding=True,truncation=True,max_length=384)
                z=net(**b).last_hidden_state[:,0]
                result[ix]=torch.nn.functional.normalize(z,dim=1).numpy()
        return result
    for j,e in enumerate(public(split)):
        if (OUT/'STOP').exists():return
        f=rootdir/(e['episode']+'.json')
        docs=passages(e);queries=e['questions']
        h=digest([docs,queries]);values={}
        if f.exists():
            assert read(f)['input']==h;continue
        dt=enc([d['text'] for d in docs]);qv=enc(['Represent this sentence for searching relevant passages: '+q['query'] for q in queries])
        for v,q in zip(qv,queries):
            n=sum(d['session']<q['cut'] for d in docs)
            assert n>0 and all(t['session']<q['cut'] for t in docs[:n])
            values[q['id']]=[round(float(x),7) for x in dt[:n]@v]
        save(f,dict(input=h,scores=values))
        if (j+1)%5==0:print(split,j+1,round(time.monotonic()-st,1),flush=True)
    save(rootdir/'done.json',dict(source=sha(Path(__file__)),torch=str(torch.__version__),transformers=transformers.__version__,
        weights=sha(root/'model.safetensors'),files={f.name:sha(f) for f in rootdir.glob('*.json') if f.name!='done.json'}))
if __name__=='__main__':
    low_priority()
    if sys.argv[1]=='prep':prep(Path(sys.argv[2]))
    else:features(sys.argv[1],Path(sys.argv[2]))

