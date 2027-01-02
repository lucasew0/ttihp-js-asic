"""Idea 139 DMX: the independent DMX512 receiver (dmxreceiver.py) judged against a test-fixture sender.

This is the pure-python half (no chip yet): a test-side encoder builds a DMX512 waveform from channel values,
the independent receiver decodes it, and a set of controls each make the receiver refuse. The chip firmware
(dmx.py) and its chip test come next; this pins the receiver so it is a trustworthy judge first.
"""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import dmxreceiver as D  # noqa: E402

NS = D.NS


def _clk(ns):
    return int(round(ns / NS))


def wave(channels, start_code=0, bit_ns=4000.0, break_ns=92_000.0, mab_ns=12_000.0, stop_bits=2,
         lsb=True, idle_after_ns=20_000.0, drop_stop=None, mtbs_ns=0.0):
    """Build a per-clock (0/1) DMX512 wire. `drop_stop`: (slot_index) whose 2nd stop bit is forced low."""
    w = [1] * _clk(8000.0)                                   # idle high before the break
    w += [0] * _clk(break_ns)                                # BREAK
    w += [1] * _clk(mab_ns)                                  # MAB
    slots = [start_code] + list(channels)
    for si, byte in enumerate(slots):
        bits = [0]                                           # start bit
        for k in range(8):
            bits.append((byte >> (k if lsb else 7 - k)) & 1)
        bits += [1] * stop_bits                              # stop bits
        if drop_stop is not None and si == drop_stop:
            bits[-1] = 0                                     # break the framing of this slot
        for b in bits:
            w += [b] * _clk(bit_ns)
        if mtbs_ns:
            w += [1] * _clk(mtbs_ns)                         # mark time between slots
    w += [1] * _clk(idle_after_ns)                           # idle high after
    return w


# ---- the receiver reads a valid frame exactly --------------------------------------------------

@pytest.mark.parametrize("chans", [[], [255], [0, 128, 255], list(range(0, 256, 17)), [7] * 512])
def test_a_valid_frame_decodes_to_the_exact_channels(chans):
    start, ch = D.decode(wave(chans))
    assert start == 0
    assert ch == chans


def test_a_non_zero_start_code_is_reported():
    start, ch = D.decode(wave([10, 20, 30], start_code=0x17))
    assert start == 0x17 and ch == [10, 20, 30]


def test_channels_helper_pads_and_truncates():
    assert D.channels(wave([1, 2, 3]), want=5) == [1, 2, 3, 0, 0]
    assert D.channels(wave([1, 2, 3, 4, 5]), want=2) == [1, 2]


def test_a_mark_between_slots_is_allowed():
    start, ch = D.decode(wave([11, 22, 33], mtbs_ns=40_000.0))
    assert start == 0 and ch == [11, 22, 33]


def test_the_full_512_channels_round_trip():
    chans = [(i * 7) & 0xFF for i in range(512)]
    assert D.channels(wave(chans)) == chans


# ---- controls: each malformed wire is refused --------------------------------------------------

def test_the_clock_taken_for_the_wrong_rate_is_refused():
    # a sender at 2 us a bit (double speed, wrong clock) frames wrong when sampled at the spec's 4 us
    with pytest.raises(D.Bad):
        D.decode(wave([1, 2, 3], bit_ns=2000.0))


def test_no_break_is_refused():
    # a low too short to be a break: the frame is never found
    with pytest.raises(D.Bad):
        D.decode(wave([1, 2, 3], break_ns=20_000.0))


def test_a_short_mark_after_break_is_refused():
    with pytest.raises(D.Bad):
        D.decode(wave([1, 2, 3], mab_ns=2_000.0))


def test_a_slot_without_its_stop_bits_is_refused():
    with pytest.raises(D.Bad, match="stop"):
        D.decode(wave([1, 2, 3], drop_stop=1))


def test_msb_first_is_refused_or_wrong():
    # a sender that sends MSB-first produces different values; for a value like 0x01 vs 0x80 they differ
    start, ch = D.decode(wave([0x01], lsb=False))
    assert ch != [0x01]                                      # the receiver reads LSB-first, so it sees 0x80


def test_an_undriven_pin_is_refused():
    w = wave([1, 2, 3])
    w[len(w) // 2] = None                                    # a moment the sender did not drive
    with pytest.raises(D.Bad, match="driven"):
        D.decode(w)


def test_a_wire_that_ends_inside_a_slot_is_refused():
    w = wave([1, 2, 3, 4, 5])
    w = w[: int(len(w) * 0.6)]                               # cut mid-frame
    with pytest.raises(D.Bad):
        D.decode(w)


# ---- the chip firmware: the real bit-engine drives the line, the judge reads it back -----------

import dmx as F  # noqa: E402


def _run(change=None, tick=F.TICK, frames=1):
    """Run the chip and return the first `frames` complete frames the judge finds (stopping before any
    trailing partial frame)."""
    d = F.Dmx(change=change, tick=tick)
    d.run((F.NLEV * (frames + 1) + 200) * F.BIT_NS / 1000.0)
    out = []
    for fr in D.frames(d.levels()):
        out.append(fr)
        if len(out) >= frames:
            break
    return out


def test_the_chip_drives_the_exact_channels():
    start, ch = D.decode(_chip_levels())
    assert start == F.START_CODE
    assert ch == F.CHANNELS


def test_the_frame_repeats_identically():
    frs = _run(frames=2)
    assert len(frs) == 2
    assert frs[0] == frs[1]                                  # DMX resends the same frame for ever
    assert frs[0][0] == F.START_CODE and frs[0][1:] == F.CHANNELS


def _chip_levels(change=None, tick=F.TICK, frames=2):
    d = F.Dmx(change=change, tick=tick)
    d.run((F.NLEV * (frames + 1) + 200) * F.BIT_NS / 1000.0)
    return d.levels()


GOOD = [F.START_CODE] + F.CHANNELS


def _good_frames(lev, k):
    """Up to k frames the judge finds, stopping before any trailing partial (a Bad ends the scan)."""
    out = []
    try:
        for fr in D.frames(lev):
            out.append(fr)
            if len(out) >= k:
                break
    except D.Bad:
        pass
    return out


def test_the_break_and_mab_are_in_spec():
    # decode only succeeds if it found a break >= 88 us and a MAB >= 8 us, so a clean decode proves both
    start, ch = D.decode(_chip_levels())
    assert start == F.START_CODE and ch == F.CHANNELS


# controls: each planted firmware fault (or a wrong clock) makes the judge refuse the line

def test_control_a_dropped_stop_bit_is_refused():
    with pytest.raises(D.Bad):
        D.decode(_chip_levels(change=("ldi r3, 1               ; 2 STOP bits (high)",
                                      "ldi r3, 0               ; 2 STOP bits (high)")))


def test_control_a_break_held_high_cannot_separate_frames():
    # The break is what marks a frame. The good line gives two identical clean frames; a fault that drives the
    # break high (no low break) leaves the judge unable to separate frames, so it does not see two clean frames.
    assert _good_frames(_chip_levels(), 2) == [GOOD, GOOD]
    bad = _good_frames(_chip_levels(change=("brk:    ldi r3, 0", "brk:    ldi r3, 1")), 2)
    assert bad != [GOOD, GOOD]


def test_control_a_mark_after_break_too_short_is_refused():
    with pytest.raises(D.Bad):
        D.decode(_chip_levels(change=(f"ldi r1, {F.MAB_TICKS}", "ldi r1, 1")))


def test_control_the_data_sent_msb_first_comes_out_wrong():
    # the chip sends LSB first (DMX); a fault that sends MSB first is read back as the wrong channels
    msb = ("""dbit:   ld r1, [r0+CURBYTE]
        andi r1, 1
        mov r3, r1
        call emit
        ld r1, [r0+CURBYTE]
        shri r1, 1
        st r1, [r0+CURBYTE]""",
           """dbit:   ld r1, [r0+CURBYTE]
        shri r1, 7
        andi r1, 1
        mov r3, r1
        call emit
        ld r1, [r0+CURBYTE]
        shli r1, 1
        andi r1, 255
        st r1, [r0+CURBYTE]""")
    start, ch = D.decode(_chip_levels(change=msb))
    assert ch != F.CHANNELS                                 # bit-reversed channel bytes


def test_control_the_clock_taken_at_half_rate_is_refused():
    with pytest.raises(D.Bad):
        D.decode(_chip_levels(tick=F.TICK // 2))
