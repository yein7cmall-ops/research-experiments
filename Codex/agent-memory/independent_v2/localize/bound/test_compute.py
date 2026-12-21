"""Exhaustive utterance-level tests with no corpus text or third-party modules."""
from itertools import combinations
from random import Random
from unittest import TestCase, main
from compute import audit, prefixes, solve


def brute(live, targets, past, edges, budgets):
    # Enumerate raw utterance subsets, including distractions and partial cuts.
    def measure(removed):
        visible = set().union(*(ids for i, ids in live.items() if i not in removed))
        def has(f):
            if f in visible:
                return True
            if not edges[f]:
                return False
            return all(has(parent) for parent in edges[f])
        return visible, {f for f in targets if has(f)}
    initial, eligible = measure(())
    guard = initial - targets - past
    scores = {}
    for size in range(min(max(budgets), len(live)) + 1):
        for deletion in combinations(live, size):
            left, remain = measure(deletion)
            scores[frozenset(deletion)] = ((len(remain) - len(eligible), len(guard - left), size),
                                            len((targets & initial) - left))
    result = {}
    for b in budgets:
        choices = [s for d, s in scores.items() if len(d) <= b]
        result[b] = min(k for k, _ in choices), max(k for _, k in choices)
    return result, scores


class ExactTest(TestCase):
    def compare(self, live, targets, past, edges):
        budgets = (0, 1, 2, 3, 5, 10, 20)
        got = solve(live, targets, past, edges, budgets)
        audit(live, targets, past, edges, got)
        expected, scores = brute(live, targets, past, edges, budgets)
        for b in budgets:
            row = got["curve"][str(b)]
            best, direct = expected[b]
            self.assertEqual(best, (-row["blocked"], row["loss"], row["removed"]))
            self.assertEqual(scores[frozenset(row["witness"])][0], best)
            self.assertEqual(direct, row["direct_blocked"])
        return got

    def test_random_dags(self):
        rng = Random(6179)
        for _ in range(400):
            facts = range(rng.randrange(1, 10))
            edges = {f: tuple(rng.sample(range(f), rng.randint(0, min(f, 3)))) for f in facts}
            live = {3*i: {f for f in facts if rng.random() < .26} for i in range(rng.randrange(10))}
            targets = set(rng.sample(facts, rng.randint(1, len(facts))))
            past = {f for f in facts if rng.random() < .2}
            self.compare(live, targets, past, edges)

    def test_shared_and_nested(self):
        edges = {0: (), 1: (), 2: (0, 1), 3: (2,), 4: (), 5: ()}
        live = {0: {0, 4}, 3: {1}, 7: {2, 5}, 9: {1}}
        result = self.compare(live, {2, 3}, set(), edges)["curve"]
        self.assertEqual((result["1"]["direct_blocked"], result["1"]["blocked"]), (1, 0))
        self.assertEqual((result["2"]["blocked"], result["2"]["loss"]), (2, 3))
        # More removals can minimize collateral. Revoke a previously requested
        # parent instead of losing another protected label.
        result = self.compare(live, {2, 3}, {1}, edges)["curve"]
        self.assertEqual(result["3"]["witness"], [3, 7, 9])
        self.assertEqual(result["3"]["loss"], 1)

    def test_prefix(self):
        def fixture(future_target, future_label):
            requests = [{"position": {"session_index": 0, "turn_index": i}, "target_fact_ids": [f]}
                        for i, f in ((1, 0), (3, 1), (5, future_target))]
            turns = [{"speaker": "user", "linked_fact_ids": labels}
                     for labels in ([0, 1, 2], [3], [1], [4], [future_label], [5])]
            return {"sessions": [{"turns": turns}], "control_sessions": [{"turns": turns}],
                    "forget_requests": requests}
        original = list(prefixes(fixture(2, 2)))
        changed = list(prefixes(fixture(1, 0)))
        self.assertEqual(original[:2], changed[:2])
        pos, live, targets, past = original[1]
        self.assertEqual((pos, live, targets, past), (3, {0: {0, 1, 2}, 2: {1}}, {1}, {0}))
        got = self.compare(live, targets, past, {i: () for i in range(6)})
        self.assertEqual((got["protected"], got["curve"]["3"]["loss"]), (1, 1))


if __name__ == "__main__":
    main()
