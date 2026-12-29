"""Does a chip that learns its driver find its way back after an accident on the wire? (idea 53's question for idea 58's lesson receiver)."""

import random

import pytest

import wayback as W
from made_up import Protocol
from lesson import Lesson, pulses
from plug import talk


def a_driver(seed):
    p = Protocol("acc", seed, (100, 1000))
    les = Lesson(p)
    edges, end = pulses(les.words)
    return p, les, edges, end


@pytest.mark.parametrize("seed", (0, 1, 2, 3))
def test_a_damaged_lesson_is_refused_or_gives_the_same_driver(seed):
    """Safety: a single lost or doubled pulse never makes the chip learn a different driver."""
    p, les, edges, end = a_driver(seed)
    ref = W.board()
    W.put(ref, edges, end, p.rest)
    clean = W.program(ref)
    r = random.Random(seed)
    for k in sorted(r.sample(range(1, len(edges) - 1), min(5, len(edges) - 2))):
        for bad in (W.drop(edges, k), W.add(edges, k)):
            b = W.board()
            W.put(b, bad, end, p.rest)
            if b.learned() > 0:                       # taken: then it must be the very same program
                assert W.program(b) == clean, (seed, k)


@pytest.mark.parametrize("seed", (0, 1, 2, 3))
def test_the_chip_finds_its_way_back(seed):
    """Liveness: after any such accident, a clean lesson sent next is learned and spoken."""
    p, les, edges, end = a_driver(seed)
    r = random.Random(seed + 100)
    for k in sorted(r.sample(range(1, len(edges) - 1), min(4, len(edges) - 2))):
        for bad in (W.drop(edges, k), W.add(edges, k)):
            b = W.board()
            W.put(b, bad, end, p.rest)
            before = b.learned()
            W.put(b, edges, end, p.rest)
            assert b.learned() > before, (seed, k)
    # and after a lone glitch on an idle wire
    b = W.board()
    b.play(W.idle_glitch(p.pulse))
    b.clock(int(W.PAUSE / W.CLOCK_NS))
    before = b.learned()
    W.put(b, edges, end, p.rest)
    assert b.learned() > before
    assert [talk(b, p, les, random.Random(seed * 7 + i)) for i in range(2)] == [None, None]


def test_two_accidents_at_once_still_find_their_way_back():
    for seed in (0, 2, 5):
        p, les, edges, end = a_driver(seed)
        ks = sorted(random.Random(seed).sample(range(1, len(edges) - 1), 2))
        bad = [e for j, e in enumerate(edges) if j not in ks]
        b = W.board()
        W.put(b, bad, end, p.rest)
        ab = b.learned()
        if ab > 0:
            ref = W.board()
            W.put(ref, edges, end, p.rest)
            assert W.program(b) == W.program(ref)     # still never a wrong driver
        W.put(b, edges, end, p.rest)
        assert b.learned() > ab


def test_a_chip_that_looks_for_the_mark_only_once_cannot_find_its_way_back():
    """The control: it learns a clean lesson, but after a damaged one it never learns again. So the tests above can fail."""
    for seed in (0, 1, 2, 3):
        p, les, edges, end = a_driver(seed)
        b = W.board(once=True)
        W.put(b, edges, end, p.rest)
        assert b.learned() > 0, seed                      # without this the control would prove nothing
        for k in (len(edges) // 3, len(edges) // 2):
            b = W.board(once=True)
            W.put(b, W.drop(edges, k), end, p.rest)
            before = b.learned()
            W.put(b, edges, end, p.rest)
            assert b.learned() == before, (seed, k)
