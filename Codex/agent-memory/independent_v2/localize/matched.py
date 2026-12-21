"""Post-hoc comparison with equal removal counts on every request."""
import argparse
from collections import Counter,defaultdict
import json
from run import HERE,BASE,DATA,check,redact,source,sha,fingerprint,digest,write,jsonlines,request_inputs
from independent_check import audit
from evaluate import evaluate_episode,bootstrap
from bemula_plan import original,words
from text_eval import lexical

OUT=HERE/"run"
ARMS=("hybrid","matched_bm25","matched_raw","matched_focus")


def build():
    sealed=json.loads((OUT/"seal.json").read_text())
    check(sealed["actions"]==sha(OUT/"actions.jsonl") and sealed["frozen"]==digest(fingerprint()),"Source policies")
    base={r["episode"]:r["edits"] for r in map(json.loads,(OUT/"actions.jsonl").read_bytes().splitlines())
          if r["method"]=="hybrid"}
    zero=Counter()
    for n,d in enumerate(source("dialogues",DATA)):
        turns,requests=redact(d)
        file=OUT/f"pairs/episode-{n:03d}.json"
        check(sha(file)==sealed["cache"][n],"Cache")
        scores=json.loads(file.read_text())["pairs"]
        token=[Counter(words(x)) for x in turns]
        length=[sum(t.values()) for t in token]
        plans={k:[] for k in ARMS}
        used={k:set() for k in ARMS}
        for pos,p,reference in zip(requests,scores,base[n],strict=True):
            prefix,_,_=request_inputs(turns,requests,pos)
            check(all(p[k]==v for k,v in prefix.items()) and reference["position"]==pos,"Unmatched input")
            budget=len(reference["removed"])
            for method in ARMS:
                live=[i for i in p["ids"] if i not in used[method]]
                if method=="hybrid":
                    chosen=reference["removed"]
                else:
                    if method=="matched_bm25":
                        lookup=lexical(token,length,sorted(set(token[pos])),live)
                    else:
                        lookup=dict(zip(p["ids"],p[method.split("_")[-1]],strict=True))
                    chosen=sorted(live,key=lambda i:(-lookup[i],i))[:budget]
                    if method=="matched_bm25":
                        zero["test" if n>=4 else "dev"]+=sum(lookup[i]==0 for i in chosen)
                check(len(chosen)==len(set(chosen))==budget and set(chosen)<=set(live),"Cannot match count")
                used[method].update(chosen)
                plans[method].append(dict(position=pos,removed=chosen))
        for k,v in plans.items():
            yield dict(episode=n,method=k,edits=v),zero


def run(verify):
    rows=[]
    for row,zero in build():
        rows.append(row)
    path=OUT/"matched_actions.jsonl"
    write(path,jsonlines(rows),verify)
    report=audit(DATA,path.read_bytes())
    edges={f["fact_id"]:tuple(f["source_facts"]) for q in source("profiles",DATA) for f in q["facts"]}
    seen=defaultdict(dict)
    for r in rows:
        seen[r["episode"]][r["method"]]=r["edits"]
    groups=[]
    previous=json.loads((OUT/"summary.json").read_text())
    for n,d in enumerate(source("dialogues",DATA)):
        g={item["method"]:item["counts"] for item in evaluate_episode(n,d,seen[n],edges)}
        check(len(g)==4 and len({v["removed"] for v in g.values()})==1,"Budget")
        if n>=4:
            groups.append(g)
    for m in ARMS:
        c=Counter()
        for g in groups:
            c.update(g[m])
        check(all(c[k]==v for k,v in report["test"][m].items() if not k.endswith("_pct")),"Recount failed")
        if m=="hybrid":
            check(c==previous["test"][m],"Primary comparison drift")
        report["test"][m].update(newly_blocked=c["newly_blocked"], eligible=c["eligible"])
    report.update(protocol=sha(HERE/"MATCHED_PROTOCOL.md"),zero_score=dict(zero),
                  counts_from=sha(OUT/"actions.jsonl"),paired={})
    for m in ARMS[1:]:
        report["paired"]["hybrid_minus_"+m]={
            key:bootstrap(groups,"hybrid",m,num,den) for key,num,den in (
                ("blocking","target_eliminated","target_supported"),("loss","unrelated_lost","unrelated_facts"),
                ("precision","matched","removed"),("newly_blocked","newly_blocked","eligible"))}
    write(OUT/"matched_summary.json",json.dumps(report,sort_keys=True,indent=2),verify)
    print("zero",dict(zero),flush=True)
    for m,r in report["test"].items():
        print(m,r["removed"],r["target_eliminated"],r["unrelated_lost"],r["matched"],r["newly_blocked"])
    print(report["paired"]["hybrid_minus_matched_bm25"])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--verify",action="store_true")
    run(p.parse_args().verify)
