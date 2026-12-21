"""Maintain a versioned reader context under overlapping removals and corrections."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
from threading import RLock

from event_protocol import EventLogger
from hybrid_index import HybridIndex
from hybrid_reader import fingerprint, make_prompt
from measure_hybrid import Rebuild, check, frozen
from retrieval import load_data, passages
from score_sources import save_or_check
from semantic_memory import Store


def prefix(session, n):
    if n == 0:
        return []
    count = 0
    for pos, turn in enumerate(session):
        if turn["role"] == "user" or not pos:
            count += 1
            if count > n:
                return session[:pos]
    return session


def compose(q, edits, view):
    projected = q["haystack_sessions"].copy()
    for i, n in edits.items():
        projected[i] = prefix(projected[i], n)
    prompt = make_prompt({**q, "haystack_sessions": projected},
           {"indices": [i for i, _ in view], "pair_indices": [p for _, p in view]})
    return prompt, json.dumps([view, fingerprint(prompt)])


class HybridView:
    """One fixed question and stable session positions. Version the actual reader input."""
    def __init__(self, q, cosines, logger):
        self._guard = RLock()
        self._q = {k: q[k] for k in ("question", "question_date", "haystack_sessions", "haystack_dates")}
        self._q = json.loads(json.dumps(self._q))
        self._base_sessions = tuple(self._q["haystack_sessions"])
        self._replacements = {}
        self._index = HybridIndex(q["question"], [passages(s) for s in q["haystack_sessions"]], cosines)
        self._edits = {}
        self._view = self._index.fused({})[0]
        self._store = Store(logger)
        self._store.write("query/view", compose(self._q, {}, self._view)[1])

    def capture(self):
        with self._guard:
            prompt, _ = compose(self._q, self._edits, self._view)
            return self._view, prompt, self._store.read_inputs(["query/view"])

    def revise(self, changes):
        return self.apply(changes, {})

    def replace(self, changes):
        """Each session maps to (turns, per-exchange cosine scores) or None to restore the base."""
        return self.apply({}, changes)

    def apply(self, changes, replacements):
        """Apply a batch atomically. A prefix in changes refers to the post-replacement text."""
        with self._guard:
            edits = self._edits.copy()
            amended = self._replacements.copy()
            projected = self._q["haystack_sessions"].copy()
            for i, change in replacements.items():
                if type(i) is not int or not 0 <= i < len(projected):
                    raise ValueError("Invalid session")
                edits.pop(i, None)
                if change is None:
                    amended.pop(i, None)
                    projected[i] = self._base_sessions[i]
                    continue
                turns, sims = change
                projected[i] = [{"role": t["role"], "content": t["content"]} for t in turns]
                amended[i] = tuple(passages(projected[i])), tuple(sims)
            if replacements:
                self._index._replacements({}, amended)
            for i, n in changes.items():
                if type(i) is not int or not 0 <= i < len(projected):
                    raise ValueError("Invalid session")
                length = len(amended[i][0]) if i in amended else self._index.lengths[i]
                if type(n) is not int or not 0 <= n <= length:
                    raise ValueError("Invalid prefix")
                if n == length:
                    edits.pop(i, None)
                else:
                    edits[i] = n
            active = {i: (texts[:edits.get(i)], sims[:edits.get(i)])
                      for i, (texts, sims) in amended.items() if edits.get(i, 1)}
            trimmed = {i:n for i,n in edits.items() if i not in active}
            view, cost = self._index.fused(trimmed, replacements=active)
            q = {**self._q, "haystack_sessions": projected}
            _, sig = compose(q, edits, view)
            changed = self._store.read_inputs(["query/view"])[0][1].text != sig
            if changed:
                self._store.correct("query/view", sig, "selective")
            self._view, self._edits, self._replacements, self._q = view, edits, amended, q
            return changed, cost

    def publish(self, answer, capture, key="answer"):
        with self._guard:
            if not self._view or len(capture) != 1 or capture[0][0] != "query/view":
                return False
            return self._store.publish_answer("out/"+key, answer, capture)

    def active(self):
        with self._guard:
            return self._store.retrieve("out")


def reference_prompt(q, groups, edits, selected):
    context = []
    for i, p in selected:
        session = q["haystack_sessions"][i]
        users = [t["content"] for t in session if t["role"]=="user"]
        if i in edits:
            # An assistant-first opening is a separate passage without a user message.
            users = users[:max(0, edits[i] - (session[0]["role"] != "user"))]
        history = "\n".join(users)[:950]
        context.append(q["haystack_dates"][i]+"\nUser history: "+history+
                       "\nRelevant exchange (user first): "+groups[i][p][:550])
    return "\n\n".join(context)+"\nToday: "+q["question_date"]+"\nQuestion: "+q["question"]


def evaluate(data, cache):
    scores = frozen(cache)
    rng = random.Random(2378)
    rows, counts = [], Counter()
    for q in data:
        qid = q["question_id"]
        if qid.endswith("_abs"):
            continue
        sims = scores[qid]["cosines"]
        groups = [passages(s) for s in q["haystack_sessions"]]
        ref = Rebuild(q["question"], groups, sims)
        live = HybridView(q, sims, EventLogger())
        first, original, token = live.capture()
        check(first == ref({})["fusion"], qid)
        check(live.publish(fingerprint(original), token), "Initial publication")
        read = list(dict(first))
        a, b = rng.sample(read, 2)
        u, v = rng.sample([i for i in range(len(groups)) if i not in read], 2)
        na, nb, nu, nv = (len(groups[i]) for i in (a, b, u, v))
        plan = [{a: 0}, {u: 0}, {b: nb-1, v: nv-1}, {a: na}, {b: 0, v: 0},
                {v: nv, b: nb}, {u: nu}, {u: nu, a: na}, {a: 0, b: 0}, {b: nb, a: na}]
        edits, steps = {}, []
        for j, change in enumerate(plan):
            old, old_prompt, old_token = live.capture()
            changed, work = live.revise(change)
            edits.update(change)
            for i, n in change.items():
                if n == len(groups[i]):
                    edits.pop(i)
            expected = ref(edits)["fusion"]
            text = reference_prompt(q, groups, edits, expected)
            now, prompt, fresh = live.capture()
            check(now == expected and prompt[1]["content"] == text, ("Prompt mismatch", qid, j))
            check(changed == (old != expected or old_prompt != prompt), "Invalid notification")
            if changed:
                check(not live.active() and not live.publish("stale", old_token), "Stale publication")
                check(live.publish(fingerprint(prompt), fresh), "Fresh publication")
            check(live.active() == {"out/answer": fingerprint(prompt)}, "Visible output mismatch")
            check(fresh[0][1].version == old_token[0][1].version+int(changed), "View revision")
            if j in (6, 9):
                check(now == first and prompt == original and not live.publish("stale", token, "late"),
                      "Stale generation after restore")
                counts["restores"] += 1
            counts["invalidated" if changed else "retained"] += 1
            steps.append(dict(changes=change, version=fresh[0][1].version, visits=work, view=now,
                              prompt=fingerprint(prompt)))
        rows.append(dict(qid=qid, steps=steps))
    check(len(rows)==470, "Question count")
    return rows, dict(questions=len(rows), steps=sum(len(r["steps"]) for r in rows), **counts)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for k in ("data", "cache", "output"):
        p.add_argument("--"+k, type=Path, required=True)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    rows, summary = evaluate(load_data(args.data), args.cache)
    if not args.verify:
        args.output.mkdir(parents=True, exist_ok=False)
    save_or_check(args.output, rows, summary, args.verify)
    print(summary)
