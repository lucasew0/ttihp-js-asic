"""The CRC/LFSR unit is a faithful CRC: every claim holds on the base chip, each planted fault
(wrong shift direction, wrong feed count, wrong width mask, feed order ignored, a tap not applied)
breaks the matching claim, and the unit reproduces PUBLISHED CRC check values -- an independent anchor
that a restatement of the step formula could not fake, since the constants come from the standards."""

import os
import tempfile

import pytest
import z3

from lib.rtl import Rtl
from tally import CLAIMS, FILE, TOP, load, mask_of, noticed_by, prove_all

ORIG = open(os.path.join(os.path.dirname(__file__), "..", "..", "src", FILE)).read()
MSG = [ord(c) for c in "123456789"]       # the standard CRC check string


def patched(old, new):
    assert ORIG.count(old) == 1, f"anchor not unique -- the RTL moved: {old!r}"
    text = ORIG.replace(old, new)
    assert text != ORIG
    d = tempfile.mkdtemp()
    open(os.path.join(d, FILE), "w").write(text)
    return d


def crc_bytes(cfg, poly, crc0, data):
    """Run the real RTL: feed each byte as eight clocks, carry the register across. Concrete -> a constant."""
    r = load()
    from tally import _step_rtl
    st = {n: z3.BitVecVal(0, v.size()) for n, v in r.state.items()}
    st["cfg"], st["poly"], st["crc"] = (z3.BitVecVal(cfg, 12), z3.BitVecVal(poly, 32), z3.BitVecVal(crc0, 32))
    for byte in data:
        st["feed_sr"], st["feed_cnt"], st["tap_v"], st["tap_ini"] = (
            z3.BitVecVal(byte, 8), z3.BitVecVal(8, 4), z3.BitVecVal(0, 1), z3.BitVecVal(0, 1))
        for _ in range(8):
            st = _step_rtl(r, st, rst=0)
    return z3.simplify(st["crc"]).as_long()


# ---- the claims hold on the real chip -------------------------------------------------

def test_every_claim_has_a_name():
    assert set(CLAIMS) == {
        "one feed clock is one bit step", "the register stays inside its width",
        "eight clocks fold the byte, busy for eight", "a tap is one delayed step, init loads init"}


def test_all_claims_proved_on_the_base_chip():
    prove_all()                       # raises Counterexample if any fails


def test_no_false_positive():
    assert noticed_by() == []         # nothing is wrongly reported broken on the clean src


def test_the_width_mask_is_two_to_the_width_minus_one():
    for w in (1, 8, 16, 24, 32):
        assert z3.simplify(mask_of(z3.BitVecVal(w - 1, 5))).as_long() == (1 << w) - 1


# ---- published check values, proven through the hardware (independent anchor) ---------

# CFG fields: [4:0] width-1, [5] reflect, [10] feed LSB first. (bit6 tap, bit11 search both 0 here.)
def cfg(width, reflect, lsb):
    return (width - 1) | (reflect << 5) | (lsb << 10)


def test_crc16_ccitt_false_check_value():
    # normal, width 16, poly 0x1021, init 0xFFFF, no reflection -> "123456789" = 0x29B1 (published)
    assert crc_bytes(cfg(16, 0, 0), 0x1021, 0xFFFF, MSG) == 0x29B1


def test_crc8_maxim_check_value():
    # reflected (1-Wire/DS18B20), width 8, reflected poly 0x8C, init 0, LSB first -> 0xA1 (published)
    assert crc_bytes(cfg(8, 1, 1), 0x8C, 0x00, MSG) == 0xA1


def test_crc32_check_value():
    # reflected, width 32, reflected poly 0xEDB88320, init all-ones -> 0x340BC6D9 before the final xor
    # (the published 0xCBF43926 is that xor'd with 0xFFFFFFFF; the unit does no final xor)
    assert crc_bytes(cfg(32, 1, 1), 0xEDB88320, 0xFFFFFFFF, MSG) == (0xCBF43926 ^ 0xFFFFFFFF)


# ---- planted faults: each breaks exactly the claim that should catch it ----------------

def test_wrong_shift_direction_breaks_the_step():
    src = patched("step = ((c << 1)", "step = ((c >> 1)")       # normal mode shifts the wrong way
    bad = noticed_by(src)
    assert "one feed clock is one bit step" in bad


def test_wrong_feed_count_breaks_the_fold():
    src = patched("feed_cnt <= feed_cnt - 4'd1;", "feed_cnt <= feed_cnt - 4'd2;")
    assert "eight clocks fold the byte, busy for eight" in noticed_by(src)


def test_wrong_width_mask_breaks_the_mask_and_step():
    src = patched("(32'd1 << (wm1 + 5'd1))", "(32'd1 << (wm1 + 5'd2))")
    bad = noticed_by(src)
    assert "the register stays inside its width" in bad


def test_ignoring_the_feed_order_breaks_the_fold():
    src = patched("wire       feed_bit = cfg[10] ? feed_sr[0] : feed_sr[7];",
                  "wire       feed_bit = feed_sr[7];")           # always MSB first, ignores LSB mode
    assert "eight clocks fold the byte, busy for eight" in noticed_by(src)


def test_an_inverted_tap_bit_breaks_the_tap():
    # invert rather than drop the tap bit: dropping it makes tap_bit a dead reg yosys prunes
    src = patched("tap_v ? tap_bit : feed_bit & ~search", "tap_v ? ~tap_bit : feed_bit & ~search")
    assert "a tap is one delayed step, init loads init" in noticed_by(src)


def test_the_published_vector_moves_when_the_step_is_wrong():
    # the anchor bites: a wrong shift no longer reproduces 0x29B1
    src = patched("step = ((c << 1)", "step = ((c >> 1)")
    r = Rtl([os.path.join(src, FILE)], TOP)
    # run the concrete CCITT feed on the faulty RTL
    from tally import _step_rtl
    st = {n: z3.BitVecVal(0, v.size()) for n, v in r.state.items()}
    st["cfg"], st["poly"], st["crc"] = z3.BitVecVal(cfg(16, 0, 0), 12), z3.BitVecVal(0x1021, 32), z3.BitVecVal(0xFFFF, 32)
    for byte in MSG:
        st["feed_sr"], st["feed_cnt"] = z3.BitVecVal(byte, 8), z3.BitVecVal(8, 4)
        for _ in range(8):
            st = _step_rtl(r, st, rst=0)
    assert z3.simplify(st["crc"]).as_long() != 0x29B1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
