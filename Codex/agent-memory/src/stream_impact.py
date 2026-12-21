"""Compare successive view revisions to independent, exhaustive corpus updates."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random

from event_protocol import EventLogger
from live_view import LiveView
from retrieval import load_data, passages, words
from retrieval_retraction import rank
from score_sources import check


def projection(context):
    return sha256(json.dumps(context, ensure_ascii=False).encode()).hexdigest()


def trial(q, rng):
    groups = [passages(s) for s in q["haystack_sessions"]]
    docs = ["\n".join(g) for g in groups]
    view = LiveView(q["question"], docs, EventLogger())
    terms = sorted(set(words(q["question"])))
    live, raw, lengths = dict(enumerate(docs)), {}, {}

    def update(i, value):
        if value is None:
            live.pop(i)
        else:
            live[i] = value
            tokens = words(value)
            lengths[i] = len(tokens)
            freq = Counter(tokens)
            raw[i] = Counter({term: freq[term] for term in terms})

    for i, text in enumerate(docs):
        update(i, text)

    def reference():
        return tuple((j, live[j]) for j in sorted(rank(raw, lengths, sorted(live), terms)))

    start, first_token = view.capture()
    check(start == reference(), "Initial view")
    check(view.publish(projection(start), first_token), "Initial response")
    lead = rng.choice(start)[0]
    others = [i for i in live if i not in {j for j, _ in start}]
    extra = rng.choice(others)
    third = rng.choice([i for i in others if i != extra])
    # Restoring a withdrawn document must not make an old publication valid again.
    plan = [(lead, None), (lead, docs[lead]), (extra, None), (lead, groups[lead][0]),
            (third, docs[lead]), (extra, docs[extra]), (third, None),
            (lead, None), (third, docs[third]), (lead, docs[lead])]
    records = []
    for step, (i, value) in enumerate(plan):
        old, captured = view.capture()
        before = view.store.export()
        update(i, value)
        changed, visits = view.change(i, value)
        after, token = view.capture()
        fresh = reference()
        check(after == fresh and changed == (old != fresh), "Incorrect invalidation")
        if changed:
            check(not view.store.retrieve("response"), "Obsolete response")
            check(not view.publish("late", captured), "Accepted old input version")
            check(view.publish(projection(after), token), "Fresh publication rejected")
        else:
            check(before == view.store.export(), "Unrelated update changed a version")
        check(view.store.retrieve("response") == {"response/answer": projection(fresh)}, "Wrong projection")
        if step in (1, 9):
            check(after == start and not view.publish("late", first_token, "response/old"),
                  "Withdraw/restore reused old token")
        records.append(dict(position=i, changed=changed, visits=visits,
                       selected=[j for j, _ in after], revision=token[0][1].version))
    return {"qid": q["question_id"], "steps": records}


def evaluate(data):
    rng = random.Random(1821)
    rows = [trial(q, rng) for q in data if not q["question_id"].endswith("_abs")]
    steps = [s for r in rows for s in r["steps"]]
    return rows, dict(questions=len(rows), steps=len(steps), invalidations=sum(s["changed"] for s in steps),
                      unchanged=sum(not s["changed"] for s in steps), restore_rejections=2*len(rows))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("data", "output"):
        p.add_argument("--"+key, type=Path, required=True)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    rows, summary = evaluate(load_data(args.data))
    if not args.verify:
        args.output.mkdir(parents=True, exist_ok=False)
    for name, text in (("cases.jsonl", "".join(json.dumps(r)+"\n" for r in rows)),
                       ("summary.json", json.dumps(summary, indent=2))):
        path = args.output/name
        if args.verify:
            check(path.read_text(encoding="utf-8") == text, path)
        else:
            with path.open("x", encoding="utf-8") as stream:
                stream.write(text)
    print(summary)
