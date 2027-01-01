"""The golden quadrature model (quad.py): the oracle the chip's decoder will be held to, and the
controls that must fail. The on-chip decoder (a bit-engine front-end feeding the byte-engine's
count) is built next; these tests pin down the model meanwhile."""

import pytest

import quad
import wheel


# ---- the golden model (the oracle) ----

def test_forward_counts_x4():
    g = quad.Encoder(counts_per_rev=16)
    d = quad.decode(g.trace([(+1, 3)] * 20))
    assert d["position"] == 20 and d["glitches"] == 0
    assert d["revolutions"] == 1                      # 16 counts = one revolution, index seen once


def test_reverse_is_negative():
    g = quad.Encoder(counts_per_rev=16)
    assert quad.decode(g.trace([(-1, 2)] * 7))["position"] == -7


def test_forward_then_back():
    g = quad.Encoder(counts_per_rev=16)
    assert quad.decode(g.trace([(+1, 2)] * 16 + [(-1, 2)] * 5))["position"] == 11


def test_a_glitch_is_flagged_and_does_not_count():
    # both lines change between two samples (00 -> 11): illegal, the count holds.
    assert quad.decode([(0, 0, 0), (1, 1, 0), (1, 0, 0)]) == dict(position=1, revolutions=0, glitches=1)


def test_over_speed_is_caught_as_a_control():
    # each step held one clock; a loop that samples every 2nd clock turns every step into an
    # illegal diagonal -- the control that shows the test can fail.
    g = quad.Encoder(counts_per_rev=16)
    trace = g.trace([(+1, 1)] * 20)
    assert quad.decode(trace)["position"] == 20                      # the truth
    slow = quad.decode(quad.sample(trace, 2))
    assert slow["position"] != 20 and slow["glitches"] > 0           # a too-slow decoder misses


def test_delta_table():
    assert quad.delta(0b00, 0b01) == +1 and quad.delta(0b01, 0b00) == -1
    assert quad.delta(0b00, 0b00) == 0
    assert quad.delta(0b00, 0b11) is None and quad.delta(0b01, 0b10) is None


# ---- on the chip: a bit-engine counts forward quadrature edges (milestone; bidirectional next) ----

@pytest.mark.parametrize("steps", [1, 4, 8, 20, 31])
def test_the_chip_counts_forward_steps(steps):
    # one click per edge; rx_cnt (<=31, no push) is exactly the golden forward count
    assert wheel.count_forward(steps, hold=2) == steps == quad.decode(quad.Encoder().trace([(+1, 2)] * steps))["position"]


def test_too_fast_for_the_sampler_undercounts():
    # edges faster than the engine samples are missed -- the control that shows the test can fail.
    assert wheel.count_forward(16, hold=1, div=1) < 16        # one clock per step: not stable enough
    assert wheel.count_forward(16, hold=2, div=8) < 16        # sampling only every 8th clock


# ---- the full interface: bidirectional signed position, byte-engine decoded, vs the golden model ----

def _golden(steps):
    return quad.decode(quad.Encoder().trace(steps))["position"]


@pytest.mark.parametrize("steps", [
    [(+1, 1)] * 20,                                  # forward past the 31 rx_cnt cap
    [(+1, 1)] * 6 + [(-1, 1)] * 4,                   # forward then back
    [(-1, 1)] * 5,                                   # reverse only -> negative
    [(+1, 1)] * 8 + [(-1, 1)] * 3 + [(+1, 1)] * 5,   # mixed
])
def test_the_chip_decodes_signed_position(steps):
    assert wheel.decode_motion(steps) == _golden(steps)


def test_random_motions_match_the_golden_model():
    import random
    rng = random.Random("spin")
    for _ in range(4):
        steps = [(rng.choice((+1, -1)), 1) for _ in range(rng.randint(6, 16))]
        assert wheel.decode_motion(steps) == _golden(steps)


def test_a_broken_decoder_disagrees_as_a_control():
    # the decoder with the direction terms added instead of subtracted gets the sign wrong on a
    # mixed motion -- the control that shows the decode test can fail.
    steps = [(+1, 1)] * 8 + [(-1, 1)] * 3 + [(+1, 1)] * 5
    assert wheel.decode_motion(steps, program=wheel.BROKEN_DECODER) != _golden(steps)
