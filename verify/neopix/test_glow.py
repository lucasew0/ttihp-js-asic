"""Idea 137 GLOW -- tests for the WS2812 / NeoPixel driver.

Two layers:
  * the independent receiver neopixel.py, checked against a test-side encoder (so the judge is exercised on
    hand-built wires and on every control) -- instant, no chip;
  * the chip itself (glow.py) driving the wire, decoded back to the exact pixels, with firmware faults and a
    wrong clock each caught.
The wrong-clock control guards the 129/133 trap: the judge works in nanoseconds, so a chip whose bit time came
from the wrong clock is refused.
"""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import neopixel                                                 # noqa: E402

CLOCK = 60_000_000
TICK = 25                                                       # clocks in a third of a bit (0.4167 us) at 60 MHz


# ----------------------------------------------------- a test-side encoder (independent of glow.py)
def wire_of(pixels, tick=TICK, reset=4000, lead=300, hi=1, mid=None, lo=0):
    """Per-clock levels for a WS2812 burst: lead idle, then each bit as hi/mid/lo thirds (mid = the data bit),
    then a low latch. `hi`/`lo` can be forced to make a broken line; `mid` forces the middle third."""
    out = [0] * lead
    for (g, r, b) in pixels:
        for byte in (g, r, b):
            for k in range(7, -1, -1):
                bit = (byte >> k) & 1
                out += [hi] * tick
                out += [(bit if mid is None else mid)] * tick
                out += [lo] * tick
    out += [0] * reset
    return out


PIX = [(0x00, 0xFF, 0x00), (0x12, 0x34, 0x56), (0xFF, 0xFF, 0xFF)]


# ----------------------------------------------------- the judge, on hand-built wires (no chip)
def test_encoder_decodes_to_the_exact_pixels():
    lv = wire_of(PIX)
    assert neopixel.flaws(lv) == []
    assert neopixel.decode(lv) == PIX


def test_a_single_pixel_any_colour():
    for px in [(0, 0, 0), (255, 0, 0), (0, 255, 0), (0, 0, 255), (170, 85, 204)]:
        lv = wire_of([px])
        assert neopixel.flaws(lv) == [], px
        assert neopixel.decode(lv) == [px], px


def test_control_wrong_clock_is_refused():
    """A bit time taken from the wrong clock: thirds of 12 clocks (0.2 us) -> bits far too short."""
    lv = wire_of(PIX, tick=12)
    assert neopixel.flaws(lv) != []


def test_control_a_zeros_high_stretched_into_the_forbidden_zone():
    """A 0's high of ~0.6 us (36 clocks) lands between the 0 and 1 windows -> refused."""
    # build by hand: one bit whose high third is stretched to 36 clocks, middle/low normal for a 0
    lv = [0] * 300 + [1] * 36 + [0] * TICK + [0] * TICK + [0] * 4000
    f = neopixel.flaws(lv)
    assert any("neither window" in x for x in f), f


def test_control_undriven_pin_is_refused():
    lv = wire_of([(1, 2, 3)])
    lv[350] = None                                              # a sample in the burst is undriven
    assert any("not always driven" in x for x in neopixel.flaws(lv))


def test_control_not_a_whole_number_of_pixels():
    """23 bits before the latch is not a whole pixel."""
    lv = [0] * 300
    for k in range(23):
        lv += [1] * TICK + [0] * TICK + [0] * TICK             # 23 zero-bits
    lv += [0] * 4000
    assert any("whole number of pixels" in x for x in neopixel.flaws(lv))


def test_control_grb_is_not_rgb():
    """The wire carries GRB; reading it as if the first byte were red would disagree with the true pixel."""
    lv = wire_of([(0x11, 0x22, 0x33)])                          # green=0x11, red=0x22, blue=0x33
    (g, r, b), = neopixel.decode(lv)
    assert (g, r, b) == (0x11, 0x22, 0x33)
    assert (g, r, b) != (0x22, 0x11, 0x33)                     # not red-first


# ----------------------------------------------------- the chip itself
@pytest.fixture(scope="module")
def glow():
    import glow as g
    return g


def _pixels_from_chip(glow, change=None, tick=None, us=820):
    g = glow.Glow(change=change, **({"tick": tick} if tick else {}))
    g.run(us)
    return g.levels()


def test_chip_drives_the_exact_pixels(glow):
    lv = _pixels_from_chip(glow)
    assert neopixel.flaws(lv) == []
    assert neopixel.decode(lv) == glow.PIXELS


def test_chip_control_wrong_clock(glow):
    """Drive the line with a third of 12 clocks instead of 25: bits too short, the judge refuses."""
    lv = _pixels_from_chip(glow, tick=12 * 256)
    assert neopixel.flaws(lv) != []


def test_chip_control_no_low_third(glow):
    """A firmware fault: the low third becomes high, so bits run together with no low between -> refused or wrong."""
    lv = _pixels_from_chip(glow, change=("ldi r3, 0               ; low third (always 0)", "ldi r3, 1"))
    assert neopixel.flaws(lv) != [] or neopixel.decode(lv) != glow.PIXELS


def test_chip_control_no_high_third(glow):
    """A firmware fault: the high third becomes low, so a 0-bit has no high at all -> refused or wrong."""
    lv = _pixels_from_chip(glow, change=("ldi r3, 1               ; high third (always 1)", "ldi r3, 0"))
    assert neopixel.flaws(lv) != [] or neopixel.decode(lv) != glow.PIXELS
