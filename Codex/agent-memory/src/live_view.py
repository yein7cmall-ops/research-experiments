"""Maintain one chronological BM25 view across successive corpus edits."""
from hashlib import sha256
from heapq import heappush, heapreplace
import json
from math import log
from threading import RLock

from impact_index import ImpactIndex, score, vector
from semantic_memory import Store


def cumulative(index, edits):
    """Probe one base index plus all pending replacements/deletions keyed by position."""
    if not edits:
        return index.read, 0
    n, total, freq = index.n, index.total, list(index.df)
    for i, new in edits.items():
        if i < 0 or i >= index.n:
            raise ValueError("Invalid source position")
        old_length, old = index.docs[i]
        n -= new is None
        length, now = (0, (0,)*len(old)) if new is None else new
        total += length-old_length
        for j, (a, b) in enumerate(zip(old, now, strict=True)):
            freq[j] += (b > 0)-(a > 0)
    if n < index.k:
        # The view has fewer available sessions than slots. Include every live one.
        return tuple(i for i in range(index.n) if i not in edits or edits[i] is not None), 0
    avg = max(1., total/n)
    weights = [log((n+1)/(d+.5)) for d in freq]
    limit = max((w/w0 for w, w0, d in zip(weights, index.weights, freq) if d),
                default=1.) * max(1., avg/index.avg)
    heap = []
    count = 0

    def visit(j, doc):
        nonlocal count
        item = (score(doc, avg, weights), -j)
        count += 1
        if len(heap) < index.k:
            heappush(heap, item)
        elif item > heap[0]:
            heapreplace(heap, item)

    for i, new in edits.items():
        if new is not None:
            visit(i, new)
    for j in index.order:
        if j not in edits:
            if len(heap) == index.k and heap[0][0] > index.old[j]*limit+1e-10:
                break
            visit(j, index.docs[j])
    return tuple(sorted(-j for _, j in heap)), count


class LiveView:
    """Free-text outputs depend on an ordered view of session identities and content."""
    def __init__(self, query, docs, logger, k=5):
        self._guard = RLock()
        self._base = tuple(docs)
        self._index = ImpactIndex(query, docs, k)
        self._content = list(docs)
        self._edits = {}
        self._hashes = [sha256(text.encode()).hexdigest() for text in docs]
        self._members = self._index.read
        self.store = Store(logger)
        self.store.write("query/view", self._signature(self._members))

    def _signature(self, members, changed=None, value=None):
        return json.dumps([(i, value if i == changed else self._hashes[i]) for i in members])

    def capture(self):
        with self._guard:
            return (tuple((i, self._content[i]) for i in self._members),
                    self.store.read_inputs(["query/view"]))

    def publish(self, answer, inputs, key="response/answer"):
        with self._guard:
            if len(inputs) != 1 or inputs[0][0] != "query/view":
                raise ValueError("Expected the captured query view")
            if not self._members:
                return False
            return self.store.publish_answer(key, answer, inputs)

    def change(self, position, replacement):
        """None withdraws a whole session. A string replaces or restores its content."""
        with self._guard:
            if not 0 <= position < len(self._content):
                raise ValueError("Invalid source position")
            if replacement is not None and not isinstance(replacement, str):
                raise ValueError("Expected text or withdrawal")
            if replacement == self._content[position]:
                return False, 0
            edits = self._edits.copy()
            if replacement == self._base[position]:
                edits.pop(position, None)
            else:
                edits[position] = None if replacement is None else vector(replacement, self._index.terms)
            members, cost = cumulative(self._index, edits)
            fingerprint = None if replacement is None else sha256(replacement.encode()).hexdigest()
            changed = members != self._members or position in members
            if changed:
                self.store.correct("query/view", self._signature(members, position, fingerprint), "selective")
            self._members, self._edits = members, edits
            self._hashes[position], self._content[position] = fingerprint, replacement
            return changed, cost
