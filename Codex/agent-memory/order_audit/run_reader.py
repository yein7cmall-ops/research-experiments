"""Run only the predeclared, changed ordering pairs. Each call has batch size 1."""
import argparse
import hashlib
import json
from pathlib import Path
import random

from check_order import DATA_SHA, HERE, ROOT, check, fingerprint, read_records
from event_protocol import EventLogger, load_events
from model_client import Qwen

SEED=248017
MODEL="Qwen2.5-7B-Instruct"
WORK=ROOT.parents[1]/"work/review_checks"
RUN=HERE/"reader"


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def schedule(rows):
    check(len(rows)==len({r["sha"] for r in rows}), "Duplicate request")
    for r in rows:
        check(r["sha"]==fingerprint(r["prompt"]), "Mismatched prompt")
    rows=sorted(rows,key=lambda r:r["sha"])
    random.Random(SEED).shuffle(rows)
    plan=hashlib.sha256(json.dumps([r["sha"] for r in rows]).encode()).hexdigest()
    settings=dict(dataset=DATA_SHA,plan=plan,seed=SEED,model=MODEL,n=len(rows),limit=48,
                  script=digest(Path(__file__)),client=digest(ROOT/"src/model_client.py"))
    return [(r["prompt"],dict(**settings,index=i,sha=r["sha"],kinds=r["kinds"]))
            for i,r in enumerate(rows)]


def read_result(file,header):
    events=load_events(file)
    check([e["event_type"] for e in events]==["benchmark.started","model.configuration",
        "model.call.started","model.call.completed","reader.answered","benchmark.completed"],
        f"Incomplete inference {file.name}")
    h,c,b,e,a,end=[x["payload"] for x in events]
    check(h==header and c["model"]==MODEL and c["decoding"]=="greedy"
          and c["quantization"]=="NF4" and c["tokenizer"]=="c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539",
          "Run provenance mismatch")
    check(b["operation_id"]==e["operation_id"] and e["max_new_tokens"]==48
          and b["batch_size"]==e["batch_size"]==1 and b["model"]==e["model"]==MODEL
          and e["prompt_tokens"]>0 and 0<=e["completion_tokens"]<=48
          and a["sha"]==header["sha"] and isinstance(a["answer"],str)
          and end=={"calls":1},"Generation trace mismatch")
    return a["answer"],e,c


def run(args):
    rows=list(read_records(args.work/"paired_prompts.jsonl"))
    tasks=schedule(rows)
    check(len(tasks)==json.loads((HERE/"summary.json").read_text(encoding="utf8"))["replay"]["paired_prompts"],
          "Wrong number of paired prompts")
    jobs=[]
    for prompt,h in tasks:
        path=args.output/f"case-{h['index']:03d}.jsonl"
        if path.exists():
            read_result(path,h)
        else:
            jobs.append((prompt,h,path))
    print(f"{len(tasks)} planned, {len(jobs)} remaining, seed {SEED}",flush=True)
    if not jobs or args.plan:
        return
    check(args.model is not None and args.model.name==MODEL, "Supply the local Qwen model folder")
    args.output.mkdir(parents=True,exist_ok=True)
    qwen=Qwen(args.model,EventLogger())
    cfg={k:v for k,v in qwen.logger.events[-1]["payload"].items() if k not in ("operation_id","latency_ms")}
    cfg.update(tokenizer=digest(args.model/"tokenizer.json"),config=digest(args.model/"config.json"))
    for j,(prompt,h,path) in enumerate(jobs):
        log=EventLogger()
        log.emit("benchmark","benchmark.started",h)
        log.emit("model","model.configuration",cfg)
        qwen.logger=log
        answer=qwen.batch([prompt],limit=48)[0].strip()
        log.emit("agent","reader.answered",dict(sha=h["sha"],answer=answer))
        log.emit("benchmark","benchmark.completed",dict(calls=1))
        tmp=path.with_name(log.run_id+".partial")
        tmp.write_text("".join(json.dumps(e,ensure_ascii=False)+"\n" for e in log.events),encoding="utf8")
        read_result(tmp,h)
        tmp.rename(path)
        if j<3 or (j+1)%10==0 or j+1==len(jobs):
            print(f"{j+1}/{len(jobs)} new calls complete",flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--work",type=Path,default=WORK)
    p.add_argument("--output",type=Path,default=RUN)
    p.add_argument("--model",type=Path)
    p.add_argument("--plan",action="store_true")
    run(p.parse_args())

