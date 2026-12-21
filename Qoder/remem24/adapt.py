"""R02: update Q/V routing inside a frozen LM with matched counterexamples, not decision voting.
Usage: py -3.12 adapt.py fit JOB [--teach] or adapt.py predict JOB INPUT... --out PATH.
Only synthetic train rows are exposed to training; no benchmark paths in fitting.
"""
import os,sys,json,time,random,math,argparse,hashlib,io
from pathlib import Path
import numpy as np
import torch as t
from torch import nn
from torch.nn import functional as F
import transformers
from highdim import tokenize
from worker import load,stable,sha,dump
import telemetry

SEED=31445
STOP=1797624635

def root2():
    sys.path.insert(0,str(Path.home()/'Documents/Codex/2026-12-15/workbuddy/outputs/拾忆2B'))
    from memory2b.local import find_model,BASE_DIGEST,file_hash
    root=find_model();assert file_hash(root/'model-00000-of-00001.safetensors')==BASE_DIGEST
    return root

class Update(nn.Module):
    def __init__(self,orig,rank=12):
        super().__init__();self.orig=orig
        self.a=nn.Linear(orig.in_features,rank,bias=False,device='cuda',dtype=t.float32)
        self.b=nn.Linear(rank,orig.out_features,bias=False,device='cuda',dtype=t.float32)
        nn.init.zeros_(self.b.weight)
    def forward(self,x):
        return self.orig(x)+(self.b(self.a(x.float()))*2).to(x.dtype)

class Task(nn.Module):
    def __init__(self):
        super().__init__();root=root2();self.tok=transformers.AutoTokenizer.from_pretrained(root,local_files_only=True)
        self.net=transformers.AutoModelForCausalLM.from_pretrained(root,local_files_only=True,device_map={'':0},dtype=t.bfloat16,attn_implementation='sdpa').eval().requires_grad_(False)
        for layer in self.net.model.layers[-16:]:
            for nm in ('q_proj','v_proj'):setattr(layer.self_attn,nm,Update(getattr(layer.self_attn,nm)))
        self.pad=self.tok.pad_token_id or self.tok.eos_token_id
        ids=[self.tok.encode(x,add_special_tokens=False) for x in 'ABC'];assert all(len(z)==1 for z in ids)
        self.register_buffer('rows',self.net.lm_head.weight[[z[0] for z in ids]].detach().float())
    def data(self,rows):
        return [(r['id'],i,tokenize(self.tok,r['question'],m)[0])for r in rows for i,m in enumerate(r['memories'])]
    def forward(self,batch):
        lens=t.tensor([len(x[2]) for x in batch],device='cuda');w=max(len(x[2]) for x in batch)
        x=t.tensor([tok+[self.pad]*(w-len(tok)) for _,_,tok in batch],device='cuda')
        mask=(t.arange(w,device='cuda')[None,:]<lens[:,None]).long()
        h=self.net.model(input_ids=x,attention_mask=mask,use_cache=False,return_dict=True).last_hidden_state
        return F.linear(h[t.arange(len(batch),device='cuda'),lens-1].float(),self.rows)
    def adapters(self):return {k:p for k,p in self.named_parameters() if p.requires_grad}
    def restore(self,path):
        with np.load(path,allow_pickle=False) as d:
            assert set(d)==set(self.adapters())
            with t.no_grad():
                for name,w in self.adapters().items(): w.copy_(t.from_numpy(d[name]))


def train_data(extra):
    paths=[Path('train_dev/train_'+variant+'.jsonl') for variant in ['explicit','implicit']]
    rows=sum([load(f) for f in paths],[])
    # The key file contains both partitions. Keep only keys belonging to the train input IDs.
    inputs={r['id'] for r in rows};k={uid:y for uid,y in json.loads(Path('train_dev/key.json').read_bytes()).items() if uid in inputs and y['split'].startswith('train_')}
    if extra:
        ext=load(Path('teach.jsonl'));g=json.loads(Path('private/teach_key.json').read_bytes());assert {x['id'] for x in ext}==set(g) and not inputs&set(g)
        rows+=ext;k.update(g)
    assert len(rows)==len(k)==len({r['id'] for r in rows}) and all(len(x['memories'])==1 for x in rows)
    return rows,{uid:'ABC'.index(y['labels']) for uid,y in k.items()}

def predict(net,rows,out):
    net.eval();examples=sorted(net.data(rows),key=lambda x:len(x[2]));pack={x['id']:['?']*len(x['memories']) for x in rows}; assert len(pack)==len(rows)
    start=time.monotonic();i=0
    with t.inference_mode():
        while i<len(examples):
            if time.time()>=STOP-90: raise TimeoutError('deadline')
            j=i+1
            while j<len(examples) and j-i<16 and (j+1-i)*len(examples[j][2])<=3300:j+=1
            z=net(examples[i:j]);assert t.isfinite(z).all()
            for (key,n,_),pred in zip(examples[i:j],z.argmax(-1).tolist(),strict=True):pack[key][n]='ABC'[pred]
            i=j
    stable(out,b''.join(dump(dict(id=k,pred=''.join(v)))for k,v in sorted(pack.items())))
    print('PREDICTED',out,len(pack),round(time.monotonic()-start,1),sha(out.read_bytes()),flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('op',choices=['fit','predict']);p.add_argument('job');p.add_argument('files',nargs='*');p.add_argument('--teach',action='store_true');p.add_argument('--out',type=Path);a=p.parse_args()
    assert a.job.isidentifier() and time.time()<STOP-90
    d=Path('runs')/a.job;d.mkdir(parents=True,exist_ok=True);t.manual_seed(SEED);rng=random.Random(SEED);state={'job':a.job,'phase':'load'}
    lockfiles={f:sha(Path(f).read_bytes())for f in ('adapt.py','methods.py','highdim.py','worker.py')};stop=telemetry.start(d/'adapter_gpu.jsonl',lambda:dict(state))
    try:
        net=Task();params=list(net.adapters().values());print('TRAINABLE',sum(p.numel() for p in params),flush=True)
        if a.op=='predict':
            assert a.files and a.out and not a.teach and json.loads((d/'design.json').read_bytes())['code']==lockfiles
            assert sha((d/'best.npz').read_bytes())==json.loads((d/'seal.json').read_bytes())['weights']
            net.restore(d/'best.npz');state['phase']='inference';predict(net,sum((load(Path(x))for x in a.files),[]),a.out);return
        assert not a.files and not a.out
        rows,y=train_data(a.teach);epochs=3; micro=4; step=12;lr=1.5e-4
        lock=dict(code=lockfiles,examples=len(rows),input_hash=sha(dump(rows)),label_hash=sha(dump(y)),seed=SEED,lr=lr,micro=micro,step=step,epochs=epochs,torch=t.__version__,transformers=transformers.__version__,objective='single supervised Q/V adapter last 16 layers, CE + label smoothing .04, final epoch fixed')
        stable(d/'design.json',dump(lock)); opt=t.optim.AdamW(params,lr=lr,weight_decay=.01);items=net.data(rows)
        steps=math.ceil(len(items)/step)*epochs; t0=time.monotonic();s=0
        resume=d/'latest.pt';first=0
        if resume.exists():
            data=t.load(resume,map_location='cpu',weights_only=True);assert data['lock']==sha(dump(lock));opt.load_state_dict(data['opt']);first=data['next'];rng.setstate(data['rng']);s=data['step'];net.restore(d/data['path'])
        for epoch in range(first,epochs):
            todo=items.copy();rng.shuffle(todo);correct=0;losses=[]
            for i in range(0,len(todo),step):
                if time.time()>=STOP-90:raise TimeoutError('deadline')
                group=todo[i:i+step];opt.zero_grad(set_to_none=True)
                for j in range(0,len(group),micro):
                    sub=group[j:j+micro];truth=t.tensor([y[x[0]]for x in sub],device='cuda');logits=net(sub);loss=F.cross_entropy(logits,truth,reduction='sum',label_smoothing=.04)/len(group)
                    if not t.isfinite(loss):raise ArithmeticError('invalid loss')
                    correct+=int((logits.detach().argmax(-1)==truth).sum());losses.append(loss.item());loss.backward()
                t.nn.utils.clip_grad_norm_(params,1.0,error_if_nonfinite=True);s+=1
                for pg in opt.param_groups:pg['lr']=lr*min(1,s/4)*(.15+.85*.5*(1+math.cos(math.pi*s/steps)))
                opt.step();state.update(phase='train',step=s,total=steps,epoch=epoch+1,peak_GiB=round(t.cuda.max_memory_allocated()/2**30,3),elapsed=round(time.monotonic()-t0,2))
                if s%6==0 or s==1:print(state,flush=True)
            buf=io.BytesIO(); np.savez(buf,**{k:v.detach().cpu().numpy()for k,v in net.adapters().items()});fn=f'e{epoch+1}.npz' if epoch+1<epochs else 'best.npz';stable(d/fn,buf.getvalue())
            temp=d/'latest.part';t.save(dict(lock=sha(dump(lock)),opt=opt.state_dict(),next=epoch+1,rng=rng.getstate(),step=s,path=fn),temp);temp.replace(resume)
            print('train only',epoch+1,correct,len(items),round(sum(losses)/math.ceil(len(items)/step),3),flush=True)
        stable(d/'seal.json',dump(dict(training=sha(dump(lock)),weights=sha((d/'best.npz').read_bytes()))))
        state.update(phase='development');predict(net,sum((load(Path('train_dev/dev_'+m+'.jsonl')) for m in ['explicit','implicit']),[]),d/'dev.jsonl')
    finally:stop()

if __name__=='__main__': main()
