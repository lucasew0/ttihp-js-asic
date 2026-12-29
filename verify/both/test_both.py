import pairs as P  # isort: skip  (first: it sets the paths)
import both as B
import pytest
import train as T


@pytest.mark.parametrize("i", range(8))
def test_both_ways_at_once(i):
    c = P.pair("t", i)
    assert c["right"] == c["messages"] == 6 and c["ns together"] > 0


def test_without_the_third_resistor_it_does_not_work():
    assert sum(P.pair("t", i, "plain")["right"] for i in range(4)) < 12


def test_each_end_finds_its_middle():
    """The levels at which the two inputs change their mind lie at 0.36 and 0.64: much more arrives if both look for the middle first"""
    before = sum(P.pair("t", i, limits=(0.36, 0.64))["right"] for i in range(4))
    after = sum(P.pair("t", i, "train", limits=(0.36, 0.64))["right"] for i in range(4))
    assert before < 7 and after > 11


def test_the_middle_is_found_only_when_the_other_end_is_there():
    _, s, h = P.one_wire("t", 0)
    a, b = B.connect(B.End(s, h), B.End(s, h), B.Wire(limits=(0.38, 0.5)))
    T.begin(a)
    assert T.finish(a, 40) is None
    T.begin(b)
    assert T.finish(a) < 4 and T.finish(b) in (3, 4, 5)


def test_what_is_taken_away():
    """The wire model: whatever this end sends, HEAR follows only the other one"""
    for other in (0, 1):
        seen = []
        for own in (0, 1):
            w = B.Wire(metres=5)
            for _ in range(4000):
                w.step(((own, 1 - own), (other, 1 - other)))
            seen.append(w.s[0])
        assert abs(seen[0] - seen[1]) < 0.02 and abs(sum(seen) / 2 - (1 + other) / 3) < 0.02
