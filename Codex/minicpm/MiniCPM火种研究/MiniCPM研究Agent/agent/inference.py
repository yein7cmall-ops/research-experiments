"""Optional local GPU reader with atomic batch checkpoints and no remote code."""
from .common import *
set_local(2)
import collections,subprocess,random,math,re,shutil,platform
def gpu_health():
    if not shutil.which('nvidia-smi'):return None
    try:
        p=subprocess.run(['nvidia-smi','--query-gpu=memory.free,temperature.gpu,utilization.gpu,power.draw','--format=csv,noheader,nounits'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=8)
        free,temp,util,w=[f.strip() for f in p.stdout.decode().splitlines()[0].split(',')]
        return dict(free_mb=int(free),temp=int(temp),util=int(util),watts=float(w))
    except Exception:return None
def model_info(path):
    path=Path(path);files=sorted([p for p in path.iterdir() if p.is_file() and (p.suffix in ('.json','.safetensors') or p.name in ('merges.txt','chat_template.jinja'))])
    return {f.name:sha(f) for f in files}
class ResourcesBusy(RuntimeError):pass
class Pause(Exception):pass
class Generator:
    def __init__(self,root,flavour,bnb=None,check=True):
        if bnb:sys.path.insert(0,str(Path(bnb).resolve()))
        import torch,transformers
        from transformers import AutoTokenizer,AutoModelForCausalLM
        torch.set_num_threads(2)
        if not torch.cuda.is_available():raise ResourcesBusy('GPU unavailable')
        memory=torch.cuda.mem_get_info()[0]//1048576
        if memory<(8150 if flavour=='7b' else 3200):raise ResourcesBusy('insufficient available memory')
        s=gpu_health()
        if s and s['temp']>=82:raise ResourcesBusy('GPU requires cooldown')
        self.base=Path(root);self.flavour=flavour
        self.meta=dict(device=torch.cuda.get_device_name(),torch=str(torch.__version__),transformers=transformers.__version__,
             flavour=flavour,precision='NF4/BF16' if flavour=='7b' else 'BF16',hashes=model_info(root) if check else {})
        self.tok=AutoTokenizer.from_pretrained(root,local_files_only=True,padding_side='left',trust_remote_code=False)
        extra={}
        if flavour=='7b':
            import bitsandbytes as bnb
            from transformers import BitsAndBytesConfig
            self.meta['bitsandbytes']=bnb.__version__
            extra['quantization_config']=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type='nf4',bnb_4bit_compute_dtype=torch.bfloat16)
        self.net=AutoModelForCausalLM.from_pretrained(root,device_map={'':0},local_files_only=True,dtype=torch.bfloat16,trust_remote_code=False,**extra).eval()
        self.cuda=torch;self.lastcheck=0
        print('loaded',flavour,self.meta['device'],round(torch.cuda.memory_allocated()/1024**3,2),flush=True)
    def render(self,messages):
        return self.tok.apply_chat_template(messages,tokenize=False,add_generation_prompt=True)
    def safe(self,hard_end):
        if check_stop(hard_end):raise Pause('time budget or user stop')
        if time.monotonic()-self.lastcheck>20:
            h=gpu_health();self.lastcheck=time.monotonic()
            if h and h['temp']>=85:raise ResourcesBusy('GPU temperature guard')
            self.health=h
    def generate(self,requests,limit):
        torch=self.cuda
        texts=[self.render(m) for m in requests]
        batch=self.tok(texts,padding=True,return_tensors='pt',add_special_tokens=False).to('cuda')
        if batch.input_ids.shape[1]+limit>int(self.net.config.max_position_embeddings):raise ValueError('input too long')
        torch.cuda.synchronize();start=time.perf_counter_ns()
        with torch.inference_mode():
            full=self.net.generate(**batch,max_new_tokens=limit,do_sample=False,pad_token_id=self.tok.pad_token_id,use_cache=True)
        out=full[:,batch.input_ids.shape[1]:].cpu();dt=time.perf_counter_ns()-start
        EOS=self.net.generation_config.eos_token_id
        if not isinstance(EOS,list):EOS=[EOS]
        result=[]
        for text,mask,seq in zip(texts,batch.attention_mask,out):
            seq=seq.tolist();length=next((i+1 for i,x in enumerate(seq) if x in EOS),len(seq))
            seq=seq[:length]
            result.append(dict(prompt_hash=hashlib.sha256(text.encode()).hexdigest(),tokens=int(mask.sum()),output=len(seq),
                       answer=self.tok.decode(seq,skip_special_tokens=True).strip(),capped=bool(length==limit and seq[-1] not in EOS),
                       batch=len(requests),elapsed_ns=dt,device_peak=int(torch.cuda.max_memory_allocated())))
        return result
def available_log(folder):
    known={}
    for f in sorted((folder/'batches').glob('*.json')):
        d=read(f)
        if digest(d['records'])!=d['digest']:raise ValueError('checkpoint content changed')
        for r in d['records']:
            if r['id'] in known:raise ValueError('duplicate record')
            known[r['id']]=r
    return known
def execute_batch(gen,entries,limit,dest,known,batch_number):
    try:
        rr=gen.generate([msgs for k,msgs in entries],limit)
    except gen.cuda.OutOfMemoryError:
        gen.cuda.empty_cache()
        if len(entries)==1:raise ResourcesBusy('cannot fit even one request')
        i=len(entries)//2
        for part in (entries[:i],entries[i:]):execute_batch(gen,part,limit,dest,known,batch_number)
        return
    shard=[dict(id=k,batch_id=batch_number[0],**x) for (k,_),x in zip(entries,rr,strict=True)]
    save(dest/'batches'/('%07d.json'%batch_number[0]),dict(records=shard,digest=digest(shard),when=now()))
    batch_number[0]+=1
    known.update({r['id']:r for r in shard})
def run_jobs(gen,requests,folder,limit,batch,stop_at,additional=None,progress=None):
    folder.mkdir(parents=True,exist_ok=True)
    with single_lock(folder/'worker.lock'):
        known=available_log(folder)
        ids=[r[0] for r in requests]
        if len(ids)!=len(set(ids)) or not set(known)<=set(ids):raise ValueError('mismatched workload')
        meta=dict(model=gen.meta,limit=limit,requested_batch=batch,workload=digest(requests),code=sha(Path(__file__)),details=additional or {})
        cfg=folder/'settings.json'
        if cfg.exists():
            if read(cfg)!=meta:raise RuntimeError('changed workload, model or environment')
        else:save(cfg,meta)
        todo=[(k,v) for k,v in requests if k not in known]
        # Order predetermined by length buckets, and a stable shuffle. No answer-based scheduling.
        todo.sort(key=lambda z:(len(z[1][-1]['content']),z[0]))
        groups=[todo[i:i+batch] for i in range(0,len(todo),batch)]
        random.Random(219).shuffle(groups)
        begin=time.monotonic();initial=len(known);idx=[max([int(r['batch_id']) for r in known.values()]+[-1])+1];prev=0
        for n,entries in enumerate(groups):
            gen.safe(stop_at)
            execute_batch(gen,entries,limit,folder,known,idx)
            elapsed=max(.001,time.monotonic()-begin);rate=(len(known)-initial)/elapsed
            if time.monotonic()-prev>=6 or n+1==len(groups):
                status=dict(pid=os.getpid(),updated=now(),completed=len(known),total=len(requests),segment_seconds=round(elapsed,3),
                      per_second=round(rate,4),remaining_s=round((len(requests)-len(known))/rate),gpu=getattr(gen,'health',None))
                save(folder/'status.json',status);prev=time.monotonic()
                if progress:progress(status)
                print(now(),folder.name,len(known),len(requests),'eta_s',status['remaining_s'],flush=True)
        assert set(known)==set(ids)
        for k,msg in requests:
            if known[k]['prompt_hash']!=hashlib.sha256(gen.render(msg).encode()).hexdigest():raise ValueError('wrong prompt')
        write_rows(folder/'responses.jsonl.gz',[known[k] for k in ids])
        save(folder/'complete.json',dict(n=len(ids),unique=len(known),finish=now(),settings=sha(cfg),hash=sha(folder/'responses.jsonl.gz')))
        return known

