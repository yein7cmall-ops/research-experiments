"""Exact top-k retrieval after removals and replacements in a fusion corpus.

The retained prefix length for each session determines which exchanges remain.
Cosines belong to immutable passages. Local and global BM25 use distinct corpus
statistics. Extrema are found before pruning any fused candidate.
"""
from collections import Counter
from heapq import heappush, heapreplace
from math import isfinite, log
from retrieval import words


EPS = 1e-10


def sparse(text, terms):
    tokens = words(text)
    counts = Counter(tokens)
    return len(tokens), tuple((i, counts[t]) for i, t in enumerate(terms) if counts[t])


def merge(docs):
    counts = Counter()
    for _, freqs in docs:
        for t, f in freqs:
            counts[t] += f
    return sum(n for n, _ in docs), tuple(sorted(counts.items()))


def stats(docs, width):
    freq = [0]*width
    length = n = 0
    for size, counts in docs:
        n += 1
        length += size
        for t, _ in counts:
            freq[t] += 1
    return n, length, freq


def weights(n, length, df):
    return max(1., length/n), tuple(log((n+1)/(d+.5)) for d in df)


def value(doc, avg, idf):
    size, counts = doc
    norm = 1.5*(.25+.75*size/avg)
    return sum(idf[t]*f*2.5/(f+norm) for t, f in counts)


class Channel:
    def __init__(self, groups, width):
        self.groups = groups
        self.base = stats((d for g in groups for d in g), width)
        self.avg, self.idf = weights(*self.base)
        self.raw = tuple(tuple(value(d, self.avg, self.idf) for d in g) for g in groups)

    def update(self, changes):
        n, length, prior = self.base
        df = prior.copy()
        for i, after in changes.items():
            for group, step in ((self.groups[i], -1), (after, 1)):
                n += len(group)*step
                for size, counts in group:
                    length += size*step
                    for t, _ in counts:
                        df[t] += step
        avg, idf = weights(n, length, df)
        ratios = [w2/w1 for w1, w2, d in zip(self.idf, idf, df) if d]
        return (avg, idf, min(ratios, default=1.)*min(1., avg/self.avg),
                max(ratios, default=1.)*max(1., avg/self.avg))


class Normalized:
    """Evaluate a session maximum only when an extremum or a rank requires it."""
    def __init__(self, channel, changes, ids, exhaustive):
        self.channel, self.changes = channel, changes
        self.avg, self.idf, lo, hi = channel.update(changes)
        self.exact, self.count = {}, 0
        if exhaustive:
            for i in ids:
                self.get(i)
            self.low = min(self.exact.values())
            self.high = max(self.exact.values())
            self.upper = self.exact
        else:
            self.upper, lower = {}, {}
            for i in ids:
                if i in changes:
                    self.upper[i] = lower[i] = self.get(i)
                else:
                    v = max(channel.raw[i])
                    if not v:
                        self.exact[i] = 0.
                    lower[i], self.upper[i] = v*lo, v*hi
            self.low, self.high = float("inf"), -float("inf")
            for i in sorted(ids, key=lower.get):
                if lower[i] > self.low+EPS or self.low == 0.:
                    break
                self.low = min(self.low, self.get(i))
            for i in sorted(ids, key=self.upper.get, reverse=True):
                if self.upper[i] < self.high-EPS or self.upper[i] == self.high == 0.:
                    break
                self.high = max(self.high, self.get(i))
        self.span = max(1e-8, self.high-self.low)

    def get(self, i):
        if i not in self.exact:
            docs = self.changes.get(i, self.channel.groups[i])
            self.count += len(docs)
            self.exact[i] = max(value(doc, self.avg, self.idf) for doc in docs)
        return self.exact[i]

    def scaled(self, i, bound):
        if not bound or i in self.exact:
            return (self.get(i)-self.low)/self.span
        return min(1., (self.upper[i]+EPS-self.low)/self.span)


class HybridIndex:
    def __init__(self, query, groups, similarities, k=5):
        if k < 1 or not groups or not all(groups):
            raise ValueError("Require nonempty groups and a positive budget")
        if len(similarities) != sum(map(len, groups)) or not all(map(isfinite, similarities)):
            raise ValueError("Expected one finite cosine per exchange")
        self.k, self.lengths = k, tuple(map(len, groups))
        self.terms = sorted(set(words(query)))
        local = tuple(tuple(sparse(p, self.terms) for p in g) for g in groups)
        self.pairs = Channel(local, len(self.terms))
        self.flat = Channel(tuple((merge(g),) for g in local), len(self.terms))
        self.dense = []
        j = 0
        for n in self.lengths:
            running, arr = (-float("inf"), -1), []
            for p, v in enumerate(similarities[j:j+n]):
                if v > running[0]:
                    running = v, p
                arr.append(running)
            self.dense.append(tuple(arr))
            j += n
        self.order = sorted(range(len(groups)), key=lambda i: -self.dense[i][-1][0])

    def check(self, edits):
        if any(type(i) is not int or not 0 <= i < len(self.lengths) or
               type(n) is not int or not 0 <= n <= self.lengths[i] for i, n in edits.items()):
            raise ValueError("Invalid retained prefix length")

    def _replacements(self, edits, replacements):
        updated = {}
        for i, (texts, scores) in (replacements or {}).items():
            if (type(i) is not int or not 0 <= i < len(self.lengths) or i in edits or
                    not texts or len(texts) != len(scores) or not all(isinstance(t, str) for t in texts)
                    or not all(map(isfinite, scores))):
                raise ValueError("Invalid or overlapping replacement")
            j = max(range(len(scores)), key=scores.__getitem__)
            updated[i] = (scores[j], j)
        return updated

    def dense_view(self, edits, *, replacements=None):
        self.check(edits)
        updated = self._replacements(edits, replacements)
        found = []
        def visit(i, best):
            v, p = best
            candidate = (v, -i, p)
            if len(found) < self.k:
                heappush(found, candidate)
            elif candidate > found[0]:
                heapreplace(found, candidate)
        # Replacements can increase a formerly unread session's score.
        for i, best in updated.items():
            visit(i, best)
        for i in self.order:
            if i in updated:
                continue
            if len(found) == self.k and self.dense[i][-1][0] < found[0][0]:
                break
            n = edits.get(i, self.lengths[i])
            if n:
                visit(i, self.dense[i][n-1])
        return tuple(sorted((-i, p) for _, i, p in found))

    def fused(self, edits, exhaustive=False, *, replacements=None):
        self.check(edits)
        updated = self._replacements(edits, replacements)
        ids = [i for i in range(len(self.lengths)) if edits.get(i, self.lengths[i])]
        best = {i: self.dense[i][edits.get(i, self.lengths[i])-1] for i in ids}
        best.update(updated)
        if not ids:
            return (), 0
        loc = {i: self.pairs.groups[i][:n] for i, n in edits.items()}
        for i in updated:
            loc[i] = tuple(sparse(text, self.terms) for text in replacements[i][0])
        flat = {i: (merge(g),) if g else () for i, g in loc.items()}
        a = Normalized(self.pairs, loc, ids, exhaustive)
        b = Normalized(self.flat, flat, ids, exhaustive)
        low = min(v for v, _ in best.values())
        span = max(1e-8, max(v for v, _ in best.values())-low)

        def fused_score(i, bound):
            return .55*((best[i][0]-low)/span)+.25*a.scaled(i, bound)+.20*b.scaled(i, bound)

        if exhaustive:
            top = sorted(ids, key=lambda i: -fused_score(i, False))[:self.k]
        else:
            heap = []
            upper = {i: fused_score(i, True) for i in ids}
            for i in sorted(ids, key=upper.get, reverse=True):
                if len(heap) == self.k and upper[i]+EPS < heap[0][0]:
                    break
                item = fused_score(i, False), -i
                if len(heap) < self.k:
                    heappush(heap, item)
                elif item > heap[0]:
                    heapreplace(heap, item)
            top = [-i for _, i in heap]
        return tuple(sorted((i, best[i][1]) for i in top)), a.count+b.count
