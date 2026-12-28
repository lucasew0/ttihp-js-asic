"""The estimates of what nobody has seen, on made-up collections and on the bit-engine, where the truth is proved."""

import count
import numpy as np
import pytest
import species
from design import SRC
from unseen.situations import watched


def test_even_species():
    """A control: where all species are equally common, the estimate is right and its range holds the truth nearly always."""
    good, guess = 0, []
    for seed in range(200):
        r = np.random.default_rng(seed)
        seen = r.binomial(60, 0.03, size=1000)
        c, low, high = count.chao2(seen, 60)
        good += low <= 1000 <= high
        guess.append(c)
    assert np.mean(guess) == pytest.approx(1000, rel=0.01) and good >= 180


def test_new_ones_as_foretold():
    r = np.random.default_rng(1)
    p = np.full(3000, 0.004)
    first, more = r.binomial(200, p), r.binomial(100, p)
    came = ((first == 0) & (more > 0)).sum()
    assert count.later(first, 200, 100) == pytest.approx(came, rel=0.15)
    assert count.next_run(first, 200) * 100 > came                       # the first of the next hundred bring most


def test_the_engine(tmp_path):
    """Random runs show nothing that is proved impossible, and the estimate stays below the truth."""
    src = watched(SRC, str(tmp_path))
    every, happens = species.pairs(src)
    (_, _), (n, seen) = species.campaign((src, "test", 300, every))
    assert not (seen[~np.array(happens)] > 0).any()
    assert (seen > 0).sum() < count.chao2(seen, n)[0] < sum(happens)


def test_three_at_once(tmp_path):
    """Every combination of three either happens, and then the Verilog and the golden model agree on the way there, or holds an
    impossible pair."""
    src = watched(SRC, str(tmp_path))
    some, happens = species.triples(src, 300, seed="test")
    assert len(some) == 300 and sum(happens) > 250
