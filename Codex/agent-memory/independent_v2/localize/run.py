"""Generate the score cache and seal actions before opening evaluation labels."""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import sys
from time import perf_counter_ns

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(BASE))
from bemula_plan import DATA, FILES, check, digest, jsonlines, sha, source, write
from text_embeddings import redact
from policy import BASELINES, POLICIES, decisions, focus

MODEL={"model.safetensors":"821d1aa69520101d6e0737f78a042ae25b19e5cb9160701909d10434f4aeb0ae",
       "tokenizer.json":"d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
       "config.json":"380e02c93f431831be65d99a4e7e5f67c133985bf2e77d9d4eba46847190bacc",
       "special_tokens_map.json":"3c3507f36dff57bce437223db3b3081d1e2b52ec3e56ee55438193ecb2c94dd6",
       "tokenizer_config.json":"a5c2e5a7b1a29a0702cd28c08a399b5ecc110c263009d17f7e3b415f25905fd8",
       "vocab.txt":"07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3"}
MODEL_NAME="cross-encoder/ms-marco-MiniLM-L6-v2"


def fingerprint():
    return dict(protocol=sha(HERE/"PROTOCOL.md"), source={name:sha(HERE/name) for name in
                ("run.py","policy.py","lexical_control.py","../text_embeddings.py","../bemula_plan.py")},
                dialogues=FILES["dialogues"], model=MODEL, model_name=MODEL_NAME,
                old_actions=sha(BASE/"text/actions.jsonl"), batch=128, length=256, methods=list(POLICIES+BASELINES))


class CrossEncoder:
    def __init__(self,model):
        os.environ.update(HF_HUB_OFFLINE="1",TOKENIZERS_PARALLELISM="false")
        check(all(sha(model/f)==h for f,h in MODEL.items()),"Unknown model")
        import torch
        import transformers
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self.t=torch
        self.tok=AutoTokenizer.from_pretrained(model,local_files_only=True)
        self.model=AutoModelForSequenceClassification.from_pretrained(model,local_files_only=True).cuda().half().eval()
        check(self.model.config.num_hidden_layers==6,"Wrong depth")
        self.config=dict(precision="fp16",device=torch.cuda.get_device_name(),
                         torch=str(torch.__version__),transformers=transformers.__version__)
        with torch.inference_mode():
            self.model(**self.tok(["request"],["statement"],return_tensors="pt").to("cuda"))
        torch.cuda.synchronize()

    def score(self,q,texts):
        scores=[]
        log=[]
        for start in range(0,len(texts),128):
            batch=texts[start:start+128]
            t=self.t
            t.cuda.synchronize()
            a=perf_counter_ns()
            encoded=self.tok([q]*len(batch),batch,padding=True,truncation=True,max_length=256,return_tensors="pt")
            n=int(encoded.attention_mask.sum())
            slots=encoded.attention_mask.numel()
            with t.inference_mode():
                out=self.model(**encoded.to("cuda")).logits.float().view(-1).cpu().tolist()
            t.cuda.synchronize()
            elapsed=perf_counter_ns()-a
            check(len(out)==len(batch) and all(map(math.isfinite,out)),"Cross encoder")
            scores+=out
            log.append(dict(rows=len(batch),tokens=n,padded=slots,ns=elapsed))
        return scores,log


def request_inputs(turns,requests,pos):
    ids=[i for i in range(pos) if i not in requests]
    docs=[turns[i] for i in ids]
    queries=dict(raw=turns[pos],focus=focus(turns[pos]))
    return dict(ids=ids,position=pos,input_hash=digest([pos,queries,ids,docs])),queries,docs


def generate(a):
    cache=a.output/"pairs"
    cache.mkdir(parents=True,exist_ok=True)
    frozen=fingerprint()
    path=a.output/"frozen.json"
    write(path,json.dumps(frozen,indent=2),path.exists())
    ce=None
    for n,instance in enumerate(source("dialogues",a.data)):
        if n>=a.stop:
            break
        file=cache/f"episode-{n:03d}.json"
        if file.exists():
            continue
        if ce is None:
            ce=CrossEncoder(a.model)
        turns,requests=redact(instance)
        pairs=[]
        for pos in requests:
            p,qs,docs=request_inputs(turns,requests,pos)
            for field in qs:
                p[field],p[field+"_usage"]=ce.score(qs[field],docs)
            pairs.append(p)
        tmp=file.with_suffix(".partial")
        write(tmp,json.dumps(dict(episode=n,metadata=ce.config,frozen=digest(frozen),pairs=pairs)),False)
        tmp.rename(file)
        if n<4 or (n+1)%5==0:
            print(n+1,flush=True)


def seal(a):
    frozen=fingerprint()
    cache=a.output/"pairs"
    check(json.loads((a.output/"frozen.json").read_text())==frozen,"Unknown protocol")
    check(len(list(cache.glob("episode-*.json")))==50,"Coverage")
    old=list(map(json.loads,(BASE/"text/actions.jsonl").read_text(encoding="utf8").splitlines()))
    actions=[]
    manifests=[]
    usage=Counter()
    configs=set()
    for n,(episode,entry) in enumerate(zip(source("dialogues",a.data),old,strict=True)):
        turns,requests=redact(episode)
        file=cache/f"episode-{n:03d}.json"
        data=json.loads(file.read_text())
        check(data["episode"]==n and data["frozen"]==digest(frozen) and
              entry["instance_id"]==episode["instance_id"],"Data drift")
        configs.add(digest(data["metadata"]))
        for pos,p in zip(requests,data["pairs"],strict=True):
            expected,qs,docs=request_inputs(turns,requests,pos)
            check(all(p[k]==v for k,v in expected.items()),"Prefix digest")
            for k in qs:
                logs=p[k+"_usage"]
                check(len(p[k])==len(docs) and all(map(math.isfinite,p[k])) and
                      [b["rows"] for b in logs]==[len(docs[i:i+128]) for i in range(0,len(docs),128)],
                      "Missing scores")
                for b in logs:
                    check(0<b["tokens"]<=b["padded"]<=256*b["rows"] and b["ns"]>0,"Invalid usage")
                    usage.update(b)
                    usage.update(batches=1)
        plans=decisions(turns,requests,data["pairs"])
        plans.update({k:entry["actions"][k] for k in BASELINES})
        for name,edits in plans.items():
            actions.append(dict(episode=n,method=name,edits=edits))
        manifests.append(sha(file))
    check(len(configs)==1 and len(manifests)==50 and len(actions)==50*len(frozen["methods"]),"Incomplete")
    path=a.output/"actions.jsonl"
    write(path,jsonlines(actions),a.verify)
    write(a.output/"seal.json",json.dumps(dict(frozen=digest(frozen),cache=manifests,usage=dict(usage),
          configuration=data["metadata"],actions=sha(path)),indent=2),a.verify)
    print(dict(usage),sha(path))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("generate","seal"))
    p.add_argument("--data",type=Path,default=DATA)
    p.add_argument("--model",type=Path,default=DATA.parent/"reranker")
    p.add_argument("--output",type=Path,default=HERE/"run")
    p.add_argument("--stop",type=int,default=50)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.mode=="generate":
        check(not a.verify,"Use seal --verify to replay decisions")
        generate(a)
    else:
        seal(a)
