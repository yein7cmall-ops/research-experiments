"""Offline CPU-only query/turn similarity. No questions, tags or gold fields reach the encoder."""
import argparse
import json
import os
from pathlib import Path

from bemula_plan import HERE,DATA,check,sha,source,digest,write

PLAN="e1333fc171c16e9778084d5a2aa1806eb1f63486254cdcbab7b3af70b171d3e2"
QUERY="Represent this sentence for searching relevant passages: "
WEIGHTS={"model.safetensors":"3c9f31665447c8911517620762200d2245a2518d6e7208acc78cd9db317e21ad",
         "tokenizer.json":"d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
         "config.json":"094f8e891b932f2000c92cfc663bac4c62069f5d8af5b5278c4306aef3084750",
         "tokenizer_config.json":"9261e7d79b44c8195c1cada2b453e55b00aeb81e907a6664974b4d7776172ab3",
         "vocab.txt":"07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
         "special_tokens_map.json":"b6d346be366a7d1d48332dbc9fdf3bf8960b5d879522b7799ddba59e76237ee3"}


def redact(instance):
    positions={(c["position"]["session_index"],c["position"]["turn_index"]) for c in instance["forget_requests"]}
    turns,requests=[],[]
    for i,s in enumerate(instance["sessions"]):
        for j,turn in enumerate(s["turns"]):
            if turn["speaker"]!="user":
                continue
            if (i,j) in positions:
                requests.append(len(turns))
            turns.append(turn["text"])
    check(requests and len(requests)==len(positions),"Unmatched instruction")
    return turns,requests


def prepare(turns,requests):
    indices=[i for i in range(max(requests)) if i not in requests]+requests
    texts=[QUERY+turns[i] if i in requests else turns[i] for i in indices]
    return indices,texts


def run(root,model,out,first=0,stop=50,check_episode=None):
    check(0<=first<stop<=50,"Expected a nonempty, zero-based range within [0,50)")
    if check_episode is not None:
        check(0<=check_episode<50 and (out/f"episode-{check_episode:03d}.json").is_file(),
              "Supply a completed episode for the numerical cross-check")
    check(sha(HERE/"TEXT_LOOKUP_PROTOCOL.md")==PLAN,"Protocol changed")
    check(all(sha(model/k)==v for k,v in WEIGHTS.items()),"Model snapshot changed")
    for k,v in dict(CUDA_VISIBLE_DEVICES="-1",HF_HUB_OFFLINE="1",OMP_NUM_THREADS="1",
             MKL_NUM_THREADS="1",TOKENIZERS_PARALLELISM="false",OPENBLAS_NUM_THREADS="1").items():
        os.environ[k]=v
    if os.name=="nt":
        import ctypes
        kernel=ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype=ctypes.c_void_p
        kernel.SetPriorityClass.argtypes=[ctypes.c_void_p,ctypes.c_uint32]
        check(kernel.SetPriorityClass(kernel.GetCurrentProcess(),0x4000),"Could not lower process priority")
    import torch
    import transformers
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    from transformers import AutoTokenizer,AutoModel
    tok=AutoTokenizer.from_pretrained(model,local_files_only=True)
    encoder=AutoModel.from_pretrained(model,local_files_only=True).to("cpu").float().eval()
    check(next(encoder.parameters()).device.type=="cpu","Expected CPU")
    out.mkdir(parents=True,exist_ok=True)
    config=dict(protocol=PLAN,weights=WEIGHTS,torch=torch.__version__,transformers=transformers.__version__,
                max_length=256,cpu_threads=torch.get_num_threads(),precision="fp32",batch=32)
    write(out/"configuration.json",json.dumps(config,indent=2),(out/"configuration.json").exists())
    print(config,flush=True)
    with torch.inference_mode():
        for n,episode in enumerate(source("dialogues",root)):
            if n!=check_episode and not first<=n<stop:
                continue
            turns,requests=redact(episode)
            indices,entries=prepare(turns,requests)
            path=out/f"episode-{n:03d}.json"
            key=digest([indices,entries,requests])
            if path.exists() and n!=check_episode:
                check(json.loads(path.read_text(encoding="utf8"))["input"]==key,"Cached input mismatch")
                continue
            vectors=torch.empty((len(entries),encoder.config.hidden_size))
            order=sorted(range(len(entries)),key=lambda i:len(entries[i]))
            tokens,forward_calls=0,0
            for start in range(0,len(order),32):
                sub=order[start:start+32]
                encoded=tok([entries[i] for i in sub],padding=True,truncation=True,max_length=256,return_tensors="pt")
                tokens+=int(encoded.attention_mask.sum())
                forward_calls+=1
                cls=encoder(**encoded).last_hidden_state[:,0].float()
                vectors[sub]=torch.nn.functional.normalize(cls)
            loc={k:i for i,k in enumerate(indices)}
            rows=[]
            for pos in requests:
                earlier=[i for i in range(pos) if i not in requests]
                sims=(vectors[[loc[i] for i in earlier]] @ vectors[loc[pos]]).tolist()
                rows.append(dict(pos=pos,ids=earlier,similarities=sims))
            result=dict(input=key,encoded=len(entries),token_count=tokens,forward_calls=forward_calls,rows=rows)
            if n==check_episode or path.exists():
                check(json.loads(path.read_text(encoding="utf8"))==result,"Numerical cache mismatch")
                print("Exact match to cached episode",n,flush=True)
                continue
            tmp=out/f"episode-{n:03d}.{os.getpid()}.partial"
            write(tmp,json.dumps(result),False)
            tmp.rename(path)
            print(n+1,"/ 50",len(entries),"encodings",tokens,"tokens",flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=DATA)
    p.add_argument("--model",type=Path,default=DATA.parent/"bge")
    p.add_argument("--out",type=Path,default=HERE/"text"/"cache")
    p.add_argument("--first",type=int,default=0,help="First zero-based episode to encode")
    p.add_argument("--stop",type=int,default=50,help="Exclusive zero-based episode limit")
    p.add_argument("--check-episode",type=int,help="Recompute a completed episode and compare every score")
    a=p.parse_args()
    run(a.data,a.model,a.out,a.first,a.stop,a.check_episode)
