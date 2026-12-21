"""Offline Qwen inference. This entry point takes prompts and their digests only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from statistics import median

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"src"))
from event_protocol import EventLogger,load_events
from model_client import Qwen


def check(ok,label):
    if not ok:
        raise ValueError(label)


def queue_items(path):
    queues={"4c27c642ae451ffe0f4b85fe23df1fc116a9abfef1ac1b2e85b02b0965a5bc9f":874,
            "6cc6388466aaecd0672b064a46977747ae663893ed1517efaead31856caf4f04":4}
    target=queues.get(hashlib.sha256(path.read_bytes()).hexdigest())
    check(target is not None,"Wrong prompt queue")
    tasks=list(map(json.loads,path.read_text(encoding="utf8").splitlines()))
    check(len(tasks)==len({t["sha256"] for t in tasks})==target,"Coverage failed")
    for row in tasks:
        text=json.dumps(row["messages"],separators=(",",":"),sort_keys=True,ensure_ascii=False)
        check(set(row)=={"messages","sha256"} and hashlib.sha256(text.encode()).hexdigest()==row["sha256"],"Hash")
        check([m["role"] for m in row["messages"]]==["system","user"] and
              all(set(m)=={"role","content"} for m in row["messages"]),"Unexpected fields")
    return tasks


def validate_batch(path,position,keys):
    ev=load_events(path)
    check([e["event_type"] for e in ev]==["benchmark.started","model.configuration",
          "model.call.started","model.call.completed"]+["answer.generated"]*len(keys)+["benchmark.completed"],
          "Batch order")
    h,c,begin,end=[e["payload"] for e in ev[:4]]
    check(h=={"position":position,"prompts":keys} and ev[-1]["payload"]=={"n":len(keys)},"Batch coverage")
    check(c["model"]=="Qwen2.5-7B-Instruct" and c["quantization"]=="NF4" and c["decoding"]=="greedy","Config")
    check(end["batch_size"]==len(keys) and end["max_new_tokens"]==32 and
          end["operation_id"]==begin["operation_id"] and end["model"]==c["model"],"Call count")
    check([e["payload"]["prompt"] for e in ev[4:-1]]==keys,"Prompt changed")
    return ev


def run(a):
    os.environ["HF_HUB_OFFLINE"]="1"
    tasks=queue_items(a.queue)
    if a.token_lengths:
        from transformers import AutoTokenizer
        tok=AutoTokenizer.from_pretrained(a.model,local_files_only=True,padding_side="left")
        texts=[tok.apply_chat_template(t["messages"],tokenize=False,add_generation_prompt=True) for t in tasks]
        lengths=sorted(map(len,tok(texts,padding=False,add_special_tokens=False)["input_ids"]))
        print(dict(n=len(tasks),total=sum(lengths),median=median(lengths),longest=lengths[-1],
                   p95=lengths[int(.95*len(lengths))]))
        return
    a.out.mkdir(exist_ok=True,parents=True)
    model=None
    for start in range(0,len(tasks),2):
        if a.limit is not None and start>=a.limit:
            break
        batch=tasks[start:start+2]
        keys=[t["sha256"] for t in batch]
        dst=a.out/f"batch-{start//2:04d}.jsonl"
        if dst.exists():
            validate_batch(dst,start,keys)
            continue
        if model is None:
            model=Qwen(a.model,EventLogger())
            config={k:v for k,v in model.logger.events[-1]["payload"].items() if k not in ("operation_id","latency_ms")}
        model.torch.cuda.empty_cache()
        log=EventLogger()
        log.emit("benchmark","benchmark.started",dict(position=start,prompts=keys))
        log.emit("model","model.configuration",config)
        model.logger=log
        responses=model.batch([t["messages"] for t in batch],limit=32)
        for key,answer in zip(keys,responses,strict=True):
            log.emit("agent","answer.generated",dict(prompt=key,answer=answer.strip()))
        log.emit("benchmark","benchmark.completed",dict(n=len(keys)))
        tmp=a.out/(log.run_id+".partial")
        tmp.write_text("".join(json.dumps(e,ensure_ascii=False)+"\n" for e in log.events),encoding="utf8")
        validate_batch(tmp,start,keys)
        tmp.rename(dst)
        if start%20==0 or start+2>=len(tasks):
            print(start+len(batch),"/",len(tasks),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--model",type=Path,default=Path("D:/models/Qwen2.5-7B-Instruct"))
    p.add_argument("--queue",type=Path,default=HERE.parents[2]/"work/independent_v2/queue.jsonl")
    p.add_argument("--out",type=Path,default=HERE/"evaluation/reader")
    p.add_argument("--limit",type=int)
    p.add_argument("--minimal",action="store_true")
    p.add_argument("--token-lengths",action="store_true")
    args=p.parse_args()
    if args.minimal:
        args.queue=args.queue.with_name("minimal_queue.jsonl")
        args.out=HERE/"minimal/reader"
    run(args)
