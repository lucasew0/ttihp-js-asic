"""Proof: the mid-plane CRC/LFSR unit (braavos_crc) computes a faithful CRC for every input.

The unit is configurable -- width 1..32, any polynomial, normal (MSB-first, shift left) or reflected
(LSB-first, shift right) -- and it runs either one bit per strobe from an engine tap (registered, so one
clock late) or one bit per clock for eight clocks after a FEED byte (CFG bit 15 reads 1 while busy).

Idea 124 checked the unit on a handful of sampled values. Nothing proved it right for EVERY input. Here:

  STEP       -- one feed clock takes the register exactly one bit-serial LFSR step, for every
                (crc, poly, width, reflect, feed byte). This pins the mux (tap vs feed), the feed-bit
                order select (CFG bit 10), and the width mask.
  MASK       -- after any step the register stays inside the width: bits above the width are 0, every width.
  FEED       -- the eight-clock feed REDUCES to eight bit steps of the byte in the configured order, and the
                busy flag (feed_cnt != 0) is high for exactly those eight clocks and low on the ninth. This
                is the real sequential check: the shift register, the count and the busy timing.
  TAP        -- an engine tap bit updates the register by one step, one clock late (the tap is registered);
                an init strobe loads INIT & mask.

The STEP formula IS the definition of a CRC, so STEP alone could be a restatement. It is not left alone:
FEED/MASK/TAP check the sequencing and the configurability that the formula does not, and test_tally.py
proves several PUBLISHED CRC check values (CRC-16/CCITT 0x29B1, CRC-8/Maxim, CRC-32 0xCBF43926) symbolically
by unrolling the hardware -- an independent anchor, so a wrong step would miss the known answers.

All one clock (or eight) from any state, so they hold for ever. No chip change."""

import os

import z3

from lib.prove import Counterexample, valid
from lib.rtl import Rtl

SRC = os.environ.get("VERIFY_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")
FILE = "braavos_crc.v"
TOP = "braavos_crc"


def load(src=None):
    return Rtl([os.path.join(src or SRC, FILE)], "braavos_crc")


def mask_of(wm1):
    """2**width - 1, width = wm1 + 1 (wm1 is 5 bits, so width 1..32)."""
    w = z3.ZeroExt(27, wm1)
    return z3.If(wm1 == 31, z3.BitVecVal(0xFFFFFFFF, 32), (z3.BitVecVal(1, 32) << (w + 1)) - 1)


def step_ref(c, bit, poly, wm1, reflect):
    """One bit-serial LFSR/CRC step -- the definition. c, poly: 32-bit; wm1: 5-bit; bit, reflect: 1-bit."""
    msk = mask_of(wm1)
    topbit = z3.Extract(0, 0, z3.LShR(c, z3.ZeroExt(27, wm1)))        # c[width-1], the normal-mode feedback tap
    fb_norm = topbit ^ bit
    norm = ((c << 1) ^ z3.If(fb_norm == 1, poly, z3.BitVecVal(0, 32))) & msk
    fb_refl = z3.Extract(0, 0, c) ^ bit
    refl = (z3.LShR(c, 1) ^ z3.If(fb_refl == 1, poly, z3.BitVecVal(0, 32))) & msk
    return z3.If(reflect == 1, refl, norm)


def _step_rtl(r, state, **ins):
    """The RTL one clock on: state (dict name->term) and inputs (given, rest 0) -> next-state dict."""
    sub = []
    for n, v in r.inputs.items():
        val = ins.get(n, 0)
        sub.append((v, val if z3.is_bv(val) else z3.BitVecVal(val, v.size())))
    for n, v in r.state.items():
        sub.append((v, state[n]))
    return {n: z3.simplify(z3.substitute(t, *sub)) for n, t in r.next.items()}


def _rdata(r, state, addr, **ins):
    """csr_rdata combinational at csr_addr=addr, for reading the busy flag."""
    sub = [(r.inputs["csr_addr"], z3.BitVecVal(addr, 3))]
    for n, v in r.inputs.items():
        if n == "csr_addr":
            continue
        val = ins.get(n, 0)
        sub.append((v, val if z3.is_bv(val) else z3.BitVecVal(val, v.size())))
    for n, v in r.state.items():
        sub.append((v, state[n]))
    return z3.simplify(z3.substitute(r.outputs["csr_rdata"], *sub))


def _idle_cfg(cfg):
    """A configuration for a plain feed: no tap (bit6), no search (bit11)."""
    return z3.And(z3.Extract(6, 6, cfg) == 0, z3.Extract(11, 11, cfg) == 0)


def feed_assumptions(s):
    """State set up for a byte feed, clean of taps and searches."""
    return [s["tap_v"] == 0, s["tap_ini"] == 0, _idle_cfg(s["cfg"])]


def prove_step(src=None):
    """One feed clock == one bit step, for every crc/poly/width/reflect/byte."""
    r = load(src)
    s = r.state
    cfg, crc, poly = s["cfg"], s["crc"], s["poly"]
    wm1, reflect = z3.Extract(4, 0, cfg), z3.Extract(5, 5, cfg)
    feed_bit = z3.If(z3.Extract(10, 10, cfg) == 1, z3.Extract(0, 0, s["feed_sr"]), z3.Extract(7, 7, s["feed_sr"]))
    nxt = _step_rtl(r, s)
    assume = [s["feed_cnt"] != 0] + feed_assumptions(s)
    valid(nxt["crc"] == step_ref(crc, feed_bit, poly, wm1, reflect), assume)


def prove_mask(src=None):
    """After any feed step the register is inside the width (no stray high bits), every width."""
    r = load(src)
    s = r.state
    wm1 = z3.Extract(4, 0, s["cfg"])
    nxt = _step_rtl(r, s)
    assume = [s["feed_cnt"] != 0] + feed_assumptions(s)
    valid(nxt["crc"] & ~mask_of(wm1) == 0, assume)


def prove_feed(src=None):
    """The eight-clock feed == eight bit steps of the byte; busy high for exactly eight clocks."""
    r = load(src)
    s0 = dict(r.state)
    # A clean start: full byte loaded, count 8, no tap/search pending, no writes.
    cfg, poly, crc0, byte = s0["cfg"], s0["poly"], s0["crc"], s0["feed_sr"]
    wm1, reflect, lsb = z3.Extract(4, 0, cfg), z3.Extract(5, 5, cfg), z3.Extract(10, 10, cfg)
    assume = [s0["tap_v"] == 0, s0["tap_ini"] == 0, _idle_cfg(cfg), s0["feed_cnt"] == 8]
    # reference: fold the eight bits of the byte in the configured order
    ref = crc0
    for i in range(8):
        bit = z3.If(lsb == 1, z3.Extract(0, 0, z3.LShR(byte, i)), z3.Extract(0, 0, z3.LShR(byte, 7 - i)))
        ref = step_ref(ref, bit, poly, wm1, reflect)
    st = s0
    busy_ok = []
    for k in range(8):
        busy_ok.append(z3.Extract(15, 15, _rdata(r, st, 0, rst=0)) == 1)       # busy while feeding
        st = _step_rtl(r, st, rst=0)
    busy_ok.append(z3.Extract(15, 15, _rdata(r, st, 0, rst=0)) == 0)           # idle after eight clocks
    valid(z3.And(st["crc"] == ref, *busy_ok), assume)


def prove_tap(src=None):
    """A registered engine-tap bit steps the register once; an init strobe loads INIT & mask."""
    r = load(src)
    s = r.state
    cfg, crc, poly = s["cfg"], s["crc"], s["poly"]
    wm1, reflect = z3.Extract(4, 0, cfg), z3.Extract(5, 5, cfg)
    nxt = _step_rtl(r, s)
    # tap has priority over feed; tap_v already registered, so this clock just applies it
    tap = [s["tap_v"] == 1, s["tap_ini"] == 0]
    valid(nxt["crc"] == step_ref(crc, z3.Extract(0, 0, s["tap_bit"]), poly, wm1, reflect), tap)
    ini = [s["tap_ini"] == 1]
    valid(nxt["crc"] == s["init"] & mask_of(wm1), ini)


CLAIMS = {
    "one feed clock is one bit step": prove_step,
    "the register stays inside its width": prove_mask,
    "eight clocks fold the byte, busy for eight": prove_feed,
    "a tap is one delayed step, init loads init": prove_tap,
}


def noticed_by(src=None):
    """The claims that FAIL on the given src (used by the planted-fault controls)."""
    out = []
    for name, fn in CLAIMS.items():
        try:
            fn(src)
        except Counterexample:
            out.append(name)
    return out


def prove_all(src=None):
    for fn in CLAIMS.values():
        fn(src)


if __name__ == "__main__":
    prove_all()
    print("all CRC claims proved")
