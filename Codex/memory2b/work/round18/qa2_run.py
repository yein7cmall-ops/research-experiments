from qa_run import throttle,digest
from memory2b import MiniCPM
from extract import get,stable,sha,ROOT
import os,sys,time
def main(dest):
    for k,h in get(dest/'qa2_lock.json').items():assert h==sha(dest/k)
    lock=sha(dest/'qa2_lock.json')
    folder=dest/'qa2_cache';folder.mkdir(exist_ok=True)
    if os.name=='nt':
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),0x00004000)
    prompts=get(dest/'qa2_prompts.json')
    for k,msg in prompts.items():assert k==digest(msg)
    arr=list(prompts);mapping={k:x['keys'] for k,x in get(dest/'qa2_route.json').items()}
    net=MiniCPM().start();tok=net.tok;t=net.t
    for block in net.switches:block.enabled=False
    assert net.dev=='cuda'
    cache=[];found={}
    for k in arr:
        orig=dest/'qa_cache'/(k+'.json')
        p=folder/(k+'.json')
        if orig.exists():
            d=get(orig);assert d['lock']==sha(dest/'qa_lock.json') and d['id']==k;found[k]=d['value'];continue
        if p.exists():
            d=get(p);assert d['lock']==lock and d['id']==k;found[k]=d['value'];continue
        text=tok.apply_chat_template(prompts[k],tokenize=False,add_generation_prompt=True,enable_thinking=False)
        ids=tok.encode(text,add_special_tokens=False)
        if len(ids)>2910:
            # Keep both instruction and final question intact in unusually token-dense excerpts.
            ids=ids[:2630]+ids[-280:]
        cache.append((k,ids))
    cache.sort(key=lambda x:len(x[1]));print('remaining',len(cache),'max',max([len(x[1]) for x in cache] or [0]))
    eos=net.net.generation_config.eos_token_id
    eos=set(eos if isinstance(eos,list) else [eos])
    pad=tok.pad_token_id
    clock=time.monotonic();step=0;pos=0
    with t.inference_mode():
        while pos<len(cache):
            if (dest/'STOP_QA3').exists():raise InterruptedError
            if step%8==0:throttle()
            size=min(2,len(cache)-pos)
            while size>1 and size*len(cache[pos+size-1][1])>2600:size-=1
            current=cache[pos:pos+size];width=max(len(ids) for _,ids in current)
            X=t.tensor([[pad]*(width-len(z))+z for _,z in current],device=net.dev)
            mask=t.tensor([[0]*(width-len(z))+[1]*len(z) for _,z in current],device=net.dev)
            y=net.net.generate(input_ids=X,attention_mask=mask,max_new_tokens=40,do_sample=False,use_cache=True,
                     pad_token_id=pad,temperature=None,top_p=None,top_k=None)
            for (k,ids),seq in zip(current,y[:,width:].cpu().tolist(),strict=True):
                end=next((j+1 for j,v in enumerate(seq) if v in eos),len(seq))
                body=seq[:end]
                res=dict(text=tok.decode(body,skip_special_tokens=True).strip(),input=len(ids),output=len(body),capped=len(body)==40 and body[-1] not in eos)
                stable(folder/(k+'.json'),dict(lock=lock,id=k,value=res))
                found[k]=res
            pos+=size;step+=1;del X,mask,y;time.sleep(.18)
            if step%6==0:t.cuda.empty_cache()
            if step%20==0:print('steps',step,'prompts',pos,'/',len(cache),'elapsed',round(time.monotonic()-clock),flush=True)
    rows={u:{arm:found[k] for arm,k in ids.items()} for u,ids in mapping.items()}
    stable(dest/'qa2_raw.json',dict(rows=rows,lock=lock,unique=len(mapping) and len(found)));print('sealed',len(rows),len(found),flush=True)
if __name__=='__main__':main(ROOT)
