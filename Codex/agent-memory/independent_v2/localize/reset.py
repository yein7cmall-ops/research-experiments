"""Post-hoc analysis using exactly the same unedited prefixes as the budget bound."""
from collections import Counter,defaultdict
import argparse
import json
from run import HERE,BASE,DATA,check,digest,request_inputs,source,sha,fingerprint,write,jsonlines,redact
from policy import BASELINES,POLICIES,choose
from text_eval import lexical,ranked,words
from text_embeddings import prepare
from bemula_plan import original
from bemula_score import supports


def infer():
    seal=json.loads((HERE/"run/seal.json").read_text())
    check(seal["frozen"]==digest(fingerprint()),"Policy changed")
    for n,ep in enumerate(source("dialogues",DATA)):
        turns,requests=redact(ep)
        scores=HERE/f"run/pairs/episode-{n:03d}.json"
        check(sha(scores)==seal["cache"][n],"Score cache changed")
        pairs=json.loads(scores.read_text())["pairs"]
        dense=json.loads((BASE/f"text/cache/episode-{n:03d}.json").read_text())
        ids,texts=prepare(turns,requests)
        check(dense["input"]==digest([ids,texts,requests]),"Dense cache inputs")
        for position,p,b in zip(requests,pairs,dense["rows"],strict=True):
            key,_,_=request_inputs(turns,requests,position)
            check(all(key[k]==p[k] for k in key) and p["ids"]==b["ids"] and
                  position==b["pos"],"Prefix changed")
            docs={i:turns[i] for i in p["ids"]}
            tokens={i:Counter(words(t)) for i,t in docs.items()}
            lengths={i:sum(v.values()) for i,v in tokens.items()}
            terms=sorted(set(words(turns[position])))
            bm=ranked(lexical(tokens,lengths,terms,list(docs)))
            bg=ranked(dict(zip(p["ids"],b["similarities"],strict=True)))
            both=Counter()
            for order in (bm,bg):
                for j,index in enumerate(order,1):
                    both[index]+=1/(60+j)
            choices=dict(zip(BASELINES,[r[:3] for r in (bm,bg,ranked(both))],strict=True))
            args=[dict(zip(p["ids"],p[k],strict=True)) for k in ("raw","focus")]
            for name in POLICIES:
                choices[name]=choose(name,turns[position],docs,*args)
            for take in choices.values():
                check(len(set(take))==len(take)<=3 and set(take)<=docs.keys(),"Illegal prefix")
            yield dict(episode=n,position=position,removed=choices)


def score(actions):
    edges={f["fact_id"]:tuple(f["source_facts"]) for d in source("profiles",DATA) for f in d["facts"]}
    bound=list(map(json.loads,(HERE/"bound/bounds.jsonl").read_text().splitlines()))
    it=iter(zip(actions,bound,strict=True))
    for n,ep in enumerate(source("dialogues",DATA)):
        _,links,_,steps=original(ep)
        past=set()
        for pos,step in steps.items():
            action,b=next(it)
            check((action["episode"],action["position"])==(n,pos)==(b["episode"],b["position"]),
                  "Prefix order")
            live={i:links[i] for i in range(pos) if i not in steps}
            labels={f for tags in live.values() for f in tags}
            requested=set(step["targets"])
            goals={f for f in requested if supports(f,labels,edges)}
            other=labels-past-requested
            check((len(goals),len(other))==(b["eligible"],b["protected"]),"Coverage")
            optimum=b["curve"]["3"]
            for name,take in action["removed"].items():
                after={f for i,tags in live.items() if i not in take for f in tags}
                k=sum(not supports(f,after,edges) for f in goals)
                loss=len(other-after)
                check((-k,loss,len(take))>=(-optimum["blocked"],optimum["loss"],optimum["removed"]),
                      "Outperformed exact oracle")
                yield dict(episode=n,position=pos,method=name,measures=dict(eligible=len(goals),
                      protected=len(other),removed=len(take),blocked=k,loss=loss,ceiling=optimum["blocked"],
                      positive_ceiling=int(optimum["blocked"]>0),
                      at_positive_ceiling=int(optimum["blocked"]==k and k>0),
                      fully_blocked=int(len(goals)==k and k>0)))
            past.update(requested)
    check(next(it,None) is None,"Extra prefix")


def run(verify):
    path=HERE/"run/reset_actions.jsonl"
    rows=list(infer())
    write(path,jsonlines(rows),verify)
    result=list(score(rows))
    check(len(rows)==135 and len(result)==9*135,"Coverage")
    totals={"test":defaultdict(Counter),"dev":defaultdict(Counter)}
    for r in result:
        totals["dev" if r["episode"]<4 else "test"][r["method"]].update(r["measures"])
    summary=dict(policy=digest(fingerprint()),actions=sha(path),bound=sha(HERE/"bound/bounds.jsonl"),**totals)
    write(HERE/"run/reset_counts.jsonl",jsonlines(result),verify)
    write(HERE/"run/reset_summary.json",json.dumps(summary,sort_keys=True,indent=2),verify)
    print(json.dumps(totals["test"]))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--verify",action="store_true")
    run(p.parse_args().verify)
