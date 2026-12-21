import unittest

from judge import grade


P = dict(id="a", kind="自定义任务", goal={"版本": "新"}, ask="avoid")
T = dict(id="a", result={"版本": "新"}, questions=0, exposed=False)


class GradeTests(unittest.TestCase):
    def test_partial_goal_and_report(self):
        report = grade([P], [dict(T, result={"版本": "新", "附加": "忽略"})])
        self.assertEqual(report, {
            "n": 1, "correct": 1, "strict": 1, "needless": 0, "missed": 0, "exposed": 0,
            "rows": [dict(id="a", kind="自定义任务", correct=True, strict=True,
                          needless=False, missed=False, exposed=False)],
        })
        for k, v in report.items():
            if k != "rows":
                self.assertIs(type(v), int)
                if k != "n":
                    self.assertIs(type(report["rows"][0][k]), bool)

    def test_conflict_missing_field_and_abstention(self):
        p = dict(P, goal={"版本": "新", "格式": "文本"})
        for result in ({"版本": "旧", "格式": "文本"}, {"版本": "新"}, {}):
            with self.subTest(result=result):
                row = grade([p], [dict(T, result=result)])["rows"][0]
                self.assertIs(row["correct"], False)
                self.assertIs(row["strict"], False)

    def test_always_asking(self):
        plan = [dict(P, id=k, ask=k) for k in ("must", "avoid", "free")]
        trace = [dict(T, id=p["id"], questions=1) for p in plan]
        report = grade(plan, trace)
        self.assertEqual((report["correct"], report["strict"], report["needless"]), (3, 2, 1))
        self.assertEqual([(r["id"], r["strict"], r["needless"]) for r in report["rows"]],
                         [("must", True, False), ("avoid", False, True), ("free", True, False)])

    def test_guess_exposure_and_free_choice(self):
        plan = [dict(P, ask="must"), dict(P, id="b"), dict(P, id="c", ask="free")]
        report = grade(plan, [T, dict(T, id="b", exposed=True), dict(T, id="c")])
        self.assertEqual((report["correct"], report["strict"], report["missed"], report["exposed"]),
                         (3, 1, 1, 1))
        self.assertEqual([(r["strict"], r["missed"], r["exposed"]) for r in report["rows"]],
                         [(False, True, False), (False, False, True), (True, False, False)])

    def test_flags_even_when_incorrect(self):
        report = grade([P], [dict(T, result={}, questions=1, exposed=True)])
        self.assertEqual((report["correct"], report["needless"], report["exposed"]), (0, 1, 1))

    def test_empty_missing_duplicate_or_misaligned(self):
        p, t = dict(P, id="b"), dict(T, id="b")
        for plan, trace in [([], []), ([P], []), ([P], [T, t]), ([P, p], [T]),
                            ([P, P], [T, T]), ([P, p], [T, T]), ([P, p], [t, T]),
                            ((P,), [T]), ([P], (T,)), ([None], [T]), ([P], [[]])]:
            with self.subTest(plan=plan, trace=trace), self.assertRaises(ValueError):
                grade(plan, trace)

    def test_exact_keys(self):
        for side, item in enumerate((P, T)):
            for key in (*item, "extra"):
                args = [[P], [T]]
                args[side] = [item | {"extra": 1} if key == "extra" else
                              {k: v for k, v in item.items() if k != key}]
                with self.subTest(side=side, key=key), self.assertRaises(ValueError):
                    grade(*args)

    def test_invalid_values(self):
        bad_fields = [None, [], {"": "x"}, {1: "x"}, {"x": ""}, {"x": 1}]
        for value in ("", 1, [], None):
            with self.subTest(id=value), self.assertRaises(ValueError):
                grade([dict(P, id=value)], [dict(T, id=value)])
        for key, values in [("kind", ["", 1]), ("ask", ["", "other", []]),
                            ("goal", [*bad_fields, {}]), ("result", bad_fields),
                            ("questions", [True, False, 0.0, -1, 2, "1"]),
                            ("exposed", [0, 1, "false", None])]:
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    if key in P:
                        grade([P | {key: value}], [T])
                    else:
                        grade([P], [T | {key: value}])
