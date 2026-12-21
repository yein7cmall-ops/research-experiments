"""Optional local BGE retriever. English text only. The lexical path needs no model."""
from extract import ROOT,sha,get,stable,load,emit,DATA_HASH,salt
from recall import clean,compile_session,matrix,rank,policy,BASE
from get_encoder import check
from pathlib import Path
import hashlib,time,statistics,sys,json,os
def digest(a):return hashlib.sha256(json.dumps(a,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
PREFIX='Represent this sentence for searching relevant passages: '
def qtext(q):return PREFIX+q.strip()
def users(s):
    ts=[t.strip() for role,t in clean(s) if role=='user' and t.strip()]
    return ts or ['']
class Dense:
    def __init__(self,folder=None,device='auto'):
        import torch
        from transformers import AutoModel,AutoTokenizer
        folder=Path(folder) if folder else ROOT/'encoder'
        spec=get(ROOT/'encoder_lock.json')
        for k,v in spec['files'].items():
            if not check(folder/k,v):raise ValueError('Invalid parameter file '+k)
        self.t=torch
        self.dev=('cuda' if torch.cuda.is_available() else 'cpu') if device=='auto' else device
        self.tok=AutoTokenizer.from_pretrained(folder,local_files_only=True,trust_remote_code=False)
        self.net=AutoModel.from_pretrained(folder,local_files_only=True,trust_remote_code=False,use_safetensors=True).to(self.dev)
        if self.dev=='cuda':self.net.half()
        self.net.eval().requires_grad_(False);self.tokens=0
    def encode(self,strings,progress=False):
        import numpy as np
        t=self.t
        if not strings:return np.empty((0,384),dtype='float32')
        out=np.empty((len(strings),384),dtype='float32')
        index=sorted(range(len(strings)),key=lambda i:len(strings[i]))
        size=128 if self.dev=='cuda' else 40
        with t.inference_mode():
            for j in range(0,len(strings),size):
                idx=index[j:j+size]
                batch=self.tok([strings[i] for i in idx],padding=True,truncation=True,max_length=160,return_tensors='pt')
                self.tokens+=int(batch['attention_mask'].sum())
                batch={k:v.to(self.dev) for k,v in batch.items()}
                vector=self.net(**batch).last_hidden_state[:,0,:].float()
                out[idx]=t.nn.functional.normalize(vector,dim=-1).cpu().numpy()
                if progress and j%(size*125)==0:print('embedding',j,'/',len(strings),flush=True)
                if progress and self.dev=='cuda':time.sleep(.009)
        return out
    def similarity(self,question,sessions):
        import numpy as np
        turns=[users(s) for s in sessions];seq=[x for l in turns for x in l]
        enc=self.encode([qtext(question)]+seq);sim=enc[1:]@enc[0]
        scores=[];start=0
        for u in turns:
            scores.append(round(float(np.max(sim[start:start+len(u)])),7));start+=len(u)
        return scores
    def search(self,question,sessions,k=5,route=None):
        from dense_fit import rank_scores
        if not isinstance(question,str) or not question.strip() or type(k) is not int or not 1<=k<=256:raise ValueError('问题和 k 不符合要求')
        if not sessions:return []
        docs=[compile_session(clean(s)) for s in sessions]
        ix=sorted(range(len(docs)),key=lambda i:docs[i][-1])
        x=matrix(question,[docs[i] for i in ix]);d=self.similarity(question,[sessions[i] for i in ix])
        recipe=get(ROOT/'hybrid_policy.json')['selected'] if route is None else route
        return [ix[i] for i in rank_scores(x,d,recipe)[:k]]
def run(src,root=ROOT):
    import numpy as np
    assert sha(src)==DATA_HASH
    lock=stable(root/'dense_lock.json',{n:sha(root/n) for n in ('dense.py','dense_fit.py','dense_plan.json','dense_report.py','encoder_lock.json','ranking.json','recall.py')})
    raw=json.loads(src.read_text('utf8'))
    rows=sorted([r for r in raw if not r['question_id'].endswith('_abs')],key=lambda x:salt(x['question_id']))
    byid={x['id']:x for k in ('propose','select','test') for x in load(root/(k+'.json.gz'))}
    assert len(rows)==470
    strings={};views={}
    for r in rows:
        uid=r['question_id'];q=qtext(r['question']);strings.setdefault(q,len(strings))
        ss=[clean(s) for s in r['haystack_sessions']];order=sorted(range(len(ss)),key=lambda i:digest(ss[i]))
        assert order==byid[uid]['age']
        views[uid]=(strings[q],[[strings.setdefault(t,len(strings)) for t in users(ss[i])] for i in order])
    print('unique texts',len(strings));model=Dense(root/'encoder');t0=time.perf_counter()
    embeddings=model.encode(list(strings),True)
    assert embeddings.shape==(len(strings),384) and np.isfinite(embeddings).all()
    t1=time.perf_counter();result={};elapsed=[];counts=[]
    for uid,(idx,docs) in views.items():
        t=time.perf_counter()
        flat=[i for d in docs for i in d]
        sim=embeddings[flat]@embeddings[idx];start=0;out=[]
        for d in docs:
            out.append(round(float(np.max(sim[start:start+len(d)])),7));start+=len(d)
        result[uid]=out
        elapsed.append((time.perf_counter()-t)*1000);counts.append(len(flat))
    dig={}
    for fold in ('propose','select','test'):
        subset={i:v for i,v in result.items() if byid[i]['fold']==fold}
        dig[fold]=emit(root/(fold+'_dense.json.gz'),subset)
    # Cache vectors for the reader experiment only, never share conversation text.
    np.save(root/'features_bge.npy',embeddings,allow_pickle=False)
    (root/'feature_keys.json').write_text(json.dumps({digest(t):i for t,i in strings.items()}),'utf8')
    info=dict(texts=len(strings),tokens=model.tokens,views=sum(counts),seconds=round(t1-t0,2),top_ms=round(statistics.median(elapsed),4),
              device=model.dev,weight_bytes=(root/'encoder/model.safetensors').stat().st_size)
    stable(root/'dense_manifest.json',dict(plan=lock,folds=dig))
    (root/'dense_cost.json').write_text(json.dumps(info,indent=2),'utf8');print(info)
if __name__=='__main__':run(Path(sys.argv[1]),Path(sys.argv[2]) if len(sys.argv)>2 else ROOT)
