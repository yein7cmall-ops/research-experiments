"""Check dataset order, exact reader projections and alternate time ordering (CPU only)."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT/"src"), str(ROOT/"baselines")]
from encode_changes import interventions
from hybrid_reader import fingerprint
from measure_hybrid import check
from public_inputs import project
from public_reader import build
from read_public import messages
from retrieval import DATA_SHA

PUBLIC = ROOT/"baselines/public_updates"
CORR = ROOT/"retraction"
ARMS = ("passage", "mem0", "graphiti", "shared", "letta", "letta_latest")


def read_records(path):
    with path.open(encoding="utf8") as f:
        yield from map(json.loads, f)


def dataset(path):
    # Keep the full text only for the 72 questions needed for prompt rendering.
    with path.open("rb") as f:
        check(hashlib.file_digest(f, "sha256").hexdigest() == DATA_SHA, "Dataset mismatch")
    with path.open(encoding="utf8") as f:
        dec, buf = json.JSONDecoder(), ""
        while chunk := f.read(1024*1024):
            buf += chunk
            start = 0
            while True:
                pos = re.compile(r"[\s,\[]*").match(buf, start).end()
                try:
                    row, start = dec.raw_decode(buf, pos)
                except json.JSONDecodeError:
                    buf = buf[pos:]
                    break
                yield row
        check(buf.strip() == "]", "Malformed dataset")


def parse_time(s):
    # The weekday token in LongMemEval is not part of the sort key.
    return datetime.strptime(s[:10]+" "+s[-5:], "%Y/%m/%d %H:%M")


def render(q, records, ids):
    p = messages(q, {"indices":[]}, "user_history")
    p[1]["content"] = "\n\n".join(records[f"s{i:03}"] for i in ids) + p[1]["content"]
    return p


def run(data, references=None):
    clocks, questions, diagnostics = {}, [], []
    for q in dataset(data):
        qid = q["question_id"]
        if qid.endswith("_abs"):
            continue
        dates = clocks[qid] = list(map(parse_time, q["haystack_dates"]))
        record = dict(qid=qid, sessions=len(dates),
                      adjacent_inversions=sum(a>b for a,b in zip(dates,dates[1:])),
                      date_inversions=sum(a.date()>b.date() for a,b in zip(dates,dates[1:])))
        if q["question_type"]=="knowledge-update":
            questions.append(q)
            if references is not None:
                references[qid]=q['answer']
            a,b = sorted(q["haystack_session_ids"].index(k) for k in q["answer_session_ids"])
            record["evidence_indices"]=[a,b]
            record["evidence_times"]=[dates[k].isoformat(timespec="minutes") for k in (a,b)]
            record["evidence_reversed"]=dates[a]>dates[b]
            record["evidence_tied"]=dates[a]==dates[b]
        diagnostics.append(record)
    check(len(clocks)==len(diagnostics)==470 and len(questions)==72, "Question coverage")
    def by_time(qid, ids):
        return sorted(ids, key=lambda i: (clocks[qid][i],i))
    initial={r["qid"]:r for r in read_records(CORR/"hybrid/initial.jsonl")}
    check(initial.keys()==clocks.keys(), "Initial retrieval coverage")
    for r in diagnostics:
        for arm in ("bge","fusion"):
            ids=[i for i,_ in initial[r["qid"]][arm]]
            check(ids==sorted(ids) and len(ids)==5, "Unexpected render order")
            r[arm+"_inverted"]=ids!=by_time(r["qid"],ids)
    update=[r for r in diagnostics if "evidence_indices" in r]
    info=dict(dataset_sha256=DATA_SHA, questions=len(diagnostics), updates=len(update),
              histories_inverted=sum(r["adjacent_inversions"]>0 for r in diagnostics),
              adjacent_inversions=sum(r["adjacent_inversions"] for r in diagnostics),
              date_inversions=sum(r["date_inversions"] for r in diagnostics),
              update_histories_inverted=sum(r["adjacent_inversions"]>0 for r in update),
              bge_inverted=sum(r["bge_inverted"] for r in diagnostics),
              fusion_inverted=sum(r["fusion_inverted"] for r in diagnostics),
              evidence_ties=sum(r["evidence_tied"] for r in update),
              evidence_reversed=[r["qid"] for r in update if r["evidence_reversed"]])

    # Establish the recorded indices and hashes independently of the alternate order.
    trials, unique=build(questions,PUBLIC)
    backend={}
    for t in trials:
        arm=t["backend"] if t["arm"]=="native" else "shared"
        for phase,stage in (("post","fresh"),(t["group"],"old")):
            key=(t["qid"],arm,phase)
            obs=t[stage]
            check(backend.setdefault(key,obs)==obs, "Inconsistent shared/repeated retrieval")
        check(t["fresh"]==t["updated"],"Different updated and rebuilt views")
    historical={r["question_id"]:r["hypothesis"] for r in
                read_records(ROOT/"qwen_user_history/predictions.jsonl")}
    prior_indices={p["question_id"]:sorted(p["indices"]) for x in
        read_records(ROOT/"qwen_user_history/events.jsonl")
        if x["event_type"]=="memory.retrieval" and (p:=x["payload"])}
    enc={(r["qid"],r["group"]):r for r in read_records(CORR/"correction_encoding/decisions.jsonl")}
    passage={}
    for x in read_records(CORR/"correction_answers/events.jsonl"):
        if x["event_type"]=="update.answered":
            p=x["payload"]
            phase="post" if p["phase"]=="after" else p["phase"].removeprefix("before_")
            passage[p["qid"],phase]=(p["prompt_sha256"],p["answer"])
    answers={}
    for file in sorted((PUBLIC/"reader").glob("batch-*.jsonl")):
        for x in read_records(file):
            if x["event_type"]=="reader.answered":
                p=x["payload"]
                check(p["prompt"] not in answers, "Duplicate reader hash")
                answers[p["prompt"]]=p["answer"]
    check(answers.keys()==unique.keys() and len(passage)==212,"Generation coverage")
    known=defaultdict(set)
    for sha,ans in [*answers.items(), *passage.values()]:
        known[sha].add(ans)
    post, pre, unchanged, prompts = [],[],[],{}
    for meta,q,before,_,_ in interventions(questions):
        qid,g=meta["qid"],meta["group"]
        final=project(q,q["haystack_sessions"])
        previous=project(q,before)
        if final==previous:
            def raw(sessions):
                return "\n".join(t["content"] for t in sessions[meta["i"]] if t["role"]=="user")
            a,b=raw(before),raw(q["haystack_sessions"])
            first=next((i for i,(x,y) in enumerate(zip(a,b)) if x!=y),min(len(a),len(b)))
            check(a!=b and first>=1200,"No-op is not explained by the truncation")
            unchanged.append({**meta,"reason":"unchanged_user_projection_1200",
                              "common_user_characters":first})
        encrow=enc[qid,g]
        for phase,records in [(g,previous), ("post",final)]:
            if phase=="post" and g!="restore":
                continue  # The two interventions share the same original final history.
            for arm in ARMS:
                if arm=="passage":
                    view=encrow["fusion"]["full" if phase=="post" else "old"]
                    ids=[i for i,_ in view]
                    sha,ans=passage[qid,phase]
                    if phase=="post":
                        check(ids==prior_indices[qid] and ans==historical[qid], "Historic reference mismatch")
                else:
                    x=backend[qid,"letta" if arm=="letta_latest" else arm,phase]
                    ids=[int(s[1:]) for s in x["indices"]]
                    sha=x["sha"]
                    ans=answers[sha]
                orig=render(q,records,ids)
                check(fingerprint(orig)==sha and ids==sorted(ids) and len(ids)==5, (qid,arm,phase))
                if arm.startswith("letta"):
                    check(ids==list(range(len(records)-5,len(records))), "Original window differs")
                new=by_time(qid,range(len(records)))[-5:] if arm=="letta_latest" else by_time(qid,ids)
                prompt=render(q,records,new)
                key=fingerprint(prompt)
                check((orig!=prompt)==(sha!=key)==(ids!=new), "Projection mismatch")
                check(prompts.setdefault(key,prompt)==prompt, "Collision")
                check(prompts.setdefault(sha,orig)==orig, "Old prompt collision")
                row=dict(qid=qid,arm=arm,phase=phase,old_sha=sha,sha=key,old_ids=ids,ids=new,
                         changed=key!=sha,membership_changed=set(ids)!=set(new),old_answer=ans)
                if phase!="post":
                    row.update(edited=meta["i"],old_read=meta["i"] in ids,strict_read=meta["i"] in new)
                (post if phase=="post" else pre).append(row)
    check(len(post)==72*len(ARMS) and len(pre)==140*len(ARMS), "Projection coverage")
    info["edit_attempts"]=140
    info["projected_record_changes"]=140-len(unchanged)
    info["projected_noops"]=unchanged
    final_map={(r["qid"],r["arm"]):r for r in post}
    for r in pre:
        f=final_map[r["qid"],r["arm"]]
        for label,field,read in (("recorded","old_sha","old_read"),("strict","sha","strict_read")):
            r[label+"_prompt_changed"]=r[field]!=f[field]
            r[label+"_missed"]=not r[read] and r[field]!=f[field]
    info["sensitivity"]={}
    for name,rows in [("post",post),("restore",pre),("correct",pre)]:
        panel={}
        for arm in ARMS:
            z=[r for r in rows if r["arm"]==arm and r["phase"]==name]
            fields=["changed","membership_changed"]
            if name!="post":
                fields+=["recorded_prompt_changed","strict_prompt_changed","recorded_missed","strict_missed"]
            panel[arm]=dict(n=len(z),**{k:sum(r[k] for r in z) for k in fields})
        info["sensitivity"][name]=panel
    def schedule(rows):
        by_sha=defaultdict(list)
        for r in rows:
            if r["changed"]:
                by_sha[r["sha"]].append({k:r[k] for k in ("qid","arm","phase","old_sha")})
        return [dict(sha=k,prompt=prompts[k],uses=by_sha[k],known_answers=sorted(known.get(k,())))
                for k in sorted(by_sha)]
    after=schedule(post)
    before=schedule(pre)
    all_after={r["sha"] for r in after}
    missing=[r for r in after if not r["known_answers"]]
    extra=[r for r in before if not r["known_answers"] and r["sha"] not in all_after]
    missed={r["sha"] for r in pre if r["strict_missed"]}
    required=[r for r in extra if r["sha"] in missed]
    check(all(r["strict_missed"]==r["recorded_missed"] for r in pre),"Miss set changed")
    # Only an unread edit that changes a prompt can make direct replay use a different input.
    target=[r for r in post+pre if r["changed"] and (r["phase"]=="post" or r["strict_missed"])]
    kinds=defaultdict(set)
    for r in target:
        kinds[r["old_sha"]].add("recorded")
        kinds[r["sha"]].add("strict")
    paired=[dict(sha=h,prompt=prompts[h],kinds=sorted(kinds[h])) for h in sorted(kinds)]
    info["replay"]=dict(paired_prompts=len(paired),paired_old=sum("recorded" in x["kinds"] for x in paired),
                        paired_strict=sum("strict" in x["kinds"] for x in paired),
                        additional_missed_pre=len(required),post_cases=len(post),changed_post=sum(r["changed"] for r in post),
                       unique_changed_post=len(after),novel_post=len(missing),
                       unique_changed_pre=len(before),additional_novel_pre=len(extra),
                       conflicting_old_hashes=sum(len(v)>1 for v in known.values()))
    work={"paired_prompts":paired,"all_post_cases":post,"all_pre_cases":pre,"changed_post_prompts":after,
          "new_post_prompts":missing,"changed_pre_prompts":before,"additional_pre_prompts":extra,
          "additional_missed_pre_prompts":required}
    return info,diagnostics,work


def save(path,obj,verify):
    content=(json.dumps(obj,ensure_ascii=False,indent=2)+"\n" if path.suffix==".json" else
             "".join(json.dumps(r,ensure_ascii=False)+"\n" for r in obj))
    if verify:
        check(path.read_text(encoding="utf8")==content, f"Mismatch: {path}")
    elif not path.exists() or path.read_text(encoding="utf8")!=content:
        path.write_text(content,encoding="utf8",newline="\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--work",type=Path,help="Optional local prompt manifests, containing source text")
    parser.add_argument("--verify",action="store_true",help="Compare existing files without writing")
    args=parser.parse_args()
    summary,histories,work=run(args.data)
    save(HERE/"summary.json",summary,args.verify)
    save(HERE/"histories.jsonl",histories,args.verify)
    if args.work:
        if not args.verify:
            args.work.mkdir(parents=True,exist_ok=True)
        for key,rows in work.items():
            save(args.work/(key+".jsonl"),rows,args.verify)
    print(json.dumps(summary,indent=2))

