"""The chip drives a DShot ESC frame: every frame it sends reads back on the golden model as the
throttle asked for, with a good CRC; and two planted faults (a wrong CRC, a killed width) are caught."""

import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import dshot
import esc


# --- the golden model on its own ----------------------------------------------------------------

def test_golden_selftest():
    dshot._selftest()


def test_crc_matches_a_hand_value():
    # throttle 0 is the disarmed frame of all zeros; the normal and bidirectional CRCs differ by 0xF
    assert dshot.frame(0, 0) == 0
    assert dshot.frame(1046, 0, False) ^ dshot.frame(1046, 0, True) == 0xF


@pytest.mark.parametrize("thr, kind", [(0, "disarmed"), (1, "command"), (47, "command"),
                                       (48, "throttle"), (2047, "throttle")])
def test_command_vs_throttle_ranges(thr, kind):
    d = dshot.decode(dshot.frame(thr))
    assert d["throttle"] == thr
    assert (thr >= dshot.THROTTLE_MIN) == (kind == "throttle")


# --- the chip as a transmitter ------------------------------------------------------------------

THROTTLES = [0, 1, 47, 48, 100, 1000, 2047] + [random.Random("dshot").randint(0, 2047) for _ in range(5)]


@pytest.mark.parametrize("thr", THROTTLES)
@pytest.mark.parametrize("tel", [0, 1])
def test_a_frame_reads_back_as_the_throttle_asked_for(thr, tel):
    j = esc.judge(thr, tel)
    assert j is not None
    assert j["throttle"] == thr and j["telemetry"] == tel and j["crc_ok"]


def test_bidirectional_crc_is_accepted_as_bidirectional_only():
    # a bidirectional frame passes the bidirectional check and fails the normal one (the CRC is inverted)
    levels = esc.send(1500, 0, bidir=True)
    assert dshot.read(levels, bidir=True)["crc_ok"]
    assert not dshot.read(levels, bidir=False)["crc_ok"]


def test_the_ratios_sit_in_the_dshot_windows():
    # a 0-bit is about 3/8 of the period high, a 1-bit about 3/4 -- the data-sheet shape
    levels = esc.send(0b1010101010101010 >> 5)          # a mix of 0s and 1s
    rises, falls = dshot.edges([0] + levels)
    rises = rises[:16]
    period = sorted(b - a for a, b in zip(rises, rises[1:]))[7]
    highs = [next(f for f in falls if f > r) - r for r in rises]
    lo = [h for h in highs if h * 2 < period]
    hi = [h for h in highs if h * 2 > period]
    assert lo and hi
    assert 0.30 < sum(lo) / len(lo) / period < 0.45     # ~0.375
    assert 0.65 < sum(hi) / len(hi) / period < 0.82     # ~0.75


# --- controls that must fail --------------------------------------------------------------------

def test_a_wrong_crc_is_rejected():
    j = esc.judge(1000, 0, program=esc.BROKEN_CRC)
    assert j is not None and j["crc_ok"] is False


def test_equal_width_bits_cannot_be_decoded():
    # with a 1-bit no wider than a 0-bit the throttle cannot come back right
    j = esc.judge(0b10110100101, 0, program=esc.BROKEN_TIMING)
    assert j is None or j["throttle"] != 0b10110100101
