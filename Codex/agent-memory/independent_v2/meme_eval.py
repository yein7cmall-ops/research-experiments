"""Two-phase frozen evaluation for MEME nofiller. There is no network/model service."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from bemula_plan import DATA, HERE, sha, check, write, jsonlines, digest
from bemula_score import ci
from meme_engine import ARMS, PINS, Grammar, load_schema, norm, predict

LOCK="8395c5aa571770701d6aff882e0557e92ed2167db2aed356202c8e630e30acab"
BENCH="6f70485c6c8368f28ce7125aa5d5adca21cc170838b66d023578f99c84cb1bce"


def split(name):
    return "dev" if int(name.split("_")[-1])<=10 else "test"


def redact(ep):
    a,b=[ep[k]["position_after_session"] for k in ("before_questions","after_questions")]
    check((a,b)==(3,4) and len(ep["sessions"])==5,"Unexpected time boundaries")
    def turns(sessions):
        return tuple(m["content"] for s in sessions for m in s["conversation"] if m["role"]=="user")
    def questions(k):
        return tuple(q["question"] for q in ep[k]["questions"])
    return (ep["domain"],turns(ep["sessions"][:a+1]),turns(ep["sessions"][a+1:b+1]),
            questions("before_questions"),questions("after_questions"))


def encode(answer):
    status,text=answer
    return dict(status=status,standard=digest(norm(text)),verbatim=digest(text.replace("\r\n","\n")))


def run_predict(root,dev=False):
    check(sha(HERE/"MEME_PROTOCOL.md")==LOCK,"Protocol was changed")
    path=root/"meme_nofiller.json"
    check(sha(path)==BENCH,"Incorrect dataset")
    schema=load_schema(root)
    parsers={d:Grammar(schema,d) for d in ("personal_life","software_project")}
    outputs=[]
    for episode in json.loads(path.read_text(encoding="utf8")):
        iid=episode["episode_id"]
        if dev and split(iid)!="dev":
            continue
        domain,prior,later,before,after=redact(episode)
        pre,post,counts=predict(parsers[domain],prior,later,before,after)
        outputs.append(dict(instance_id=iid,split=split(iid),domain=domain,stats=counts,
               before=[encode(ans) for ans in pre],after={k:[encode(ans) for ans in v] for k,v in post.items()}))
    check(len(outputs)==len({ep["instance_id"] for ep in outputs})==(20 if dev else 100),"Episode coverage")
    return outputs


def correct(record,value,exact=False):
    ref=encode(("known",value))
    key="verbatim" if exact else "standard"
    return record["status"]=="known" and record[key]==ref[key]


def score_only(predictions,root):
    episodes={ep["episode_id"]:ep for ep in json.loads((root/"meme_nofiller.json").read_text(encoding="utf8"))}
    decisions=[]
    for item in predictions:
        iid=item["instance_id"]
        ep=episodes[iid]
        before=ep["before_questions"]["questions"]
        prior={}
        for q,record in zip(before,item["before"],strict=True):
            uid=(q["task_type"],q["question"])
            check(uid not in prior,"Ambiguous pre-control")
            prior[uid]=(q["expected_answer"],record)
        for n,q in enumerate(ep["after_questions"]["questions"]):
            kind=q["task_type"]
            if kind not in ("Cas","Abs","Del","ER"):
                continue
            expected,pre=prior[kind,q["question"]]
            pre_ok=correct(pre,expected,kind=="ER")
            for method in ARMS:
                result=item["after"][method][n]
                if kind=="Abs":
                    post_ok=result["status"]=="uncertain"
                elif kind=="Del":
                    post_ok=result["status"]=="deleted"
                else:
                    post_ok=correct(result,q["gold_answer"],kind=="ER")
                decisions.append(dict(instance_id=iid,item_id=iid+"_"+str(n),split=item["split"],domain=item["domain"],
                    arm=method,task=kind,hop=q.get("hop"),pre=pre_ok,post=post_ok,paired=pre_ok and post_ok,
                    old_value=correct(result,expected,kind=="ER"),status=result["status"]))
    return decisions


def counts(rows):
    return dict(n=len(rows),**{key:sum(r[key] for r in rows) for key in ("pre","post","paired","old_value")},
                status=dict(Counter(r["status"] for r in rows)))


def summarize(predictions,decisions,dev):
    output=dict(protocol=LOCK,data=BENCH,grammar=PINS,official_score=None,
                inference_sha256=sha(HERE/"meme_engine.py"),evaluation_sha256=sha(HERE/"meme_eval.py"))
    for split_name in (("dev",) if dev else ("test","all","dev")):
        def keep(r):
            return split_name=="all" or r["split"]==split_name
        group=[r for r in decisions if keep(r)]
        main=[r for r in group if r["task"]!="ER"]
        stats=[ep["stats"] for ep in predictions if keep(ep)]
        totals=dict(episodes=len(stats),**{k:sum(r[k] for r in stats) for k in stats[0]})
        arms={}
        for a in ARMS:
            scored=[r for r in group if r["arm"]==a]
            arms[a]={"paired_tasks":counts([r for r in scored if r["task"]!="ER"])}
            for name in ("Cas","Abs","Del","ER"):
                selected=[r for r in scored if r["task"]==name]
                arms[a][name]=counts(selected)
                if name in ("Cas","Abs"):
                    for hop in (1,2):
                        arms[a][name+"_"+str(hop)]=counts([r for r in selected if r["hop"]==hop])
            for name in ("personal_life","software_project"):
                arms[a][name]=counts([r for r in scored if r["domain"]==name and r["task"]!="ER"])
        intervals={k:ci(main,"closure",k,"paired") for k in ("direct","one_hop","rebuild")}
        output[split_name]=dict(stats=totals,arms=arms,closure_minus=intervals)
    return output


def main(data,out,dev=False,verify=False):
    if not dev:
        lock=json.loads((HERE/"meme_freeze.json").read_text(encoding="utf8"))
        check(set(lock)=={"meme_engine.py","meme_eval.py","MEME_PROTOCOL.md"} and
              all(sha(HERE/name)==value for name,value in lock.items()),"Frozen test inputs changed")
    predictions=run_predict(data,dev)
    if not dev:
        if not verify:
            out.mkdir(parents=True,exist_ok=False)
        path=out/"predictions.jsonl"
        write(path,jsonlines(predictions),verify)
        predictions=[json.loads(x) for x in path.read_text(encoding="utf8").splitlines()]
    decisions=score_only(predictions,data)
    check(dev or len(decisions)==5*484,"Coverage")
    summary=summarize(predictions,decisions,dev)
    if not dev:
        write(out/"decisions.jsonl",jsonlines(decisions),verify)
        summary.update(predictions=sha(out/"predictions.jsonl"),decisions=sha(out/"decisions.jsonl"))
        write(out/"summary.json",json.dumps(summary,indent=2),verify)
    result=summary["dev" if dev else "test"]
    print(result["stats"])
    for method,val in result["arms"].items():
        print(method,{k:(v["pre"],v["post"],v["paired"],v["n"]) for k,v in val.items()})
    print(result["closure_minus"])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=DATA)
    p.add_argument("--out",type=Path,default=HERE/"meme")
    p.add_argument("--dev",action="store_true")
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    main(a.data,a.out,a.dev,a.verify)
