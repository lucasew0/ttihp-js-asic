"""Proof: every instruction of a bit-engine is finished after a bounded number of ticks, unless it rests where it may.

astir.py says that the program counter stays where it is or goes to one of two places. An engine that stays for ever does so
too. Here every clock of a running engine has to be one of three things, and nothing else:
* done: the instruction is carried out and the engine goes to the next one, or where a JMP leads, and runs on (HALT: stops);
* rest: a WAIT whose condition doesn't hold, a blocking PULL or an OUT with nothing to send, a blocking PUSH with a full
  queue, an edge on the lane of the clock recovery (it begins the tick anew). The instruction waits, nothing is lost;
* closer: the engine stays, and (passes, delay, divider) gets smaller, read like a number with three digits. `passes` is how
  often OUT or IN still have to go through: twice for a Manchester bit, and once more for a stuffed bit before it.
So an instruction takes at most 4 passes of at most 32 ticks each, plus its rests. In clocks, without clock
recovery: the engine looks at its instruction again after at most max(1, div_cnt) + dly_cnt * (DIV_INT + 1 if there is a
fraction), because a delay counts ticks. The queues and the program store are cut
away: whatever they say, it holds. What the instructions do is prove/'s business.

One setting is left out, and the manual warns of it: bit stuffing after N = 1 equal bits of either level never ends."""

import os

import z3

from lib.prove import Counterexample, valid
from lib.rtl import Rtl

SRC = os.environ.get("VERIFY_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")
FILE = "braavos_bit_engine.v"
OP_JMP, OP_WAIT, OP_OUT, OP_IN, OP_SET, OP_LD, OP_CTL, OP_NONE = range(8)
MANCHESTER = 2


def load(src=None):
    return Rtl([os.path.join(src or SRC, FILE), os.path.join(SRC, "braavos_fifo.v")], "braavos_bit_engine", cut=("braavos_fifo",))


def bits(v, hi, lo=None):
    return z3.Extract(hi, hi if lo is None else lo, v)


def on(v, k):
    return bits(v, k) == 1


class Clock:
    """One clock of a running engine that nobody starts, stops or sets up, in the words of the manual."""

    def __init__(self, r):
        self.r, s, i = r, r.state, r.inputs
        self.instr = w = i["instr"]
        self.op, self.arg = bits(w, 15, 13), bits(w, 7, 0)
        self.shift, self.code = s["cfg_shift"], s["cfg_code"]
        self.tick = z3.ULE(s["div_cnt"], 1)
        self.issue = z3.And(s["dly_cnt"] == 0, z3.Or(self.tick, self.op == OP_WAIT))
        self.lanes = i["lane_in"] ^ z3.Concat(*[bits(s["cfg_lane"], 4 * k + 2) for k in (3, 2, 1, 0)])
        self.some = z3.Or(i["u_txf.empty"] == 0, s["tx_cnt"] != 0)
        self.extra = "sum_bad" in s                                                   # a later chip: checksums in OUT, IN, JMP
        self.sends = z3.And(self.op == OP_OUT, bits(w, 5, 4) == 0)                  # OUT of the queue's bits
        self.hears = z3.And(self.op == OP_IN, on(w, 5))                              # IN through the decoder
        self.after = z3.If(s["pc"] == s["cfg_wrap_top"], s["cfg_wrap_bot"], s["pc"] + 1)
        self.quiet = [i["rst"] == 0, i["g_start"] == 0, i["g_stop"] == 0, i["csr_we"] == 0, s["run"] == 1]
        self.stuff_n = z3.ZeroExt(1, bits(self.code, 6, 4)) + 1
        self.ends = z3.Or(self.stuff_n != 1, on(self.code, 7))                       # the setting that is left out

    def lane(self, v, k):
        return (z3.LShR(v, z3.ZeroExt(2, k)) & 1) == 1

    def wait_holds(self):
        """The condition of a WAIT."""
        s, k, pol, src = self.r.state, bits(self.instr, 5, 4), on(self.instr, 7), bits(self.instr, 3, 0)
        now, before = self.lane(self.lanes, k), self.lane(s["lane_d"], k)
        edge = z3.And(now != before, now == pol)
        return z3.If(src == 0, now == pol, z3.If(src == 1, edge, z3.If(src == 2, self.some == pol, z3.If(
            src == 3, (s["doorbell"] == 1) == pol, z3.If(src == 4, (s["rflx_hit"] == 1) == pol, False)))))

    def sound(self, s):
        """Only a Manchester bit has a second half, and after the first half of a stuffed bit the run of equal bits is over."""
        out, hear = z3.And(self.sends, bits(self.code, 1, 0) == MANCHESTER), z3.And(self.hears, bits(self.code, 3, 2) == MANCHESTER)
        return z3.Or(s["phase"] == 0, hear, z3.And(out, z3.Or(s["m_stuff"] == 0, z3.ULE(s["tx_run"], z3.If(on(self.code, 7), z3.BitVecVal(0, 4), 1)))))

    def jump_taken(self):
        s, i, c = self.r.state, self.r.inputs, bits(self.instr, 11, 8)
        yes = z3.Or(c == 0, z3.And(c == 1, s["x_reg"] != 0), z3.And(c == 2, s["y_reg"] != 0),
                    z3.And(c == 3, self.lane(self.lanes, bits(self.instr, 7, 6))), z3.And(c == 4, s["rflx_hit"] == 1),
                    z3.And(c == 5, s["coll"] == 1), z3.And(c == 6, self.some), z3.And(c == 7, i["u_rxf.full"] == 0),
                    z3.And(c == 8, s["err"] == 1), z3.And(c == 9, s["tx_cnt"] == 0), z3.And(c == 10, s["doorbell"] == 1),
                    *([z3.And(c == 11, s["late"] == 1), z3.And(c == 12, s["sum_bad"] == 1)] if self.extra else []))
        return yes != on(self.instr, 12)

    def goes_to(self):
        return z3.If(z3.And(self.op == OP_JMP, self.jump_taken()), bits(self.instr, 5, 0), self.after)

    def halts(self):
        return z3.And(self.op == OP_CTL, bits(self.instr, 7, 4) == 6)

    def rests(self):
        s, i, sub = self.r.state, self.r.inputs, bits(self.instr, 7, 4)
        blocks = z3.And(self.op == OP_CTL, on(self.instr, 0))
        return z3.Or(z3.And(self.op == OP_WAIT, z3.Not(self.wait_holds())),
                     z3.And(blocks, sub == 0, i["u_txf.empty"] == 1), z3.And(blocks, sub == 1, i["u_rxf.full"] == 1),
                     z3.And(self.sends, on(self.shift, 10), s["tx_cnt"] == 0, i["u_txf.empty"] == 1, s["phase"] == 0,
                            z3.Not(on(self.instr, 0)) if self.extra else True))

    def longest_tick(self):
        """The clocks from one tick to the next: DIV_INT, and one more now and then if there is a fraction."""
        whole = z3.ZeroExt(1, self.r.state["cfg_div_int"])
        return z3.If(whole == 0, 1, whole) + z3.If(self.r.state["cfg_div_frac"] == 0, z3.BitVecVal(0, 17), 1)

    def edge(self):
        """An edge for the clock recovery."""
        k = bits(self.code, 13, 12)
        return z3.And(on(self.code, 11), self.lane(self.lanes, k) != self.lane(self.r.state["lane_d"], k))

    def passes(self, s):
        """How often the instruction still has to go through, this time included, from the state `s` on."""
        one, two, three, four = (z3.BitVecVal(k, 3) for k in (1, 2, 3, 4))

        def of(man, stuffs, in_second_half):
            first = z3.If(stuffs, z3.If(man, four, two), z3.If(man, two, one))
            return z3.If(s["phase"] == 0, first, z3.If(in_second_half, z3.If(man, three, two), one))
        out_stuffs = z3.And(on(s["cfg_code"], 8), s["tx_run"] == self.stuff_n)
        in_stuffs = z3.And(on(s["cfg_code"], 9), s["rx_run"] == self.stuff_n)
        sending = of(bits(self.code, 1, 0) == MANCHESTER, out_stuffs, s["m_stuff"] == 1)
        hearing = of(bits(self.code, 3, 2) == MANCHESTER, in_stuffs, in_stuffs)
        return z3.If(self.sends, sending, z3.If(self.hears, hearing, one))


def claims(r, longest=None):
    """name -> (claim, assumptions); `longest` is the largest DIV_INT (the manual: 43690, on half clocks 32766)."""
    c, s, n = Clock(r), r.state, r.next
    before, after = c.passes(s), c.passes(n)
    runs, stays = n["run"] == 1, n["pc"] == s["pc"]
    last = z3.And(c.issue, z3.Not(c.rests()), before == 1)
    smaller = z3.Or(z3.ULT(n["dly_cnt"], s["dly_cnt"]),
                    z3.And(n["dly_cnt"] == s["dly_cnt"], z3.ULT(n["div_cnt"], s["div_cnt"])))
    c.quiet.append(c.sound(s))
    half_in = s["cfg_hin"] == 1 if c.extra else z3.BoolVal(False)                 # a later chip: pins read on half clocks
    new = z3.ZeroExt(2, n["div_cnt"])
    whole = z3.ZeroExt(2, z3.If(s["cfg_div_int"] == 0, 1, s["cfg_div_int"]))
    return {
        "sound: after a start": (z3.And(n["run"] == 1, n["phase"] == 0), [r.inputs["rst"] == 0, r.inputs["g_start"] == 1]),
        "sound: and it stays so": (z3.If(stays, c.sound(n), n["phase"] == 0), c.quiet),
        "done: the next instruction, or where a JMP leads": (n["pc"] == c.goes_to(), c.quiet + [last]),
        "done: the engine runs on, but for HALT": (runs == z3.Not(c.halts()), c.quiet + [last]),
        "done: a bit is over with its instruction": (n["phase"] == 0, c.quiet + [last]),
        "rest: it stays and waits for the same thing": (
            z3.And(runs, stays, n["dly_cnt"] == 0, n["phase"] == s["phase"], after == before), c.quiet + [c.issue, c.rests()]),
        "closer: one pass less": (z3.And(runs, stays, z3.ULT(after, before)), c.quiet + [c.ends, c.issue, z3.Not(c.rests()), before != 1]),
        "closer: the tick comes, and the delay runs out": (
            z3.And(runs, stays, after == before, smaller), c.quiet + [z3.Not(c.issue), z3.Or(c.tick, z3.Not(c.edge()))]),
        "an edge begins the tick anew, no more": (
            z3.And(runs, stays, after == before, n["dly_cnt"] == s["dly_cnt"]), c.quiet + [z3.Not(c.issue), z3.Not(c.tick), c.edge()]),
        "a new tick is half a tick to two ticks away, and at most 3 clocks": (
            z3.Or(n["div_cnt"] == s["div_cnt"] - 1, z3.And(z3.UGE(new, z3.LShR(whole, 1)), z3.ULE(new, 2 * whole + 3))),
            c.quiet + [z3.ULE(s["cfg_div_int"], longest or z3.If(half_in, z3.BitVecVal(32766, 16), 43690))]),
        "without clock recovery the delay counts ticks, not clocks": (
            z3.If(c.tick, z3.And(n["dly_cnt"] == s["dly_cnt"] - 1, z3.ULE(z3.ZeroExt(1, n["div_cnt"]), c.longest_tick())),
                  z3.And(n["dly_cnt"] == s["dly_cnt"], n["div_cnt"] == s["div_cnt"] - 1)),
            c.quiet + [z3.Not(c.issue), z3.Not(on(s["cfg_code"], 11))]),
        "at most four passes": (z3.And(z3.UGE(before, 1), z3.ULE(before, 4)), []),
    }


def prove_all(r):
    for claim, assume in claims(r).values():
        valid(claim, assume)


def noticed_by(r):
    """The claims that fail."""
    out = []
    for name, (claim, assume) in claims(r).items():
        try:
            valid(claim, assume)
        except Counterexample:
            out.append(name)
    return out
