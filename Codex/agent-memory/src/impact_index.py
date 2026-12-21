"""Exact top-k membership after one deletion or replacement in a BM25 corpus.

One query per index. Edits are independent probes against a fixed base revision.
Rank by score descending, breaking ties by original position. The caller reads
in chronological order, so a permutation within the top k is immaterial.
"""
from collections import Counter
from heapq import heappush, heapreplace
from math import log

from retrieval import words


def vector(text, terms):
    tokens = words(text)
    c = Counter(tokens)
    return len(tokens), tuple(c[t] for t in terms)


def score(doc, avg, weights):
    length, counts = doc
    b = 1.5*(.25+.75*length/avg)
    return sum(w*f*2.5/(f+b) for w, f in zip(weights, counts) if f)


class ImpactIndex:
    def __init__(self, query, documents, k=5):
        if k < 1 or len(documents) <= k:
            raise ValueError("Need at least k+1 documents")
        self.k = k
        self.terms = sorted(set(words(query)))
        self.docs = tuple(vector(text, self.terms) for text in documents)
        self.n = len(self.docs)
        self.total = sum(length for length, _ in self.docs)
        self.df = tuple(sum(n > 0 for n in col) for col in zip(*(v for _, v in self.docs)))
        self.avg = max(1., self.total/self.n)
        self.weights = tuple(log((self.n+1)/(d+.5)) for d in self.df)
        self.old = [score(doc, self.avg, self.weights) for doc in self.docs]
        self.order = sorted(range(self.n), key=self.old.__getitem__, reverse=True)
        self.read = tuple(sorted(self.order[:k]))

    def _stats(self, i, new):
        length, old = self.docs[i]
        size = self.n - (new is None)
        new_length, counts = (0, (0,)*len(old)) if new is None else new
        avg = max(1., (self.total-length+new_length)/size)
        freq = [df-(a > 0)+(b > 0) for df, a, b in zip(self.df, old, counts)]
        weights = [log((size+1)/(d+.5)) for d in freq]
        return avg, weights, freq

    def full(self, i, new=None):
        """Strong control with the same pre-tokenized data and incremental DF."""
        avg, weights, _ = self._stats(i, new)
        scores = {j: score(new if j == i else doc, avg, weights)
                  for j, doc in enumerate(self.docs) if j != i or new is not None}
        return tuple(sorted(sorted(scores, key=scores.get, reverse=True)[:self.k]))

    def probe(self, i, new=None):
        """Return sorted membership and number of exact document scores evaluated."""
        avg, weights, freq = self._stats(i, new)
        ratios = [w/w0 for w, w0, d in zip(weights, self.weights, freq) if d]
        low = min(ratios, default=1.)*min(1., avg/self.avg)
        high = max(ratios, default=1.)*max(1., avg/self.avg)
        count = 0
        heap = []
        if new is not None:
            heappush(heap, (score(new, avg, weights), -i))
            count = 1
        if i not in self.read:
            worst = self.old[self.order[self.k-1]]*low
            best = max(self.old[self.order[self.k]]*high, heap[0][0] if heap else 0.)
            if worst > best+1e-10:
                return self.read, count
        # Any unvisited, unchanged candidate has score <= old[j] * high.
        # A strict margin is required even if the next tie would usually lose.
        for j in self.order:
            if j == i:
                continue
            if len(heap) == self.k and heap[0][0] > self.old[j]*high+1e-10:
                break
            pair = (score(self.docs[j], avg, weights), -j)
            count += 1
            if len(heap) < self.k:
                heappush(heap, pair)
            elif pair > heap[0]:
                heapreplace(heap, pair)
        return tuple(sorted(-j for _, j in heap)), count
