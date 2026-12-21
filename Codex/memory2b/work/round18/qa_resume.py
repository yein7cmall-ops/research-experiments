"""Greedy local QA with cached, sealed generations. No outside services."""
from pathlib import Path
import sys,json,hashlib,time,os,subprocess,shutil,math
from extract import ROOT,DATA_HASH,get,sha,stable,salt
from passages import top,pack,prompt
from memory2b import MiniCPM
from memory2b.local import BASE_DIGEST
def requests(src,dest):
    assert sha(src)==DATA_HASH
    data=json.loads(src.read_text('utf8'))
    metrics=get(dest/'recall_results.json')['test'];order={z['id']:z for z in metrics}
    assert len(order)==350
    answered=sorted([x for x in data if x['question_id'] in order],key=lambda x:salt(x['question_id']))
    absent=sorted([x for x in data if x['question_id'].endswith('_abs')],key=lambda x:salt(x['question_id']))
    assert len(answered)==350 and len(absent)==30
    for x in answered+absent:
        q=x['question'];uid=x['question_id'];ss=x['haystack_sessions'];dates=x['haystack_dates'];dt=x['question_date']
        if uid in order:idx={k:[n-1 for n in order[uid]['arms'][k]['top5']] for k in ('base','selected')}
        else:idx=top(q,ss)
        ctx={'empty':''}
        for arm in ('base','selected'):ctx[arm]=pack(q,ss,dates,idx[arm])
        # Diagnostic only. Explicit access to annotated turns limited to this block.
        oracle=[];od=[]
        if uid in order:
            for i,s in enumerate(ss):
                if x['haystack_session_ids'][i] not in x['answer_session_ids']:continue
                m=[t for t in s if t.get('has_answer',False)]
                oracle.append(m or s);od.append(dates[i])
        ctx['oracle']=pack(q,oracle,od,list(range(len(oracle))))
        yield uid,{k:prompt(q,dt,x) for k,x in ctx.items()}
def digest(o):return hashlib.sha256(json.dumps(o,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def throttle():
    if not shutil.which('nvidia-smi'):return
    s=subprocess.run(['nvidia-smi','--query-gpu=temperature.gpu','--format=csv,noheader,nounits'],capture_output=True,text=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:t=int(s.stdout.splitlines()[0])
    except (IndexError,ValueError):return
    if t>=85:time.sleep(7)
    elif t>=80:time.sleep(1.0)
def main(src,dest):
    lock=stable(dest/'qa_lock.json',dict(files={k:sha(dest/k) for k in ['qa_plan.json','qa_score.py','passages.py','qa_run.py','recall_results.json','ranking.json','memory2b/local.py']},model=BASE_DIGEST,source=DATA_HASH))
    original=get(dest/'qa_lock.json');assert sha(dest/'qa_run.py')==original['files']['qa_run.py']
    amend=stable(dest/'qa_resume.json',dict(original=lock,driver=sha(__file__),reason='Preserve saved generations. Resume with smaller batches to reduce peak GPU allocation. Same prompts, checkpoint, greedy decoding and score.',completed=len(list((dest/'qa_cache').glob('*.json')))) if not (dest/'qa_resume.json').exists() else get(dest/'qa_resume.json')|{'driver':sha(__file__),'original':lock})
    folder=dest/'qa_cache';folder.mkdir(exist_ok=True)
    if os.name=='nt':
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),0x00004000)
    net=MiniCPM().start();tok=net.tok;t=net.t
    for block in net.switches:block.enabled=False
    assert net.dev=='cuda'
    prompts={};mapping={};arr=[]
    for i,(uid,r) in enumerate(requests(src,dest),1):
        mapping[uid]={}
        for arm,msg in r.items():
            k=digest(msg);mapping[uid][arm]=k
            if k not in prompts:prompts[k]=msg;arr.append(k)
    print('prompts',len(prompts),'logical arms',len(mapping)*4,flush=True)
    cache=[];found={}
    for k in arr:
        p=folder/(k+'.json')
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
            if (dest/'STOP_QA2').exists():raise InterruptedError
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
    stable(dest/'qa_raw.json',dict(rows=rows,lock=lock,amend=amend,unique=len(mapping) and len(found)));print('sealed',len(rows),len(found),flush=True)
if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]) if len(sys.argv)>2 else ROOT)
