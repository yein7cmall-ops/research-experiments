"""Exact coverage bound for a fixed pair budget under uniform deletion requests."""

import itertools
import json
import math


def coverage(n=8, budget=4):
    pairs = tuple(itertools.combinations(range(n), 2))
    output = {}
    for k in (3, 5):
        requests = tuple(map(set, itertools.combinations(range(n), k)))
        masks = []
        for edge in pairs:
            masks.append(sum(1 << bit for bit, r in enumerate(requests) if set(edge) <= r))
        minimum, maximum = len(requests), 0
        witnesses = {}
        for i, j, p, q in itertools.combinations(range(len(pairs)), budget):
            count = (masks[i] | masks[j] | masks[p] | masks[q]).bit_count()
            if count < minimum:
                minimum = count
                witnesses["min_example"] = [pairs[a] for a in (i, j, p, q)]
            if count > maximum:
                maximum = count
                witnesses["max_example"] = [pairs[a] for a in (i, j, p, q)]
        output[k] = {
            "minimum_covered": minimum, "maximum_covered": maximum, "all_requests": len(requests),
            "upper_fraction": maximum / len(requests),
            "expectation_active_pairs": budget * math.comb(k, 2) / math.comb(n, 2), **witnesses,
        }
    assert output[3]["maximum_covered"] == 24
    return output


if __name__ == "__main__":
    print(json.dumps(coverage(), indent=2))
