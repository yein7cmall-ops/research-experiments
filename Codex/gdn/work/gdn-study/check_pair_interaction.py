"""Exact arithmetic for the impossibility example and one-write recovery law."""
from fractions import Fraction as Q
from random import Random


def singleton_collision():
    observed = []
    truth = []
    for prior, b in ((Q(0), Q(3, 4)), (Q(1, 2), Q(1, 2))):
        A = lambda h: Q(1)
        B = lambda h: (1 - b) * h + b
        observed.append((B(A(prior)), B(prior), A(prior)))
        truth.append(prior)
    assert observed[0] == observed[1] == (1, Q(3, 4), 1)
    assert truth == [0, Q(1, 2)]
    assert max(abs(guess - answer) for answer in truth for guess in [Q(1, 4)]) == Q(1, 4)
    return observed[0], truth


def add(l, r):
    return tuple(a + b for a, b in zip(l, r, strict=True))


def scale(x, c):
    return tuple(a * c for a in x)


def dot(l, r):
    return sum(a * b for a, b in zip(l, r, strict=True))


def exact_one_write():
    # k is unit length, not a coordinate axis. A can move the incoming state
    # by any p; the contents written by B are arbitrary and cancel.
    k = (Q(3, 5), Q(4, 5))
    rng = Random(9021)
    different = 0
    for _ in range(1000):
        b = Q(rng.randrange(1, 20), 20)
        s, p, w = [tuple(Q(rng.randrange(-10, 11), 13) for _ in k) for _ in range(3)]

        def B(h):
            return add(add(h, scale(k, -b * dot(k, h))), w)

        F, noA, noB, noAB = B(add(s, p)), B(s), add(s, p), s
        dA = add(noA, scale(F, -1))
        mixed = add(add(noAB, F), scale(add(noA, noB), -1))
        recovered = scale(k, b / (1 - b) * dot(k, dA))
        assert recovered == mixed
        assert add(add(add(noA, noB), scale(F, -1)), recovered) == noAB
        different += recovered != (0, 0)
    assert different > 900
    return different


if __name__ == "__main__":
    print("Identical observed states, different joint truths:", singleton_collision())
    print("Exact joint recovery in 1000 trials, nonzero interaction in", exact_one_write())
