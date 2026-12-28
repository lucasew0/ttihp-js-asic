"""How much is there that nobody has seen? The estimators of ecology, for runs that each show some species.

`seen` counts for every species in how many of the n runs it was met. Those met once and twice tell how many were missed."""

import math

import numpy as np


def rare(seen):
    seen = np.asarray(seen)
    return [int((seen == k).sum()) for k in range(1, 5)]


def next_run(seen, n):
    """Good and Turing: how many new species the next run brings on average."""
    return rare(seen)[0] / n


def chao2(seen, n):
    """(estimate of all species, 95 % from, to): Chao 1987, corrected for bias; a lower bound if species differ in rarity"""
    s, (q1, q2, _, _) = int((np.asarray(seen) > 0).sum()), rare(seen)
    a = (n - 1) / n
    more = a * q1 * (q1 - 1) / (2 * (q2 + 1))
    if not more:
        return s, s, s
    if q2:
        x = q1 / q2
        var = q2 * (a * x * x / 2 + a * a * x ** 3 + a * a * x ** 4 / 4)
    else:
        var = a * q1 * (q1 - 1) / 2 + a * a * q1 * (2 * q1 - 1) ** 2 / 4 - a * a * q1 ** 4 / (4 * (s + more))
    k = math.exp(1.96 * math.sqrt(math.log(1 + max(var, 0) / more ** 2)))
    return s + more, s + more / k, s + more * k


def jackknife(seen, n):
    """Burnham and Overton 1978, second order"""
    s, (q1, q2, _, _) = int((np.asarray(seen) > 0).sum()), rare(seen)
    return s + q1 * (2 * n - 3) / n - q2 * (n - 2) ** 2 / (n * (n - 1))


def ichao2(seen, n):
    """Chiu, Wang, Walther and Chao 2014: uses those met three and four times too"""
    base, (q1, q2, q3, q4) = chao2(seen, n)[0], rare(seen)
    q4 = max(q4, 1)
    return base + (n - 3) / (4 * n) * q3 / q4 * max(q1 - (n - 3) / (n - 1) * q2 * q3 / (2 * q4), 0)


def later(seen, n, more):
    """New species in `more` further runs (Chao and others 2014, with chao2 for what is left)"""
    q1 = rare(seen)[0]
    left = chao2(seen, n)[0] - int((np.asarray(seen) > 0).sum())
    return left * (1 - (1 - q1 / (n * left + q1)) ** more) if left else 0.0
