"""Small counterexamples which exercise time and support, independent of the benchmark."""
import unittest
from audit import replay, supported


def example(links, edits, rules, reference):
    events = [dict(pos=pos, target_fact_ids=[goal], forget_type="F1") for pos, goal, _ in edits]
    actions = [dict(position=pos, removed=drop) for pos, _, drop in edits]
    steps = {pos: {"replace": False} for pos, _, _ in edits}
    ref = dict(zip(("targets", "target_supported", "target_eliminated", "removed_turns",
                    "unrelated_facts", "unrelated_lost"), reference, strict=True))
    return replay("lexical", events, actions, [""] * len(links), links, steps, rules,
                  ref, {}, {}, {})


class TemporalTests(unittest.TestCase):
    def test_restore(self):
        stats = example([["a", "b"], [], ["a", "b"]], [(1, "a", [0])], {}, (1, 1, 0, 1, 1, 0))
        r = stats["requests"]
        self.assertEqual((r["blocked"], r["restored"], r["direct_loss_restored"]), (1, 1, 1))
        self.assertEqual(stats["final"]["blocked"], 0)

    def test_wrong_time(self):
        r = example([["x"], ["y"], [], [], []],
                    [(2, "x", [1]), (3, "y", [0]), (4, "x", [])], {}, (2, 2, 2, 2, 0, 0))["requests"]
        self.assertEqual((r["premature"], r["delayed"], r["repeated_absent"]), (1, 1, 1))
        self.assertEqual((r["newly_blocked"], r["blocked"], r["direct_loss"]), (0, 2, 1))

    def test_alternate_support(self):
        rules = {"x": {"a", "b"}, "late": {"x", "c"}}
        self.assertEqual(supported({"a", "b", "c"}, rules), {"a", "b", "c", "x", "late"})
        r = example([["x", "z"], ["a"], ["b"], []], [(3, "z", [0])], rules,
                    (1, 1, 1, 1, 3, 1))["requests"]
        self.assertEqual((r["direct_loss"], r["supported_loss"]), (1, 0))

    def test_derived_only_loss(self):
        r = example([["a"], ["b"], []], [(2, "a", [0])], {"x": {"a", "b"}},
                    (1, 1, 1, 1, 1, 0))["requests"]
        self.assertEqual((r["direct_loss"], r["supported_loss"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
