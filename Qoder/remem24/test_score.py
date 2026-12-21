"""全部输入输出都在内存中，不读取真实题目或创建临时文件。"""

import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import score


SINGLE = "explicit_single"
MULTI = "implicit_multi"
GOLD = {
    "s1": {"split": SINGLE, "labels": "A", "cluster": "q1"},
    "s2": {"split": SINGLE, "labels": "B", "cluster": "q1"},
    "s3": {"split": SINGLE, "labels": "C", "cluster": "q1"},
    "m1": {"split": MULTI, "labels": "ABC", "cluster": "q2"},
    "m2": {"split": MULTI, "labels": "BCA", "cluster": "q2"},
    "other": {"split": "implicit_single", "labels": "B", "cluster": "q1"},
}
SINGLES = [{"id": "s1", "pred": "A", "extra": 17},
           {"id": "s2", "pred": "B"}, {"id": "s3", "pred": "C"}]
MULTIS = [{"id": "m1", "pred": "AXC"}, {"id": "m2", "pred": "BCA"}]


def jsonl(rows):
    return "\n".join(json.dumps(row) for row in rows)


def cli(rows, *options, baseline=None, gold=GOLD):
    files = {"g": json.dumps(gold), "p": rows if isinstance(rows, str) else jsonl(rows)}
    argv = ["g", "p", *options]
    if baseline is not None:
        files["b"] = jsonl(baseline)
        argv.extend(["--baseline", "b"])

    def memory_open(path, **kwargs):
        return io.StringIO(files[path])

    output = io.StringIO()
    with patch.object(score, "open", memory_open, create=True), redirect_stdout(output):
        status = score.main(argv)
    return status, json.loads(output.getvalue())


class ScoreTests(unittest.TestCase):
    def test_one_complete_split_invalid_char_only_loses_one_position(self):
        status, report = cli(MULTIS)
        self.assertEqual(status, 0)
        self.assertTrue(report["ok"])
        self.assertEqual(report["splits"], [MULTI])
        stats = report["overall"]
        self.assertEqual(stats["questions"], 2)
        self.assertEqual(stats["total"], 6)
        self.assertEqual(stats["invalid"], 1)
        self.assertEqual(stats["invalid_questions"], 1)
        self.assertEqual(stats["confusion"]["B"], {"A": 0, "B": 1, "C": 0, "?": 1})
        self.assertEqual(stats["recall"], {"A": 1, "B": 0.5, "C": 1})
        self.assertAlmostEqual(stats["macro_f1"], 8 / 9)
        self.assertEqual(stats["accuracy"], 5 / 6)
        self.assertEqual(stats["multi_exact_match"], 0.5)
        self.assertNotIn("baseline", stats)

    def test_multiple_splits_weight_by_positions_not_questions(self):
        status, report = cli(MULTIS + SINGLES)
        self.assertEqual(status, 0)
        self.assertEqual(report["splits"], [SINGLE, MULTI])
        self.assertEqual(report["overall"]["accuracy"], 8 / 9)
        self.assertEqual(report["overall"]["multi_questions"], 2)
        self.assertEqual(report["overall"]["multi_exact_match"], 0.5)
        single = report["by_split"][SINGLE]
        self.assertEqual(single["accuracy"], 1)
        self.assertIsNone(single["multi_exact_match"])
        self.assertIsNone(single["multi_exact_match_ci95"])
        self.assertEqual(report["by_split"][MULTI]["correct"], 5)

    def test_explicit_filter_and_shared_cluster_across_splits(self):
        rows = SINGLES + MULTIS + [{"id": "other", "pred": "A"}]
        status, report = cli(rows, "--split", "implicit_single", "--split", SINGLE)
        self.assertEqual(status, 0)
        stats = report["overall"]
        self.assertEqual(stats["clusters"], 1)
        self.assertEqual(stats["accuracy_ci95"], [0.75, 0.75])
        self.assertEqual(stats["confusion"]["B"]["A"], 1)
        self.assertAlmostEqual(stats["macro_f1"], 7 / 9)

    def test_paired_bootstrap_resamples_whole_unequal_clusters(self):
        # q1 有 3 位，q2 有 6 位。每个 cluster 内模型都比基线高 1/3。
        rows = SINGLES + [{"id": "m1", "pred": "AAA"}, {"id": "m2", "pred": "BBB"}]
        base = [{"id": "m2", "pred": "CAB"}, {"id": "m1", "pred": "BCA"},
                {"id": "s3", "pred": "A"}, *SINGLES[:2]]
        status, report = cli(rows, baseline=base)
        self.assertEqual(status, 0)
        stats = report["overall"]
        self.assertEqual(stats["clusters"], 2)
        self.assertEqual(stats["accuracy"], 5 / 9)
        low, high = stats["accuracy_ci95"]
        self.assertAlmostEqual(low, 1 / 3)
        self.assertAlmostEqual(high, 1)
        self.assertEqual(stats["baseline"]["accuracy"], 2 / 9)
        low, high = stats["baseline"]["accuracy_ci95"]
        self.assertAlmostEqual(low, 0)
        self.assertAlmostEqual(high, 2 / 3)
        self.assertAlmostEqual(stats["delta"]["accuracy"], 1 / 3)
        for bound in stats["delta"]["accuracy_ci95"]:
            self.assertAlmostEqual(bound, 1 / 3)
        self.assertEqual(stats["delta"]["multi_exact_match_ci95"], [0, 0])
        self.assertEqual(report, cli(rows[::-1], baseline=base[::-1])[1])

    def test_partial_split_and_bad_lengths_rejected_with_full_denominators(self):
        rows = [SINGLES[0], {"id": "m1", "pred": "AB"}, {"id": "m2", "pred": "BCAA"}]
        status, report = cli(rows)
        self.assertNotEqual(status, 0)
        self.assertFalse(report["ok"])
        self.assertEqual({e["id"]: e["error"] for e in report["errors"]}, {
            "s2": "missing_id", "s3": "missing_id",
            "m1": "length_mismatch", "m2": "length_mismatch",
        })
        stats = report["overall"]
        self.assertEqual(stats["total"], 9)
        self.assertEqual(stats["accuracy"], 1 / 9)
        self.assertEqual(stats["invalid"], 8)
        self.assertEqual(stats["multi_exact_match"], 0)

    def test_missing_or_nonstring_pred_is_not_dropped(self):
        status, report = cli([{"id": "m1"}, {"id": "m2", "pred": ["B", "C", "A"]}])
        self.assertNotEqual(status, 0)
        self.assertEqual(report["overall"]["invalid"], 6)
        self.assertEqual(report["overall"]["correct"], 0)
        self.assertEqual([e["error"] for e in report["errors"]], ["invalid_pred"] * 2)

    def test_empty_input_and_explicitly_absent_split(self):
        for options, total in [((), 10), (("--split", MULTI), 6)]:
            with self.subTest(options=options):
                status, report = cli([], *options)
                self.assertNotEqual(status, 0)
                self.assertEqual(report["overall"]["total"], total)
                self.assertEqual(report["overall"]["invalid"], total)
                self.assertEqual(report["overall"]["accuracy"], 0)

    def test_missing_baseline_is_scored_on_same_ids(self):
        status, report = cli(SINGLES, baseline=SINGLES[:1])
        self.assertNotEqual(status, 0)
        self.assertEqual({e["source"] for e in report["errors"]}, {"baseline"})
        stats = report["overall"]
        self.assertEqual(stats["baseline"]["total"], 3)
        self.assertEqual(stats["baseline"]["invalid"], 2)
        self.assertAlmostEqual(stats["delta"]["accuracy"], 2 / 3)

    def test_reject_unknown_duplicate_or_malformed_input(self):
        for rows, message in [([{"id": "ghost", "pred": "A"}], "unknown id"),
                              (SINGLES * 2, "duplicate id"),
                              ('{"id":"s1","id":"s2"}', "duplicate JSON key"),
                              ("{", "p:1:")]:
            with self.subTest(message=message):
                status, report = cli(rows)
                self.assertNotEqual(status, 0)
                self.assertIn(message, report["errors"][0]["error"])
                self.assertNotIn("overall", report)
        self.assertNotEqual(cli(SINGLES, baseline=SINGLES * 2)[0], 0)
        self.assertNotEqual(cli(SINGLES, "--split", "unknown")[0], 0)
        self.assertNotEqual(cli([], gold={"x": {"split": SINGLE, "labels": "?", "cluster": "q"}})[0], 0)


if __name__ == "__main__":
    unittest.main()
