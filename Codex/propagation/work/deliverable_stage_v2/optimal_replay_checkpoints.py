"""Place a fixed number of exact checkpoints on a known recorded history."""

from bisect import bisect_right
from itertools import accumulate, combinations
from math import inf
from random import Random


def rewind_tokens(lengths, starts):
    prefix = list(accumulate(lengths, initial=0))
    return [
        prefix[target] - prefix[starts[bisect_right(starts, target) - 1]]
        for target in range(len(lengths))
    ]


def optimal_starts(lengths, count, weights=None, required=(0,)):
    """Minimize weighted rewind tokens, including a checkpoint at boundary 0.

    The surviving suffix is identical for each choice of its start. Replay
    retains the original record segmentation before and after the edit.
    """
    n = len(lengths)
    if not 1 <= count <= n or any(size < 1 for size in lengths):
        raise ValueError("Expected positive lengths and a feasible checkpoint count")
    if weights is None:
        weights = [1] * n
    if len(weights) != n or any(weight < 0 for weight in weights):
        raise ValueError("Expected one non-negative deletion weight per record")
    required = sorted({0, *required, n})
    if required[0] != 0 or required[-1] != n or len(required) - 1 > count:
        raise ValueError("Required checkpoints exceed the history or count")
    prefix = list(accumulate(lengths, initial=0))
    weight_sum = list(accumulate(weights, initial=0))
    weighted_position = list(accumulate(
        (position * weight for position, weight in zip(prefix, weights)), initial=0
    ))
    # The contribution of all deletions from start through end-1 when start
    # is the closest checkpoint equals the weighted distance back to start.
    def interval_cost(start, end):
        return (
            weighted_position[end] - weighted_position[start]
            - prefix[start] * (weight_sum[end] - weight_sum[start])
        )

    previous = [0] + [inf] * n
    backtrack = []
    for used in range(1, count + 1):
        current, parents = [inf] * (n + 1), [None] * (n + 1)
        for end in range(used, n + 1):
            last_required = required[bisect_right(required, end - 1) - 1]
            cost, start = min(
                (previous[start] + interval_cost(start, end), start)
                for start in range(max(last_required, used - 1), end)
            )
            current[end], parents[end] = cost, start
        backtrack.append(parents)
        previous = current
    starts = []
    end = n
    for parents in reversed(backtrack):
        end = parents[end]
        starts.append(end)
    return starts[::-1]


def verify_small_histories():
    rng = Random(260906872)
    for n in range(1, 10):
        lengths = [rng.randrange(1, 80) for _ in range(n)]
        weights = [rng.randrange(6) for _ in range(n)]
        for count in range(1, n + 1):
            def cost(selection):
                return sum(a * b for a, b in zip(weights, rewind_tokens(lengths, selection)))
            for required in ((0,), (0, n // 2) if n > 1 and count > 1 else (0,)):
                starts = optimal_starts(lengths, count, weights, required)
                brute = min(
                    cost((0, *rest)) for rest in combinations(range(1, n), count - 1)
                    if set(required) <= {0, *rest}
                )
                assert set(required) <= set(starts) and len(starts) == count and cost(starts) == brute


if __name__ == "__main__":
    verify_small_histories()
    print("Exact agreement with exhaustive checkpoint placement on 45 cases")
