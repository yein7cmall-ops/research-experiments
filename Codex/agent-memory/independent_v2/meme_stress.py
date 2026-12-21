"""Pair the same MEME questions at the two released background lengths."""
import argparse
import json
from pathlib import Path

from bemula_plan import HERE, DATA, check, jsonlines, sha, write
from bemula_score import ci
from meme_engine import Grammar, load_schema, predict
from meme_eval import BENCH, encode, split, score_only, summarize


PINS={"filler32k":"b3c910f4a00848fa4a4dba5b088208114627dc5a94c457c2888fd98b6b5087a8",
      "filler128k":"c8838b30994ffa5b6fc953390238ebecc673ce7e0e09809d19d8c1987c4b0a90"}
PROTOCOL="1fb7e26b82cc3aac163a7921f5fcc54c78a3f0c09d54c9adb9381db8c35a8384"


def inputs(ep):
    a,b=[ep[k]["position_after_session"] for k in ("before_questions","after_questions")]
    check(0<=a<b==len(ep["sessions"])-1,"Invalid checkpoint")
    def turns(sessions):
        return tuple(t["content"] for s in sessions for t in s["conversation"] if t["role"]=="user")
    def queries(name):
        return tuple(r["question"] for r in ep[name]["questions"])
    return (ep["domain"],turns(ep["sessions"][:a+1]),turns(ep["sessions"][a+1:b+1]),
            queries("before_questions"),queries("after_questions"))


def paired_diff(new,original):
    result={}
    for split_name in ("test","all","dev"):
        def subset(rows):
            return {x["item_id"]:x for x in rows if x["arm"]=="closure" and x["task"]!="ER"
                    and (x["split"]==split_name or split_name=="all")}
        subset_new,subset_old=subset(new),subset(original)
        pairs=[]
        for k,r in subset_new.items():
            old=subset_old[k]
            check(all(old[f]==r[f] for f in ("instance_id","domain","task","hop")),"Unpaired question")
            pairs.extend([dict(old,arm="short"),dict(r,arm="long")])
        gain=sum(r["paired"] and not subset_old[k]["paired"] for k,r in subset_new.items())
        loss=sum(not r["paired"] and subset_old[k]["paired"] for k,r in subset_new.items())
        result[split_name]=dict(gain=gain,loss=loss,
               short_correct=sum(subset_old[k]["paired"] for k in subset_new),
               long_correct=sum(r["paired"] for r in subset_new.values()),**ci(pairs,"long","short","paired"))
    return result


def run(root,base,variant,verify=False):
    manifest=json.loads((HERE/"meme_freeze.json").read_text(encoding="utf8"))
    check(set(manifest)=={"MEME_PROTOCOL.md","meme_engine.py","meme_eval.py"} and
          all(sha(HERE/k)==v for k,v in manifest.items()),"Frozen scripts or protocol changed")
    check(sha(HERE/"MEME_STRESS_PROTOCOL.md")==PROTOCOL,"Stress protocol changed")
    path=root/("meme_"+variant+".json")
    short=root/"meme_nofiller.json"
    check(sha(path)==PINS[variant] and sha(short)==BENCH,"Release hash mismatch")
    schema=load_schema(root)
    parser={k:Grammar(schema,k) for k in ("personal_life","software_project")}
    episodes=json.loads(path.read_bytes())
    predictions=[]
    for ep in episodes:
        domain,prior,later,before,after=inputs(ep)
        iid=ep["episode_id"]
        pre,post,counts=predict(parser[domain],prior,later,before,after)
        predictions.append(dict(instance_id=iid,domain=domain,split=split(iid),stats=counts,
             before=[encode(ans) for ans in pre],after={k:[encode(ans) for ans in v] for k,v in post.items()}))
    check(len(predictions)==len({x["instance_id"] for x in predictions})==
          {"filler32k":100,"filler128k":40}[variant],"Episode count")
    out=base/variant
    if not verify:
        out.mkdir(parents=True,exist_ok=False)
    write(out/"predictions.jsonl",jsonlines(predictions),verify)
    # The scored prompts and labels must match before reusing the frozen scorer.
    originals={e["episode_id"]:e for e in json.loads(short.read_bytes())}
    for ep in episodes:
        other=originals[ep["episode_id"]]
        for k in ("before_questions","after_questions"):
            check(ep[k]["questions"]==other[k]["questions"],("Questions differ",ep["episode_id"],k))
    decisions=score_only(predictions,root)
    write(out/"decisions.jsonl",jsonlines(decisions),verify)
    source=HERE/"meme"/"decisions.jsonl"
    check(sha(source)==json.loads((HERE/"meme"/"summary.json").read_text(encoding="utf8"))["decisions"],
          "Original scores changed")
    prior_decisions=list(map(json.loads,source.read_text(encoding="utf8").splitlines()))
    report=summarize(predictions,decisions,False)
    report.update(stress_protocol=PROTOCOL,variant=variant,data=PINS[variant],
        nofiller_reference=BENCH,matched=paired_diff(decisions,prior_decisions),
        predictions=sha(out/"predictions.jsonl"),decisions=sha(out/"decisions.jsonl"))
    write(out/"summary.json",json.dumps(report,indent=2),verify)
    print(variant,report["test"]["stats"],report["matched"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=DATA)
    p.add_argument("--out",type=Path,default=HERE/"meme")
    p.add_argument("--variant",choices=tuple(PINS))
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    for name in ([args.variant] if args.variant else list(PINS)):
        run(args.data,args.out,name,args.verify)
