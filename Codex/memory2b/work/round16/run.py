from pathlib import Path
import sys,json,hashlib,time,os
folder=Path(__file__).resolve().parent
sys.path.insert(0,str(folder.parent/'round15'))
from experiment import read,save,sha,digest,device,low_priority,single_lock,P,T,R,cool,frozen,arload,before,after,compact,textids,torch,say,original,mount,apply
from core import as_batches,sort_batches
from safe_preview import conservative
from selector import select,join
def pack(rows):
    fields=('target','other','claim','sentences','lang')
    requests=[]; arm={}; seen={}; prompts={}
    for row in rows:
        q={k:row[k] for k in fields}
        uid=row['id']
        assert uid not in arm
        requests.append([uid,q]);arm[uid]={}
        for k in read(folder/'policy.json')['systems']:
            if k=='legacy':
                e,reason=conservative(q['claim'],join(q['sentences'],q['lang']),[[q['target']],[q['other']]])
                r={'e':e,'reason':reason['mode'],'fixed':None,'indices':None}
            else:r=select(q,k)
            if not r['fixed']:
                prompt=compact(dict(lang=q['lang'],h=q['claim'],e=r['e']))
                code=digest(prompt);prompts[code]=prompt;r['key']=code
            arm[uid][k]=r
    return requests,arm,prompts
def process():
    low_priority()
    frozen_code=read(folder/'freeze.json')
    for key in ('selector.py','policy.json','run.py'):
        assert frozen_code[key]==sha(folder/key)
    rows=[];raw_hash={}
    for file,n in [('zh',108),('en',108),('hard',72)]:
        f=folder/(file+'.json')
        v=json.loads(f.read_text(encoding='utf-8-sig'))
        assert len(v)==n and all(q['gold'] in ('T','F','U') for q in v)
        raw_hash[file]=sha(f);rows+=v
    requests,arms,prompts=pack(rows)
    assert len(arms)==288
    prior=read(folder.parent/'round15/plan.json')['config']
    weight=R/'tune/contrast_1214/epoch2.npz'
    assert sha(weight)==prior['adapter']
    lock=frozen(folder/'lock.json',dict(sources=raw_hash,freeze=sha(folder/'freeze.json'),weights=[prior['model'],prior['adapter']],requests=digest(requests),arms=digest(arms),prompts=digest(prompts),legacy=sha(T/'safe_preview.py'),focus=sha(T/'focus_runtime.py')))
    save(folder/'requests.json',requests);save(folder/'arms.json',arms);save(folder/'prompts.json',prompts)
    say('frozen',len(prompts),lock)
    with single_lock(P/'gpu.lock'):
        net=device();cool(net,.34)
        assert net.meta['hashes']['model-00000-of-00001.safetensors']==prior['model']
        head,params=mount(net,original(net),1214);apply(params,arload(weight))
        net.net.eval().requires_grad_(False);head.eval().requires_grad_(False)
        names=sorted(prompts)
        ids=[textids(net.tok,prompts[k]) for k in names]
        batches=sort_batches(ids,batch=12)
        results={}
        for j,ix in enumerate(batches):
            path=folder/'cache'/('%04d.json'%j)
            tag=digest([lock,[(names[i],ids[i]) for i in ix]])
            if not path.exists():
                t=before(net);x,m,last=as_batches(net,[ids[i] for i in ix])
                with torch.inference_mode():
                    hidden=net.net.model(input_ids=x,attention_mask=m,use_cache=False,return_dict=True).last_hidden_state[torch.arange(len(ix),device='cuda'),last].float()
                    scores=head(torch.nn.functional.normalize(hidden,dim=-1)*2048**.5)
                    assert torch.isfinite(scores).all()
                    vals=scores.cpu().tolist()
                after(net,t)
                save(path,dict(tag=tag,results={names[i]:dict(scores=s,tokens=len(ids[i]),hash=digest(ids[i])) for i,s in zip(ix,vals,strict=True)}))
            out=read(path);assert out['tag']==tag
            results.update(out['results'])
            if j%10==0:say('batch',j+1,len(batches))
        assert len(results)==len(prompts)
        save(folder/'inference.json',dict(lock=lock,model=net.meta,results=results))
        say('finished',len(results),sha(folder/'inference.json'))
if __name__=='__main__':process()
