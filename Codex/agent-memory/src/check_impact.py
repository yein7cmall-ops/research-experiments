"""Small-corpus differential tests for deletions, replacements, ties and version reuse."""
from collections import Counter
import random
import unittest

from event_protocol import EventLogger
from impact_index import ImpactIndex, vector
from live_view import LiveView, cumulative
from retrieval import words
from retrieval_retraction import rank


def rebuild(query, docs, k):
    ids = [i for i, text in enumerate(docs) if text is not None]
    if len(ids) <= k:
        return tuple(ids)
    counts = {i: Counter(words(docs[i])) for i in ids}
    lengths = {i: sum(counts[i].values()) for i in ids}
    # Use fresh BM25 statistics. The reference returns five, so exercise k<=5.
    return tuple(sorted(rank(counts, lengths, ids, sorted(set(words(query))))[:k]))


class ImpactTests(unittest.TestCase):
    def test_randomized_against_full_ranking(self):
        rng = random.Random(132814)

        def text():
            return " ".join(rng.choices("a b c d e f g h i".split(), k=rng.randrange(24)))

        for _ in range(150):
            k = rng.randint(1, 5)
            q = text()
            docs = [text() for _ in range(rng.randint(k+1, 24))]
            idx = ImpactIndex(q, docs, k=k)
            live, edits = docs.copy(), {}
            for _ in range(18):
                i = rng.randrange(len(docs))
                value = rng.choice([None, text(), docs[i], "", "new unseen text"])
                v = None if value is None else vector(value, idx.terms)
                expected = rebuild(q, docs[:i]+[value]+docs[i+1:], k)
                self.assertEqual(idx.probe(i, v)[0], expected)
                self.assertEqual(idx.full(i, v), expected)
                edits[i], live[i] = v, value
                self.assertEqual(cumulative(idx, edits)[0], rebuild(q, live, k))

    def test_ties_no_terms_and_newly_matching_source(self):
        idx = ImpactIndex("", [""]*7)
        self.assertEqual(idx.probe(0)[0], (1, 2, 3, 4, 5))
        self.assertEqual(idx.probe(6)[0], (0, 1, 2, 3, 4))
        idx = ImpactIndex("new", [""]*7)
        self.assertEqual(idx.probe(6, vector("new", idx.terms))[0], (0, 1, 2, 3, 6))

    def test_live_replacement_unseen_and_no_op(self):
        view = LiveView("morning", ["notes"]*6, EventLogger())
        sources, token = view.capture()
        self.assertTrue(view.publish("Notes.", token))
        self.assertEqual(view.change(5, "notes"), (False, 0))
        self.assertFalse(view.change(5, "evening")[0])
        self.assertEqual(view.capture(), (sources, token))
        self.assertTrue(view.change(5, "morning")[0])
        self.assertEqual(view.store.retrieve("response"), {})
        self.assertFalse(view.publish("Notes.", token))
        self.assertTrue(view.change(5, "notes")[0])
        self.assertEqual(view.capture()[0], sources)
        self.assertFalse(view.publish("Notes.", token))
        self.assertTrue(view.publish("Fresh.", view.capture()[1]))
        for i in range(6):
            view.change(i, None)
        self.assertEqual(view.capture()[0], ())
        self.assertFalse(view.publish("Empty", view.capture()[1]))
        self.assertEqual(view.store.retrieve("response"), {})
        self.assertTrue(view.change(4, "Restored")[0])
        self.assertTrue(view.publish("New", view.capture()[1]))

    def test_read_text_changes_with_fixed_membership(self):
        view = LiveView("red", ["red", "red", "grey"], EventLogger(), k=2)
        start, token = view.capture()
        self.assertTrue(view.publish("Red", token))
        self.assertTrue(view.change(0, "RED")[0])
        fresh, current = view.capture()
        self.assertEqual([i for i, _ in start], [i for i, _ in fresh])
        self.assertNotEqual(token, current)
        self.assertFalse(view.publish("Red", token))


if __name__ == "__main__":
    unittest.main(verbosity=2)
