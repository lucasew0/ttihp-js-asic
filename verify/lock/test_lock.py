import glitch as G  # isort: skip  (first: it sets the paths)
import accident as A
import lock
import pytest
import signed
from maker import devices, forge
from unbroken import walk

STRANGE = {(183, 8), (187, 12), (187, 13), (187, 14), (187, 15), (187, 99)}      # bits that always do it, and an instruction left out (99)


@pytest.mark.parametrize("i", range(6))
def test_a_known_maker(i):
    assert devices("t", i, (100, 4000), lock) == {"protocols": 1, "signed": 1, "without signatures": 1, "a stranger's": 0, "a stranger moved a wire": 0}


def test_forged_lessons():
    got = sum((forge("t", i, lock) for i in range(5)), start=forge("t", 5, lock))
    assert not any("taken" in k or "wrong" in k for k in got) and sum(v for k, v in got.items() if "refused" in k) > 15


def test_one_accident_opens_the_simple_lock():
    """In the quick model and on the Verilog"""
    _, _, found, _ = G.study("old", "t", 0, quick=True)
    assert STRANGE <= {(x[4], x[5] if x[1] == "mem" else 99) for x in found if x[0] == "o"}
    code = signed.image(signed.CHIP_KEY)[0]
    for word, bit in STRANGE:
        value = code[word] ^ 1 << bit if bit < 16 else A.NOTHING
        assert A.stranger(signed, word, value, A.plain("t", word), A.random.Random(word)) == "taken, and it speaks"


@pytest.mark.parametrize("i", range(3))
def test_no_accident_opens_the_strong_one(i):
    """Every bit of the memory, every instruction left out, and pairs of them"""
    _, _, found, runs = G.study("new", "t", i, 5000, quick=True)
    assert not [x for x in found if x[0] == "o"] and runs["mem"] > 20000 and runs["skip"] > 20000


def test_nothing_on_the_wire_can_break_it():
    w = walk()
    w.all()
    all_ = set(range(lock.image(signed.CHIP_KEY)[2])) - set(w.rules.data)
    spare = lock.image(signed.CHIP_KEY)[1]["known"] - 1          # the second jump to the refusal, which only an accident reaches
    assert all_ - w.instructions == {spare}
