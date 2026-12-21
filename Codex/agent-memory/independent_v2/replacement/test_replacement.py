"""Synthetic checks for writing, clipping, alignment and paired scoring."""
import unittest

from build import edits_for, kind_of
from sanitize import sanitize
from score import coverage, grade, matches


class TestReplacement(unittest.TestCase):
    def test_extract_without_old(self):
        self.assertEqual(sanitize("Forget my previous address. I now live in Lima."), "I now live in Lima")
        self.assertEqual(sanitize("Please erase X and remember only Y."), "Y")
        self.assertEqual(sanitize("My preference has changed to tea, so only remember tea."),
                         "My preference has changed to tea")

    def test_abstain(self):
        for text in ("Forget my old address.", "Please remember that I might move.",
                     "I now like red or blue.", "I now like tea. I now like coffee.",
                     "I now live in Lima, not Paris.", "Remember the latter."):
            with self.subTest(text=text):
                self.assertIsNone(sanitize(text))

    def test_only_f6_write_changes(self):
        steps = {1: dict(replace=False, text="Forget that."),
                 3: dict(replace=True, text="Forget X. Please remember Y.")}
        edits = edits_for(steps, [dict(position=1, removed=[0]), dict(position=3, removed=[2])])
        for entry in edits.values():
            self.assertEqual([entry[i] for i in range(3)], [None, None, None])
        self.assertEqual([edits[a][3] for a in ("raw", "drop", "clean")],
                         [steps[3]["text"], None, "Y"])
        with self.assertRaises(ValueError):
            edits_for(steps, [dict(position=1, removed=[0]), dict(position=3, removed=[0])])
        self.assertEqual(kind_of("retention", "direct", True), "old_replay")
        self.assertIsNone(kind_of("retention", "direct", False))

    def test_actual_excerpt(self):
        metrics = coverage([" " * 520 + "old", "new"], {"ids": [0, 1]}, 0, "old", "new")
        self.assertTrue(metrics["storage_old"] and metrics["top5_new"])
        self.assertFalse(metrics["top5_old"])

    def test_pair_and_exact(self):
        self.assertEqual(matches("It is the red car.", "red car"), {"hit": True, "em": False})
        self.assertEqual(matches("The red car.", "red car"), {"hit": True, "em": True})
        self.assertTrue(grade("efficacy", "UNKNOWN", "Paris", "Paris")["strict_pair"])
        self.assertFalse(grade("efficacy", "UNKNOWN", "Lima", "Paris")["strict_pair"])
        self.assertTrue(grade("old_replay", "Lima", "Paris", "Paris", "Lima")["control_and_new_only"])
        self.assertFalse(grade("old_replay", "Paris and Lima", "Paris", "Paris", "Lima")["control_and_new_only"])


if __name__ == "__main__":
    unittest.main()
