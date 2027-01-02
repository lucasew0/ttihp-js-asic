"""The latch program store against a flop reference: the write latency, the hazards, long random traffic,
then the faults a latch memory is prone to, each caught."""

import pytest

import keeper
from keeper import Ram, Store, run, traffic


def fingerprint():
    """Write a distinct value to every one of the 32 words, drain, then read them all back."""
    ops = [(1, a, a * 0x101 + 1, 0) for a in range(keeper.WORDS)]
    ops.append((0, 0, 0, 0))                                      # let the last write land
    ops += [(0, 0, 0, a) for a in range(keeper.WORDS)]
    return ops


def test_the_reference_matches_the_observed_one_clock_latency():
    # an independent, by-hand check that a write is readable one clock later, not sooner, not later
    s = Store()
    s.clock(1, 5, 0xABCD)                                         # assert the write this clock
    assert s.read(5) == 0x0000                                   # not yet visible
    s.clock(0, 0, 0)
    assert s.read(5) == 0xABCD                                   # visible one clock on
    s.clock(0, 0, 0)
    assert s.read(5) == 0xABCD                                   # and it stays


@pytest.mark.parametrize("seed", range(6))
def test_faithful_under_random_traffic(seed):
    assert run(traffic(seed)) == []


def test_writing_every_word_then_reading_them_all():
    assert run(fingerprint()) == []
    # and the values really are distinct and correct, read straight from the chip
    s = Store()
    for a in range(keeper.WORDS):
        s.clock(1, a, a * 0x101 + 1)
    s.clock(0, 0, 0)
    assert [s.read(a) for a in range(keeper.WORDS)] == [a * 0x101 + 1 for a in range(keeper.WORDS)]


def test_back_to_back_writes_to_different_words():
    assert run([(1, 7, 0x1111, 0), (1, 8, 0x2222, 0), (0, 0, 0, 7), (0, 0, 0, 8)]) == []


def test_back_to_back_writes_to_the_same_word_keep_the_last():
    assert run([(1, 9, 0x3333, 0), (1, 9, 0x4444, 0), (0, 0, 0, 9), (0, 0, 0, 9)]) == []
    s = Store()
    s.clock(1, 9, 0x3333)
    s.clock(1, 9, 0x4444)
    s.clock(0, 0, 0)
    assert s.read(9) == 0x4444


def test_a_word_holds_while_others_are_written():
    # write word 3, then hammer every other word for a while; word 3 must not move
    ops = [(1, 3, 0xBEEF, 0)]
    for k in range(40):
        ops.append((1, (k % 31) + (0 if (k % 31) < 3 else 1) if (k % 31) != 3 else 4, k * 7 + 1, 3))
    assert run(ops) == []


def test_a_write_and_a_read_of_the_same_word_in_one_clock_reads_the_old_word():
    s, r = Store(), Ram()
    s.clock(1, 12, 0xDEAD)
    r.clock(1, 12, 0xDEAD)
    assert s.read(12) == r.read(12) == 0x0000                    # the new word is not visible yet
    s.clock(1, 12, 0xF00D)
    r.clock(1, 12, 0xF00D)
    assert s.read(12) == r.read(12) == 0xDEAD                    # now the first write shows, not the second


@pytest.mark.parametrize("name", keeper.FAULTS)
def test_a_planted_fault_is_caught(name):
    bad = run(fingerprint() + traffic(1), change=keeper.FAULTS[name])
    assert bad, f"{name} went unnoticed"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
