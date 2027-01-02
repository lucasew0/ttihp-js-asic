"""The chip's S/PDIF output, judged by the independent receiver in spdif.py. The pin waveform decodes back to the exact
audio table at 48 kHz and at 32 kHz, with no underrun; and a set of planted firmware faults, and a wrong clock, are
each caught -- the judge refuses the waveform, the parity fails, or the samples come back wrong."""

import pytest

import chime
import spdif

US = 1800                                                     # build takes ~1.37 ms (the lane idle), then it streams


def decode_chip(change=None, tick=chime.TICK, us=US):
    c = chime.Chime(change=change, tick=tick)
    c.run(us)
    lv = c.levels()
    d = spdif.decode(lv)
    ga = [spdif.sample_of(a) for a, _ in d["frames"]]
    gb = [spdif.sample_of(b) for _, b in d["frames"]]
    return d, ga, gb, spdif.flaws(lv)


def cyclic(got, table):
    """the decoded samples are the table repeating, from its start"""
    return len(got) >= 2 * len(table) and all(got[i] == table[i % len(table)] for i in range(len(got)))


def test_the_pin_decodes_to_the_audio_table_at_48k():
    d, ga, gb, fl = decode_chip()
    assert d["fs"] == 48_000
    assert d["parity_ok"]
    assert fl == []
    assert d["preambles"][0] == "B" and d["preambles"][1] == "W" and d["preambles"][2] == "M"
    assert cyclic(ga, chime.AUDIO_A)
    assert cyclic(gb, chime.AUDIO_B)


def test_it_also_works_at_32k():
    tick = round(chime.CLOCK * 256 / (32_000 * 128))
    d, ga, gb, fl = decode_chip(tick=tick, us=2200)
    assert d["fs"] == 32_000
    assert d["parity_ok"] and fl == []
    assert cyclic(ga, chime.AUDIO_A) and cyclic(gb, chime.AUDIO_B)


def test_there_is_no_underrun():
    """every run between the first and last preamble is one, two or three half-cells -- the lane never starved"""
    c = chime.Chime()
    c.run(US)
    assert spdif.flaws(c.levels()) == []


FAULTS = {
    # drop the parity bit: send 0 for slot 31 instead of the computed even parity
    "parity dropped": ("ld r1, [r0+PAR]         ; slot 31 P: the even-parity bit over slots 4..31",
                       "ldi r1, 0               ; slot 31 P: the even-parity bit over slots 4..31"),
    # first half-cell without its boundary transition (xor with 0, not 1): not biphase-mark any more
    "no boundary transition": ("        ldi r2, 1\n        xor r3, r2\n        andi r3, 1\n        call emit               ; emits r3",
                               "        ldi r2, 0\n        xor r3, r2\n        andi r3, 1\n        call emit               ; emits r3"),
    # a preamble that is not a code violation (M pattern 0xE2 -> 0xAA, no run of three): its subframes cannot sync
    "preamble not a violation": (f"ldi r2, {chime.PRE_M}", "ldi r2, 170"),
    # the sample bits laid down in the wrong order (shift the wrong way): the samples come back corrupted
    "sample bits reversed": ("        ld r1, [r0+BITS]\n        shri r1, 1\n        st r1, [r0+BITS]",
                             "        ld r1, [r0+BITS]\n        shli r1, 1\n        st r1, [r0+BITS]"),
}


@pytest.mark.parametrize("name", FAULTS)
def test_a_planted_fault_is_caught(name):
    try:
        d, ga, gb, fl = decode_chip(change=FAULTS[name])
    except spdif.Bad:
        return                                                # the judge refused the waveform outright
    assert (not d["parity_ok"]) or fl or not (cyclic(ga, chime.AUDIO_A) and cyclic(gb, chime.AUDIO_B)), name


def test_the_clock_taken_for_twice_the_rate_is_refused():
    """the half-cell clocked at half its proper length -- ~81 ns, no S/PDIF rate. The control that can fail: the same
    build, only the divider wrong, and the judge refuses it in nanoseconds."""
    with pytest.raises(spdif.Bad):
        decode_chip(tick=chime.TICK // 2)
