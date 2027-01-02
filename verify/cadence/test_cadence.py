"""Idea 136 CADENCE -- tests for the bit-engine fractional clock divider.

Three layers, matching cadence.py:
  MODEL   -- the accumulator recurrence is self-consistent (closed form == register stepper).
  PROOF   -- exact long-run rate and < 1-clock jitter, for EVERY fraction 0..255 at several
             integer parts; the identity T(k) = k*div_i + floor(k*frac/256).
  SIM     -- the bit-engine.s measured tick times (Verilator) ARE that accumulator (a rotation of the
             model), every interval is div_i or div_i+1, any 256 ticks span exactly the ideal,
             and the cumulative edge never drifts a whole clock -- for 48 k / 44.1 k / 32 k
             S/PDIF half-cells and the divider's extremes.
  CONTROLS-- a model that forgets the carry drifts without bound; three broken dividers in the
             RTL each fail the simulation checks (no subprocess -- a patched src directory).
"""

import math
import shutil

import pytest

import cadence as C

DIVS = [1, 2, 3, 5, 9, 14, 20, 100, 255]
# (div, frac, label) -- the real half-cell rates plus the divider's corners
RTL_CFGS = [
    (9, 196, "48kHz half-cell"),
    (14, 166, "32kHz half-cell"),
    (10, 161, "44.1kHz half-cell"),
    (5, 0, "integer only"),
    (3, 128, "half"),
    (20, 255, "almost a whole extra clock"),
    (1, 1, "smallest divider, smallest fraction"),
]


def _clocks(intervals):
    """Cumulative tick times from an interval list."""
    t, out = 0, []
    for iv in intervals:
        t += iv
        out.append(t)
    return out


def _rotation_offset(rtl, div, frac):
    """An offset o in [0, period) such that the model, started o ticks in, equals rtl exactly;
    None if the rtl run is not the accumulator's pattern at any phase."""
    period = 256 // math.gcd(frac, 256) if frac else 1
    full = C.model_intervals(div, frac, len(rtl) + period)
    for o in range(period):
        if full[o:o + len(rtl)] == rtl:
            return o
    return None


# ------------------------------------------------------------------- MODEL
@pytest.mark.parametrize("div", DIVS)
@pytest.mark.parametrize("frac", [0, 1, 85, 128, 196, 255])
def test_closed_form_is_the_register_recurrence(div, frac):
    """The closed-form interval list equals the one produced by stepping the literal
    div_cnt/frac_acc registers clock by clock -- two independent statements of the recurrence."""
    closed = C.model_intervals(div, frac, 600)
    stepped = C.model_state_intervals(div, frac, 600)
    assert closed == stepped


# ------------------------------------------------------------------- PROOF
@pytest.mark.parametrize("div", DIVS)
def test_long_run_rate_is_exact_for_every_fraction(div):
    """For EVERY fraction, 256 ticks span exactly 256*div_i + frac clocks: zero long-run error.
    This is why a 48 kHz half-cell and a 38 kHz carrier come out at the true rate."""
    for frac in range(256):
        assert C.long_run_exact(div, frac), (div, frac)


@pytest.mark.parametrize("div", DIVS)
def test_jitter_is_under_one_clock_for_every_fraction(div):
    """For EVERY fraction, the n-th tick is within one clock of the ideal grid, forever
    (cum_deviation also asserts the identity T(k)=k*div_i+floor(k*frac/256) at each k)."""
    for frac in range(256):
        assert C.cum_deviation(div, frac, 1500) < 1.0, (div, frac)


def test_the_accumulator_identity_holds():
    """T(k) = k*div_i + floor(k*frac/256), stated directly and checked against the intervals."""
    for div, frac in [(9, 196), (14, 166), (1, 255), (100, 1)]:
        di = div if div else 1
        t = 0
        for k, iv in enumerate(C.model_intervals(div, frac, 1000), 1):
            t += iv
            assert t == k * di + (k * frac) // 256


def test_rate_table_matches_the_audio_and_carrier_ideas():
    """The divider settings ideas 133/135 use produce the rates they claim: 48 k and 32 k
    exactly, 44.1 k well inside the 1000 ppm consumer window."""
    d, f, _, ppm = C.ideal_ticks(48000 * 128)
    assert (d, f) == (9, 196) and ppm == 0.0
    d, f, _, ppm = C.ideal_ticks(32000 * 128)
    assert (d, f) == (14, 166) and ppm == 0.0
    _, _, _, ppm = C.ideal_ticks(44100 * 128)
    assert abs(ppm) < 1000.0


# ------------------------------------------------------------------- SIMULATION (Verilator)
@pytest.mark.parametrize("div,frac,label", RTL_CFGS)
def test_rtl_divider_is_the_accumulator(div, frac, label):
    """The bit-engine.s measured tick intervals (in Verilator) are the model.s pattern at some phase."""
    rtl = C.steady(C.measure(div, frac, clocks=40000), skip=8)
    assert len(rtl) > 300, label
    assert _rotation_offset(rtl, div, frac) is not None, (label, rtl[:16])


@pytest.mark.parametrize("div,frac,label", RTL_CFGS)
def test_rtl_every_interval_is_div_or_div_plus_one(div, frac, label):
    """No tick is ever shorter than div_i or longer than div_i+1 -- the per-step jitter bound."""
    di = div if div else 1
    rtl = C.steady(C.measure(div, frac, clocks=40000), skip=8)
    assert all(iv in (di, di + 1) for iv in rtl), (label, set(rtl))


@pytest.mark.parametrize("div,frac,label", RTL_CFGS)
def test_rtl_any_256_ticks_span_the_exact_ideal(div, frac, label):
    """Zero drift in simulation: every window of 256 consecutive ticks sums to 256*div_i+frac."""
    di = div if div else 1
    rtl = C.steady(C.measure(div, frac, clocks=40000), skip=8)
    want = 256 * di + frac
    assert all(sum(rtl[i:i + 256]) == want for i in range(0, len(rtl) - 256, 29)), label


@pytest.mark.parametrize("div,frac,label", RTL_CFGS)
def test_rtl_cumulative_edge_never_drifts_a_whole_clock(div, frac, label):
    """The spread of (measured tick time - ideal) stays under one clock over the whole run."""
    di = div if div else 1
    ideal = di + frac / 256.0
    rtl = C.steady(C.measure(div, frac, clocks=40000), skip=8)
    devs = [t - (k + 1) * ideal for k, t in enumerate(_clocks(rtl))]
    assert max(devs) - min(devs) < 1.0, (label, max(devs) - min(devs))


# ------------------------------------------------------------------- CONTROLS
def test_control_model_that_forgets_the_carry_drifts():
    """A divider that reloads to div_i always (never the +1 from a carry) has no fraction, so
    its edge walks away from the ideal without bound -- the jitter test would catch it."""
    div, frac = 9, 196
    ideal = div + frac / 256.0
    devs = [t - (k + 1) * ideal
            for k, t in enumerate(_clocks(C.model_intervals(div, frac, 2000, drop_carry=True)))]
    assert max(devs) - min(devs) > 100.0          # vs < 1 for the real divider


RTL_FAULTS = [
    # (label, (old, new)) -- each a one-line break in braavos_bit_engine.v's divider
    ("drop the fraction carry",
     ("div_cnt <= div_i + {15'd0, frac_sum[8]};", "div_cnt <= div_i;")),
    ("reload always one clock long",
     ("div_cnt <= div_i + {15'd0, frac_sum[8]};", "div_cnt <= div_i + 16'd1;")),
    ("never accumulate the fraction",
     ("frac_acc <= frac_sum[7:0];", "frac_acc <= 8'd0;")),
]


@pytest.mark.parametrize("label,edit", RTL_FAULTS)
def test_control_broken_rtl_divider_is_caught(label, edit):
    """Three broken dividers patched into the RTL: each fails at least one simulation check --
    the measured pattern is no longer the accumulator, or 256 ticks miss the ideal."""
    div, frac = 9, 196
    want = 256 * div + frac
    d = C.mutated_src([edit])
    try:
        rtl = C.steady(C.measure(div, frac, clocks=40000, src=d), skip=8)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    rate_ok = all(sum(rtl[i:i + 256]) == want for i in range(0, len(rtl) - 256, 29))
    pattern_ok = _rotation_offset(rtl, div, frac) is not None
    assert not (rate_ok and pattern_ok), (label, rtl[:16])
