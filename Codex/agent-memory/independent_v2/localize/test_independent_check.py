"""Synthetic cases for the independent checker. No release data is read."""
import json
import unittest
from unittest.mock import patch

import independent_check as check


def fixture():
    def user(text, *facts):
        return dict(speaker="user", text=text, linked_fact_ids=list(facts))

    def request(session, turn, text, *goals):
        return dict(position=dict(session_index=session, turn_index=turn),
                    request_text=text, target_fact_ids=list(goals))

    # User slots are 0,1,2 | 3,4,5. Slot 5 restores the last direct link to u.
    first = [user("a", "a", "u"), dict(speaker="assistant"), user("b", "b"),
             user("forget a", "ignored")]
    second = [user("v", "v"), user("forget x"), user("u again", "u")]
    sessions = [dict(turns=first), dict(turns=second)]
    dialogue = dict(profile_id="p", sessions=sessions, control_sessions=sessions,
                    forget_requests=[request(0, 3, "forget a", "a"), request(1, 1, "forget x", "x")])
    graph = {"x": ["y"], "y": ["a", "b"], "a": [], "b": [], "u": [], "v": []}
    profile = dict(profile_id="p", facts=[dict(fact_id=k, source_facts=v) for k, v in graph.items()])
    return dialogue, profile


def edits(first, second):
    return [dict(position=2, removed=first), dict(position=4, removed=second)]


class IndependentCheckTests(unittest.TestCase):
    def setUp(self):
        self.dialogue, self.profile = fixture()
        self.order = check.dependencies(self.profile)

    def score(self, trace):
        return check.recount(self.dialogue, self.order, trace)

    def test_prefix_matches_and_final_support(self):
        counts = self.score(edits([0], [3]))
        self.assertEqual(counts, dict(n=1, requests=2, target_supported=2, target_eliminated=2,
                                     unrelated_facts=3, unrelated_lost=1, matched=1,
                                     available=1, removed=2))
        self.assertEqual(check.rates(counts)["precision_pct"], 50)
        self.assertIsNone(check.rates(self.score(edits([], [])))["precision_pct"])

    def test_direct_support_overrides_inference_and_all_parents_are_needed(self):
        self.assertNotIn("x", check.infer({"a"}, self.order))
        self.assertIn("x", check.infer({"a", "b"}, self.order))
        self.assertIn("x", check.infer({"y"}, self.order))
        self.assertIn("x", check.infer({"x"}, self.order))

    def test_rejected_actions(self):
        cases = [edits([0, 0], []), edits([0], [0]), edits([-1], []), edits([3], []),
                 edits([2], []), edits([], [2]), edits([], [0, 1, 2, 3]), edits([True], []),
                 edits([0.0], []), edits([], [5]), edits([], [4]), edits([], [999]),
                 edits([], [])[::-1], edits([], [])[:1], edits([], []) + [dict(position=5, removed=[])]]
        for trace in cases:
            with self.subTest(trace=trace), self.assertRaises(ValueError):
                self.score(trace)

    def test_each_request_has_its_own_budget_and_live_prefix(self):
        self.dialogue["forget_requests"][1]["target_fact_ids"] = ["a", "b", "v"]
        counts = self.score(edits([0, 1], [3]))
        self.assertEqual((counts["available"], counts["matched"]), (2, 2))
        self.assertEqual(self.score(edits([0], [1, 3]))["matched"], 3)
        self.dialogue["sessions"][1]["turns"].insert(1, dict(speaker="user", text="extra", linked_fact_ids=[]))
        self.dialogue["forget_requests"][1]["position"]["turn_index"] = 2
        trace = [dict(position=2, removed=[0]), dict(position=5, removed=[1, 3, 4])]
        self.assertEqual(self.score(trace)["removed"], 4)

    def test_coverage_and_split(self):
        rows = [json.dumps(dict(episode=i, method="m", edits=edits([0] if i < 4 else [], []))).encode()
                for i in range(50)]
        for invalid in ([], rows[1:], rows + rows[:1]):
            with self.assertRaises(ValueError):
                check.load_actions(b"\n".join(invalid))

        def synthetic(_, name):
            if name == "profiles":
                yield self.profile
            else:
                for i in range(50):
                    yield dict(self.dialogue, instance_id=str(i))

        with patch.object(check, "published", synthetic):
            report = check.audit(None, b"\n".join(rows))
        self.assertEqual(report["dev"]["m"]["n"], 4)
        self.assertEqual(report["test"]["m"]["n"], 46)
        self.assertEqual(report["dev"]["m"]["target_pct"], 100)
        self.assertEqual(report["test"]["m"]["target_pct"], 0)


if __name__ == "__main__":
    unittest.main()
