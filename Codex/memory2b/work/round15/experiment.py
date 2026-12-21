"""Run label-free paired inference on the fixed memory and tracking inputs."""
from pathlib import Path
import sys, time, json, os, gc
root=Path(__file__).resolve().parent
work=root.parent
project=(work/'../../../2026-12-12/mimoai-v3-20-agent-12-28').resolve()
sys.path.insert(0,str(work))
sys.path.insert(0,str(work/'depth'))
sys.path.insert(0,str(project/'work/renew/third'))
from lab import (MODEL2_SHA, P,T,R,CLS,save,read,sha,digest,say,low_priority,single_lock,
                 before,after,device,cool,arload,compact,full,ls,textids,frozen)
import torch, numpy as np
from tune import mount,apply,original
from better_reader import number_rule
from run_diagnostic import run_one
import handoff

def all_requests():
    assert sha(work/'probe_input.json')=='62304f5e6dfdae56b606ae44e091aa26599a40f6e3be0e5edda4182e3750c583'
    data=read(work/'probe_input.json')
    for row in data:
        group=row['case'][0]
        row['form']='fields' if group in 'DF' else 'pair' if group=='E' else 'simple'
    questions=read(work/'questions.json')
    assert sha(work/'questions.json')==read(work/'design.json')['config']['questions']
    public={f'I{i}':x for i,x in enumerate(questions['I'],1)}
    return data,public

def wrapped(network,weights,head,rows,public,tag,cache_root):
    # Same request parser and same exact cutoff in every arm. Also save historical native 1.0 logit cutoff.
    native=ls(network,['True','False','Unknown'])
    cache={}
    def compute(pair,style):
        prompt=full(pair) if style=='native' else compact(pair)
        ids=textids(network.tok,prompt)
        code=digest(ids)
        if code not in cache:
            path=cache_root/tag/(code+'.json')
            if not path.exists():
                tick=before(network)
                x=torch.tensor([ids],device='cuda')
                with torch.inference_mode():
                    hidden=network.net.model(input_ids=x,attention_mask=torch.ones_like(x),use_cache=False,return_dict=True).last_hidden_state[0,-1].float()
                    word=(hidden@native.T).reshape(3,2).logsumexp(-1)
                    normalized=torch.nn.functional.normalize(hidden,dim=-1)*2048**.5
                    learned=head(normalized)
                    assert torch.isfinite(word).all() and torch.isfinite(learned).all()
                    record={'words':word.cpu().tolist(),'head':learned.cpu().tolist(),'tokens':len(ids),'id':code}
                after(network,tick)
                save(path,record)
            record=read(path);assert record['id']==code
            cache[code]=record
            if len(cache)%80==0:say('semantic prompts',tag,len(cache))
        return cache[code]

    predictions={}
    for mode,style,reading in [('native','native','words'),('trained_head','compact','head'),('legacy_gate','native','words')]:
        def resolve(pair,allow_numbers=True):
            rule=number_rule(pair['h'],pair['e']) if allow_numbers else None
            if rule:return dict(relation=rule['relation'],allowed=True,method='decimal',tokens=0)
            output=compute(pair,style)
            scores=output[reading]
            z=torch.tensor(scores,dtype=torch.float64)
            top,idx=(z if mode=='legacy_gate' else z.softmax(-1)).topk(2)
            gap=float(top[0]-top[1])
            return dict(relation=CLS[int(idx[0])],allowed=gap>=(1 if mode=='legacy_gate' else .10),gap=gap,
                tokens=output['tokens'],scores=scores,method=reading,hash=output['id'],weights=weights)
        memory={row['case']:run_one(row,'routed',resolve) for row in rows}
        for k,pair in public.items():
            record=resolve(pair,False)
            memory[k]=dict(answer=dict(relation='TFU'[CLS.index(record['relation'])]),reader=record)
        assert len(memory)==288
        predictions[mode]=memory
    save(root/(tag+'_predictions.json'),dict(arms=predictions,unique=len(cache),weights=weights))
    say('sealed',tag,sha(root/(tag+'_predictions.json')))

def go():
    low_priority()
    rows,public=all_requests()
    old=read(work/'depth/natural_lock.json')['config']
    jobs=work/'depth/natural_inputs.json'
    assert sha(jobs)==old['hashes'][jobs.name]
    adapter=R/'tune/contrast_1214/epoch2.npz'
    assert sha(adapter)=='c23a6ff48dce089720ccb6a8aaed78c501117f8e725dc4a0ca9aef30c015a514'
    key=MODEL2_SHA['model-00000-of-00001.safetensors']
    protocol=frozen(root/'plan.json',dict(code=sha(__file__),source=sha(work/'run_diagnostic.py'),runner=sha(work/'depth/handoff.py'),
        model=key,adapter=sha(adapter),requests=sha(work/'probe_input.json'),old=sha(work/'questions.json'),handoff=sha(jobs),
        readout='2x2. Native explicit labels with original LM head, compact with trained head. Routed parser and 0.10 probability gap for writes in both. Extra sensitivity: native raw logit gap 1.0. NLI argmax without calculator. Natural handoff uses original LM readout and exact saved choices, all tasks fixed.'))
    with single_lock(P/'gpu.lock'):
        net=device();cool(net,.29)
        assert net.meta['hashes']['model-00000-of-00001.safetensors']==key
        save(root/'environment.json',net.meta)
        params=arload(adapter)
        head=torch.nn.Linear(2048,3,device='cuda',dtype=torch.float32)
        head.load_state_dict({k:torch.from_numpy(params['head.'+k]) for k in ['weight','bias']})
        head.eval().requires_grad_(False)
        for tag in ('base','lora'):
            if tag=='lora':
                orig=original(net)
                head,trainable=mount(net,orig,1214)
                apply(trainable,params)
                assert sum(p.numel() for p in trainable.values())==620547
                net.net.eval().requires_grad_(False)
                head.eval().requires_grad_(False)
            wrapped(net,key if tag=='base' else sha(adapter),head,rows,public,tag,root/'parts')
        handoff.here=root
        tasks=read(jobs)
        outputs=handoff.evaluate(net,tasks,'adapter')
        save(root/'handoff_lora.json',dict(results=outputs,plan=protocol))
        say('complete',len(outputs),sha(root/'handoff_lora.json'))
if __name__=='__main__':go()
