"""What the checksum unit does is long division, and every clock of it is accounted for.

tally.py compares a clock of the unit with the same formula written again. Here the formula does not occur. Three claims say
what a checksum is, one says what happens in every clock:

  CLOCK      from any state, with any inputs: what the four registers, the two counters, the feed byte, the registered tap and
             the read port hold next. A start strobe wins, then a tap bit, then a feed bit, which waits and is not lost.
  REMAINDER  taking in bit b makes the register the remainder of (c * x + b * x^w) divided by x^w + POLY, over GF(2). Said
             without a formula for it: the new value has at most w bits, and differs from the number divided by nothing or by
             exactly one divisor. Only the remainder does that.
  MIRROR     in reflected mode the same is true of the register, POLY and the result read backwards within the width. The register
             must lie within the width before, as it does after every start and every bit; only a VALUE written too wide doesn't.
  LINEAR     two messages and their sum: the register of the sum is the sum of the registers. So what a flipped bit does to a
             checksum doesn't depend on the message, which is what the search (idea 33) rests on.
  SEARCH     while nobody feeds or taps: it stands still when VALUE is INIT or no places are left, otherwise it takes in a 0 and
             one place is gone. By induction LEFT stops at N - k for the smallest k with VALUE * x^k = INIT, and 0 means none.

Each is one clock from any state, so they hold for ever."""

import z3

from lib.prove import Counterexample, valid
from tally import load, mask_of, _step_rtl

B = z3.BitVecVal
bit = lambda x, k: z3.Extract(k, k, x)
on = lambda x: x == 1


def absorb(r, s, c, b, **more):
    """the register after the unit has taken in bit b from the tap, holding c before; the Verilog's own answer"""
    if "tap_sum" in s:
        more["tap_sum"] = B(0, 1)
    return _step_rtl(r, dict(s, crc=c, tap_v=B(1, 1), tap_ini=B(0, 1), tap_bit=b, **more), rst=0, csr_we=0)["crc"]


def clock(src=None):
    r = load(src)
    s, i = r.state, r.inputs
    cfg, eng, rx = s["cfg"], z3.Extract(8, 7, s["cfg"]), on(bit(s["cfg"], 9))
    pick = lambda t, x: bit(z3.LShR(z3.If(rx, x, t), z3.ZeroExt(2, eng)), 0)
    tap = on(bit(cfg, 6))
    want = {"tap_v": z3.If(tap, pick(i["tx_v"], i["rx_v"]), B(0, 1)), "tap_bit": pick(i["tx_bit"], i["rx_bit"]), "tap_ini": z3.If(tap, pick(i["init_tx"], i["init_rx"]), B(0, 1))}
    top = z3.If(on(bit(cfg, 5)), bit(s["crc"], 0), bit(z3.LShR(s["crc"], z3.ZeroExt(27, z3.Extract(4, 0, cfg))), 0))
    sums = "tx_sum_v" in i                                                        # a chip whose unit also sends the checksum (idea 42's)
    if sums:
        send = pick(i["tx_sum_v"], i["rx_sum_v"])
        want["tap_v"], want["tap_sum"] = z3.If(tap, pick(i["tx_v"], i["rx_v"]) | send, B(0, 1)), send
    start, tapped, left = on(s["tap_ini"]), on(s["tap_v"]), s["left"]
    search = z3.And(on(bit(cfg, 11)), left != 0, s["crc"] != s["init"])
    feeds = z3.And(s["feed_cnt"] != 0, z3.Not(tapped))
    lsb = on(bit(cfg, 10))
    took = z3.If(tapped, z3.If(on(s["tap_sum"]), top, s["tap_bit"]) if sums else s["tap_bit"], z3.If(search, B(0, 1), z3.If(lsb, bit(s["feed_sr"], 0), bit(s["feed_sr"], 7))))
    crc = z3.If(start, s["init"] & mask_of(z3.Extract(4, 0, cfg)), z3.If(z3.Or(tapped, feeds, search), absorb(r, s, s["crc"], took), s["crc"]))
    now = dict(cfg=cfg, poly=s["poly"], init=s["init"], crc=crc, left=z3.If(search, left - 1, left), feed_cnt=z3.If(feeds, s["feed_cnt"] - 1, s["feed_cnt"]),
               feed_sr=z3.If(feeds, z3.If(lsb, z3.LShR(s["feed_sr"], 1), s["feed_sr"] << 1), s["feed_sr"]))
    d, hi, lo = i["csr_wdata"], lambda x: z3.Extract(31, 16, x), lambda x: z3.Extract(15, 0, x)
    w = lambda a: z3.And(on(i["csr_we"]), i["csr_addr"] == a)
    seek = z3.And(w(7), on(bit(cfg, 11)))
    feed = z3.And(w(7), z3.Not(on(bit(cfg, 11))))
    after = {"cfg": z3.If(w(0), z3.Extract(cfg.size() - 1, 0, d), now["cfg"])}
    for n, a in (("poly", 1), ("init", 3), ("crc", 5)):
        after[n] = z3.Concat(z3.If(w(a + 1), d, hi(now[n])), z3.If(w(a), d, lo(now[n])))
    after["left"] = z3.If(w(5), B(0, 14), z3.If(seek, z3.Extract(13, 0, d), now["left"]))
    after["feed_cnt"], after["feed_sr"] = z3.If(feed, B(8, 4), now["feed_cnt"]), z3.If(feed, z3.Extract(7, 0, d), now["feed_sr"])
    if "match" in r.next:                                                         # idea 118
        after["match"] = z3.If(z3.And(bit(cfg, 4) == 0, lo(s["crc"]) == hi(s["init"])), B(1, 1), B(0, 1))
    rst = on(i["rst"])
    both = [r.next[n] == z3.If(rst, B(0, v.size()), v) for n, v in {**want, **after}.items()]
    assert {*want, *after} == set(r.next), "a register nobody looks at"
    a = i["csr_addr"]
    busy = z3.Concat(z3.If(s["feed_cnt"] != 0, B(1, 1), B(0, 1)), B(0, 15 - cfg.size()), cfg)
    read = [busy, lo(s["poly"]), hi(s["poly"]), lo(s["init"]), hi(s["init"]), lo(s["crc"]), hi(s["crc"]), z3.If(on(bit(cfg, 11)), z3.Concat(z3.If(search, B(1, 1), B(0, 1)), B(0, 1), left), B(0, 16))]
    both += [z3.Implies(a == k, r.outputs["csr_rdata"] == v) for k, v in enumerate(read)]
    if sums:
        for n, mine in (("tx_sum", z3.Not(rx)), ("rx_sum", rx)):
            both += [bit(r.outputs[n], k) == z3.If(z3.And(tap, mine, eng == k), top ^ bit(cfg, 12), B(0, 1)) for k in range(4)]
    valid(z3.And(both), [])


def parts(s):
    w1 = z3.Extract(4, 0, s["cfg"])
    return w1, mask_of(w1), on(bit(s["cfg"], 5))


def backwards(x, w1):
    """the lowest w1 + 1 bits of x, read from the other end"""
    return z3.LShR(z3.Concat(*[bit(x, k) for k in range(32)]), z3.ZeroExt(27, 31 - w1))


def divides(c, b, poly, new, w1):
    """new is the remainder of c * x + b * x^w by x^w + poly"""
    X, W = (lambda v: z3.ZeroExt(2, v)), z3.ZeroExt(29, w1) + 1
    number, divisor = (X(c) << 1) ^ (z3.ZeroExt(33, b) << W), (B(1, 34) << W) | X(poly)
    return z3.And(z3.LShR(X(new), W) == 0, z3.Or(X(new) == number, X(new) == number ^ divisor))


def remainder(src=None):
    r = load(src)
    s, b = r.state, z3.BitVec("b", 1)
    w1, m, refl = parts(s)
    valid(divides(s["crc"] & m, b, s["poly"] & m, absorb(r, s, s["crc"], b), w1), [z3.Not(refl)])


def mirror(src=None):
    r = load(src)
    s, b = r.state, z3.BitVec("b", 1)
    w1, m, refl = parts(s)
    new = absorb(r, s, s["crc"], b)
    valid(z3.And(new & ~m == 0, divides(backwards(s["crc"], w1), b, backwards(s["poly"], w1), backwards(new, w1), w1)), [refl, s["crc"] & ~m == 0])


def linear(src=None):
    r = load(src)
    s, c, a, b = r.state, z3.BitVec("c", 32), z3.BitVec("a", 1), z3.BitVec("b", 1)
    valid(absorb(r, s, s["crc"] ^ c, a ^ b) == absorb(r, s, s["crc"], a) ^ absorb(r, s, c, b), [])


def search(src=None):
    r = load(src)
    s = r.state
    n = _step_rtl(r, s, rst=0, csr_we=0)
    quiet = [s["tap_v"] == 0, s["tap_ini"] == 0, s["feed_cnt"] == 0, bit(s["cfg"], 11) == 1]
    rests = z3.Or(s["crc"] == s["init"], s["left"] == 0)
    valid(z3.And(n["init"] == s["init"], n["cfg"] == s["cfg"], n["poly"] == s["poly"], z3.If(rests, z3.And(n["crc"] == s["crc"], n["left"] == s["left"]), z3.And(n["crc"] == absorb(r, s, s["crc"], B(0, 1)), n["left"] == s["left"] - 1))), quiet)


CLAIMS = {"every clock": clock, "the remainder of a division": remainder, "the same backwards": mirror, "a sum of messages": linear, "the search": search}


def noticed_by(src=None):
    out = []
    for n, f in CLAIMS.items():
        try:
            f(src)
        except Counterexample:
            out.append(n)
    return out


if __name__ == "__main__":
    for n, f in CLAIMS.items():
        f()
        print("proved:", n)
