"""Cross-check local evidence, release archives, PDF text and links. No service calls."""
import csv
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile
from pypdf import PdfReader

BASE=Path(__file__).resolve().parent.parent
P=BASE/"paper"
def verify(test,msg):
    if not test:
        raise ValueError(msg)

def take(path):
    return json.loads((BASE/path).read_text(encoding="utf8"))

def check_links():
    paths=[*BASE.glob("*.md"),P/"README.md",BASE/"order_audit/README.md",
           BASE/"literature/README.md",BASE/"independent_v2/README.md",
           BASE/"literature/stalebench/README.md",BASE/"literature/factconsolidation/README.md",
           BASE/"consistency_audit/README.md",BASE/"heldout/README.md"]
    paths += [BASE/"independent_v2"/p for p in (
        "temporal_audit/README.md","localize/README.md","localize/qa/README.md","localize/bound/README.md",
        "replacement/README.md","replacement/model/README.md")]
    links=0
    missing=[]
    for doc in paths:
        for ref in re.findall(r'\[[^\]\n]*\]\(([^)\n]+)\)',doc.read_text(encoding="utf8")):
            target=unquote(ref.split("#")[0])
            if not target or "://" in target or target.startswith("mailto:"):
                continue
            if not (doc.parent/target).exists():
                missing.append((str(doc.relative_to(BASE)),target))
            links+=1
    verify(not missing,missing)
    print("Markdown links",links)

def check_reports():
    v=take("consistency_audit/recheck/study_verification.json")
    verify(v["extensions"]["repeated_interruptions"]==216,"recheck")
    orders=take("order_audit/reader/summary.json")
    check=take("retraction/prefix_reuse/summary.json")
    verify(orders["usage"]["calls"]==259 and orders["official_judge"] is None,"order coverage")
    verify(check["all"]["n"]==140 and check["all"]["questions"]==72,"decoder coverage")
    v=take("independent_v2/evaluation/reader_summary.json")
    mine=take("independent_v2/minimal/reader_summary.json")
    verify(v["usage"]["predictions"]+mine["usage_increment"]["predictions"]==878,"Bemula sample")
    metrics=["target_eliminated","unrelated_lost"]
    def counts(r):
        return [r[k] for k in metrics]
    verify([counts(v["test"][k]["source"]) for k in ("lexical","linked","ancestors","session")]
           ==[[62,22],[238,5],[249,32],[249,565]],"support")
    verify(counts(mine["structural"]["test"])==[249,17],"minimum support")
    for k,x,y in (("lexical",10,28),("linked",39,28),("ancestors",39,27),("minimal",39,28)):
        r=(mine["test"] if k=="minimal" else v["test"][k])["probes"]
        for suite,focus in (("efficacy",(191,41,x)),("preservation",(138,31,y))):
            verify(tuple(r[suite][m] for m in ("n","pre_gold","strict_pair"))==focus,(k,suite))
    texts=take("independent_v2/text/summary.json")["test"]
    verify([counts(texts[k]) for k in ("bm25_3","bge_3","rrf_3","rrf_20")]
           ==[[62,22],[44,52],[56,32],[159,327]],"request-only retrieval")
    meme=take("independent_v2/meme/summary.json")["test"]
    verify(meme["stats"]["equal"]==meme["stats"]["episodes"]==80,"episode consistency")
    verify([meme["arms"][k]["paired_tasks"]["paired"] for k in ("one_hop","closure","rebuild")]
           ==[202,271,271],"episode scoring")
    table=take("literature/stalebench/rankings/check.json")
    with (BASE/"literature/stalebench/rankings/metrics.csv").open(encoding="utf8",newline="") as f:
        scores={(r["config"],r["method"]):r for r in csv.DictReader(f)}
    verify(len(scores)==len(table["counts"])==24,"rating coverage")
    for r in table["counts"]:
        score=scores[r["config"],r["method"]]
        verify(int(score["n_queries"])==468 and len(r["counts"])==5 and all(
           abs(float(score[k])*468-v)<1e-8 for k,v in r["counts"].items()),"retrieval scoring")
    loc = "independent_v2/localize/"
    counts = take(loc+"run/summary.json")
    independently = take(loc+"run/independent.json")
    check_reset = take(loc+"run/reset_summary.json")["test"]
    verify(counts["actions"] == independently["actions_sha256"] ==
           hashlib.sha256((BASE/loc/"run/actions.jsonl").read_bytes()).hexdigest(), "Unsealed actions")
    for split in ("test","dev"):
        verify(len(counts[split])==len(independently[split])==9, "Missing ranker")
        for name,block in counts[split].items():
            verify(all(block[k]==independently[split][name][k] for k in ("target_eliminated",
                "target_supported","unrelated_facts","unrelated_lost","removed","matched","available")),
                "Independent scoring drift")
    for name,x,y in (("bm25_3",62,22),("cross_raw",72,27),("hybrid",57,9),("hybrid_cap",74,29)):
        verify(counts["test"][name]["target_eliminated"]==x and counts["test"][name]["unrelated_lost"]==y,name)
    bound = take(loc+"bound/summary.json")["test"]
    verify([bound["curve"][str(k)]["blocked"] for k in (1,3,5,10,20)]==[44,110,157,202,234],
           "Static optimum")
    verify(all(r["eligible"]==250 and r["protected"]==2099 and r["ceiling"]==110
               and r["blocked"]<=r["ceiling"] for r in check_reset.values()),"Budget")
    verify(max(r["blocked"] for r in check_reset.values())==73,"Reset ceiling gap")
    matched=take(loc+"run/matched_summary.json")
    verify(matched["actions_sha256"]==hashlib.sha256((BASE/loc/"run/matched_actions.jsonl").read_bytes()).hexdigest()
           and matched["counts_from"]==counts["actions"] and matched["zero_score"]["test"]==0,
           "Matched input drift")
    for m,block,loss in (("matched_bm25",49,7),("matched_raw",53,9),("matched_focus",53,10),("hybrid",57,9)):
        c=matched["test"][m]
        verify(c["removed"]==245 and c["target_eliminated"]==block and c["unrelated_lost"]==loss,m)
    budgets={}
    for row in map(json.loads,(BASE/loc/"run/matched_actions.jsonl").read_bytes().splitlines()):
        vector=[(e["position"],len(e["removed"])) for e in row["edits"]]
        verify(budgets.setdefault(row["episode"],vector)==vector,"Mismatch in per-request budget")
    verify(len(budgets)==50 and sum(map(len,budgets.values()))==135,"Matched episodes")
    temporal=take("independent_v2/temporal_audit/summary.json")["test"]
    verify([temporal[k]["final"]["supported_loss"] for k in ("ancestors","minimal")]==[53,38],
           "Derived collateral loss")
    verify(temporal["ancestors"]["f6"]["storage"]==14 and
           temporal["ancestors"]["f6"]["top5"]==10,"Command repetition")
    check_new_readers()
    print("Aggregate checks passed")


def check_new_readers():
    def read_rows(prefix):
        return list(map(json.loads,(BASE/prefix).read_bytes().splitlines()))
    def check_batches(prefix,plan,usage):
        root=BASE/prefix
        files=sorted(root.glob("batch-*.jsonl"))
        verify(len(files)==usage["batches"]==(plan["new_prompts"]+1)//2,prefix)
        prompts=set()
        inputs=outputs=0
        for j,f in enumerate(files):
            rows=read_rows(f)
            verify(f.stem==f"batch-{j:04d}" and rows[-1]["event_type"]=="benchmark.completed",prefix)
            call=rows[3]["payload"]
            verify(rows[3]["event_type"]=="model.call.completed" and
                   len(rows[4:-1])==call["batch_size"],prefix)
            inputs+=call["prompt_tokens"]
            outputs+=call["completion_tokens"]
            prompts.update(r["payload"]["prompt"] for r in rows[4:-1])
        verify(len(prompts)==plan["new_prompts"]==usage["predictions"] and
               (inputs,outputs)==(usage["prompt_tokens"],usage["completion_tokens"]),prefix)
    loc="independent_v2/localize/qa/"
    new=take(loc+"reader_summary.json")
    plan=take(loc+"plan.json")
    verify((plan["new_prompts"],plan["reused"],plan["queries"],new["baseline_decisions_checked"])
           ==(150,701,712,488),"Localization workload")
    check_batches(loc+"reader",plan,new["usage"]["new"])
    raw=read_rows(loc+"reader_decisions.jsonl")
    verify(len(raw)==4*488 and len({(r["item_id"],r["arm"]) for r in raw})==4*488,"Views")
    for method in ("hybrid","lexical","cross_focus","bm25_3"):
        for suite,n in (("efficacy",191),("preservation",138),("replacement",20),("relearning",109)):
            group=[r for r in raw if r["arm"]==method and r["suite"]==suite and r["split"]=="test"]
            counts=new["test"][method][suite]
            verify(len(group)==counts["n"]==n,(method,suite))
            for key in ("strict_pair","pre_gold","post_gold","exact_post","post_literal"):
                if key in counts:
                    verify(counts[key]==sum(r[key] for r in group),(method,suite,key))
    verify([new["test"][k]["efficacy"]["strict_pair"] for k in ("bm25_3","lexical","hybrid","cross_focus")]
           ==[10,6,7,10],"Text selection reader")
    rep="independent_v2/replacement/"
    stage=take(rep+"model/staged_control.json")
    verify(hashlib.sha256((BASE/rep/"model/low_memory.py").read_bytes()).hexdigest()==stage["loader"],
           "Changed staged model loader")
    verify([x["batch"] for x in stage["controls"]]==[0,1,7,14,17] and
           sum(x["n"] for x in stage["controls"])==9,"Staged reference coverage")
    for control in stage["controls"]:
        records=read_rows(rep+f"reader/batch-{control['batch']:04d}.jsonl")
        answers=[r["payload"]["answer"] for r in records[4:-1]]
        h=hashlib.sha256(json.dumps(answers,separators=(",",":"),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        verify(control["equal"] and control["new"]==h==control["reference"],"Staged reference check")
    for f in sorted((BASE/rep/"model/reader").glob("batch-*.jsonl")):
        info=read_rows(f)[1]["payload"]
        verify(info["placement"]=="staged_cuda" and info["loader_sha256"]==stage["loader"] and
               info["quantized_linears"]==196,"Staged configuration")
    check_batches(rep+"model/extractions",take(rep+"model/extraction_plan.json"),take(rep+"model/predictions.json")["usage"])
    original={}
    for sub,arms in (("",["raw","drop","clean"]),("model/",["raw","model"])):
        group=rep+sub
        plan=take(group+"plan.json")
        score=take(group+"reader_summary.json")
        expected={"raw":(14,20,10,13,0,10),"drop":(0,0,0,0,0,0),
                  "clean":(0,2,0,0,0,0),"model":(0,12,0,10,0,7)}
        for name in arms:
            q=score["test"]["replacement"][name]
            verify(tuple(q[k] for k in ("storage_old","storage_new","top5_old","top5_new","answer_old",
                   "answer_new_em"))==expected[name],"Replacement table")
        check_batches(group+"reader",plan,score["usage"])
        rows=read_rows(group+"reader_decisions.jsonl")
        verify(len(rows)==plan["full_rebuilds"]==len(arms)*171,"Replacement views")
        for arm in arms:
            for kind,n in (("old_replay",20),("replacement",20),("efficacy",69),("preservation",54)):
                items={r["item_id"]:r["counts"] for r in rows if r["split"]=="test" and r["arm"]==arm and r["kind"]==kind}
                expected=score["test"][kind][arm]
                verify(len(items)==expected["n"]==n,(kind,arm))
                if arm=="raw":
                    verify(original.setdefault(kind,items)==items,"Replacement control changed")
                for key in items[next(iter(items))]:
                    verify(sum(r[key] for r in items.values())==expected[key],(arm,key))

def check_release():
    files=take("paper/evidence-sha256.json")
    for path,expected in files.items():
        verify(hashlib.sha256((BASE/path).read_bytes()).hexdigest()==expected,path)
    for name in ("paper-source.zip","conference-kit.zip"):
        with ZipFile(P/name) as z:
            verify(z.testzip() is None,"archive CRC")
            for row in z.read("SHA256SUMS.txt").decode().splitlines():
                expected,path=row.split("  ",1)
                verify(expected==hashlib.sha256(z.read(path)).hexdigest(),path)
                if path!="README.txt":
                    verify(z.read(path)==(P/path).read_bytes(),"Outdated archive content "+path)
    for name,expected in (("manuscript",None),("tencent-brief",2),("results-zh",1),("source-tradeoff-zh",1)):
        pdf=PdfReader(P/(name+".pdf"))
        verify(expected is None or len(pdf.pages)==expected,name)
        pages=[p.extract_text() for p in pdf.pages]
        verify(all(len(t)>90 and "??" not in t and "TODO" not in t for t in pages),name)
        print(name,len(pages),"pages",sum(map(len,pages)),"text characters")
    print("Verified",len(files),"SHA-256 entries and both archives")

if __name__=="__main__":
    check_links()
    check_reports()
    check_release()
