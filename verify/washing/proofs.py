"""python washing/proofs.py: whatever an engine has done before, after wash.py nobody can tell it from an engine after a reset.

1. `washed`: from every state (and with anything on its wires) the writes and the program lead to a state that is `alike` the one after a reset.
2. `alike`: two engines that are alike and get the same from outside do the same on this clock, and are alike again. So for ever.
3. `rests`: between two writes a stopped engine may wait as long as it likes.
4. Controls: without any single step of the washing there is a state that it does not repair."""

import functools
import os
import random
import sys

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

import lib.board  # noqa: E402,F401
from braavos import regs as R  # noqa: E402
from lib.prove import Counterexample, run_jobs, valid  # noqa: E402
from lib.rtl import Rtl  # noqa: E402
from washing import wash  # noqa: E402

SRC = os.environ.get("VERIFY_SRC", os.path.join(HERE, "../../src"))
LOOSE = {"m_bit": "phase", "m_stuff": "phase", "man_s0": "phase", "tx_gap": "tx_seen", "rx_gap": "rx_seen", "tx_wait": "tx_timed", "rx_wait": "rx_timed", "rflx_val": "rflx_hit"}
CLEARED = ("pc", "dly_cnt", "phase", "tx_cnt", "rx_cnt", "tx_run", "rx_run", "tx_seen", "rx_seen", "tx_timed", "rx_timed", "div_cnt", "frac_acc")       # by every start


@functools.cache
def load():
    return Rtl([os.path.join(SRC, f) for f in ("braavos_bit_engine.v", "braavos_fifo.v")], "braavos_bit_engine")


def queue(s, q):
    """The words that are in it, oldest first; those behind are nobody's business"""
    mem, rp, n = [s[f"{q}.mem{i}"] for i in range(4)], s[f"{q}.rp"], s[f"{q}.cnt"]
    pick = lambda i: z3.If(i == 0, mem[0], z3.If(i == 1, mem[1], z3.If(i == 2, mem[2], mem[3])))
    return n, [pick(rp + k) for k in range(4)]


def sound(s):
    """In merged v0.1 a queue keeps its writing pointer as well, and the two have to agree (idea 21). In our chip it is worked out"""
    return [z3.ULE(s[q + ".cnt"], 4) for q in ("u_txf", "u_rxf")] + agree(s)


def agree(s):
    return [s[q + ".wp"] == s[q + ".rp"] + z3.Extract(1, 0, s[q + ".cnt"]) for q in ("u_txf", "u_rxf") if q + ".wp" in s]


def alike(a, b, halfway):
    """[(what, claim)]. `halfway`: a Manchester instruction in its first half is an IN (1) or an OUT (0); nothing but that instruction looks at what it has kept"""
    out = []
    for n in a:
        if n.startswith(("u_txf", "u_rxf")):
            continue
        same = a[n] == b[n]
        if n in LOOSE:
            same = z3.Implies(a[LOOSE[n]] == 1, same)                   # looked at only while that is set
        if n in ("m_bit", "m_stuff", "man_s0"):
            same = z3.Implies(halfway == (n == "man_s0"), same)
        if n in ("tx_last", "rx_last"):
            same = z3.Implies(a[n[:2] + "_run"] != 0, same)
        if n in LOOSE and n != "rflx_val" or n in CLEARED or n in ("tx_last", "rx_last"):
            same = z3.Implies(a["run"] == 1, same)                      # a stopped engine does not look at them
        out.append((n, same))
    for q in ("u_txf", "u_rxf"):
        (n, x), (m, y) = queue(a, q), queue(b, q)
        out.append((q, z3.And(n == m, *[z3.Implies(z3.UGT(n, k), x[k] == y[k]) for k in range(4)])))
    return out


def outputs(r, a, b):
    """What the rest of the chip sees. Words of an empty queue are nobody's business, and nor is the pointer of a queue"""
    ra, rb = dict(a), dict(b)
    out = []
    addr = r.inputs["csr_addr"]
    for n, t in r.outputs.items():
        x, y = r.subst(t, ra), r.subst(t, rb)
        same = x == y
        if n == "csr_rdata":
            same = z3.Implies(z3.Not(z3.And(addr == R.E_RXFIFO, a["u_rxf.cnt"] == 0)), same)
            stopped = z3.And(a["run"] == 0, z3.Or(addr == R.E_PC, addr == R.E_YCNT))        # where the last program ended, and how many bits it had
            same = z3.And(z3.Implies(z3.Not(stopped), same), z3.Extract(15, 8, x) == z3.Extract(15, 8, y))
            same = z3.Or(same, z3.And(addr == R.E_RXFIFO, a["u_rxf.cnt"] == 0))
        if n == "rx_head":
            same = z3.Or(same, a["u_rxf.cnt"] == 0)
        if n in ("pc_o", "lane_stay", "lane_late"):
            same = z3.Implies(a["run"] == 1, same)
        if n in ("tx_crc_bit", "rx_crc_bit"):
            same = z3.Implies(r.subst(r.outputs[n[:-3] + "v"], ra) == 1, same)
        out.append((n, same))
    return out


def two(r):
    return {n: z3.BitVec("a:" + n, v.size()) for n, v in r.state.items()}, {n: z3.BitVec("b:" + n, v.size()) for n, v in r.state.items()}


def stay(what, kind):
    """2., for one register or output"""
    r = load()
    a, b = two(r)
    half, op = z3.BitVec("half", 1), z3.Extract(15, 13, r.inputs["instr"])
    is_in = z3.If(op == 3, z3.BitVecVal(1, 1), z3.BitVecVal(0, 1))
    known = [c for _, c in alike(a, b, half)] + sound(a) + sound(b) + [r.inputs["rst"] == 0]
    known += [z3.Implies(z3.And(a["phase"] == 1, a["run"] == 1), half == is_in)]        # nobody writes over an instruction that is half done
    if kind == "next":
        na, nb = [{n: r.subst(t, s) for n, t in r.next.items()} for s in (a, b)]
        claim = dict(alike(na, nb, z3.If(a["phase"] == 1, half, is_in)))[what]
        if what.startswith("u_"):
            claim = z3.And(claim, *sound(na), *sound(nb))
    else:
        claim = dict(outputs(r, a, b))[what]
    valid(claim, known)
    return 0


def clock(r, s, inputs):
    """One clock from the state s, names -> terms"""
    given = {"rst": 0, "csr_we": 0, "csr_re": 0, "csr_addr": 0, "csr_wdata": 0, "g_start": 0, "g_stop": 0, "rx_take": 0, "tx_clear": 0, "tx_put": 0, **inputs}
    given = {n: v for n, v in given.items() if n in r.inputs}               # (the feeder of the second combined chip is off)
    return {n: z3.simplify(r.subst(t, {**s, **given})) for n, t in r.next.items()}


def after_wash(r, leave=None, begin=None):
    """The state after wash.py, begun in any state (or in `begin`), with anything on the wires. `leave`: the step that is left out"""
    k = 0
    program = list(wash.EMPTY.words)
    steps = []
    for name, part in (("before", wash.BEFORE), ("after", wash.AFTER)):
        steps += [(name, a + i, w) for a, ws in part for i, w in enumerate(ws)]
    if isinstance(leave, int):
        program[leave] = 0xC070                                         # a nop
    s = dict(begin or r.state)

    def one(**inputs):
        nonlocal s, k
        k += 1
        pc = z3.simplify(s["pc"])
        run = z3.simplify(s["run"])
        if z3.is_bv_value(run) and run.as_long() == 0 or not z3.is_bv_value(pc):
            i = z3.BitVec(f"i{k}", 16)                                  # stopped or still the old program: any instruction
        else:
            i = program[pc.as_long()] if pc.as_long() < len(program) else z3.BitVec(f"i{k}", 16)
        wires = lanes(r, s, k)
        if begin:                                                       # a run with numbers only: wires at the level that lane 0 is not waiting for, a random instruction where the program has none
            i = i if isinstance(i, int) else random.Random(k).getrandbits(16)
            wires = z3.simplify(z3.substitute(wires, (z3.BitVec(f"w{k}", 4), z3.BitVecVal(15 * (s["cfg_lane"].as_long() >> 2 & 1), 4))))
        early = lanes(r, s, f"h{k}")
        if begin:
            early = wires
        s = clock(r, s, {"lane_in": wires, "lane_in_h": early, "instr": i, **inputs})

    def write(part):
        for name, a, w in steps:
            if name == part and leave != (name, a):
                one(csr_we=1, csr_addr=a, csr_wdata=w)
    if leave != "stop":
        one(g_stop=1)
    write("before")
    if leave != "program":
        one(g_start=1)
        for _ in range(wash.CLOCKS):
            one()
    write("after")
    if leave != "queue":
        for _ in range(7):
            one(csr_re=1, csr_addr=R.E_RXFIFO)
    return s


def lanes(r, s, k):
    """The wires can do what they like, but an input source of 14 is a 0"""
    free = z3.BitVec(f"w{k}", 4)
    bits = [z3.If(s[f"cfg_in{i}"] == 14, z3.BitVecVal(0, 1), z3.Extract(i, i, free)) for i in range(4)]
    return z3.simplify(z3.Concat(*bits[::-1]))


def fresh(r):
    s = clock(r, dict(r.state), {"rst": 1, "lane_in": r.inputs["lane_in"], "instr": r.inputs["instr"]})
    return s


def washed(leave=None, begin=None):
    """1. lane_d follows the wires in every clock, whatever happened, so one clock with the same wires makes it the same"""
    r = load()
    a, b = after_wash(r, leave, begin and begin(r)), fresh(r)
    bad = [n for n, c in alike(a, b, z3.BitVec("half", 1)) if n != "lane_d" and not proved(c, agree(r.state))]
    bad += [] if all(proved(c, agree(r.state)) for c in sound(a)) else ["a queue"]
    if bad:
        raise Counterexample("not as after a reset: " + ", ".join(bad))
    return 0


def proved(c, known=()):
    c = z3.simplify(c)
    if z3.is_true(c):
        return True
    s = z3.SolverFor("QF_BV")
    s.add(z3.Not(c), *known)
    return s.check() == z3.unsat


def rests():
    """3. A stopped engine without a write keeps what it has, whatever is on its wires and in its store"""
    r = load()
    nxt = {n: r.subst(t, {"rst": 0, "csr_we": 0, "g_start": 0, "g_stop": 0, "csr_re": 0, **{n: 0 for n in ("rx_take", "tx_clear", "tx_put") if n in r.inputs}}) for n, t in r.next.items()}
    for n in nxt:
        if n not in ("lane_d", "div_cnt", "frac_acc"):                  # follows the wires; and what every start sets
            valid(nxt[n] == r.state[n], [r.state["run"] == 0] + ([r.state["halt_s"] == 1] if "halt_s" in r.state else []))      # halt_s: one clock after the stop
    return 0


def needed(leave):
    """There is a state, drawn at random, that the washing doesn't repair without this step"""
    for k in range(8):
        rng = random.Random(k)
        draw = lambda r: {**{n: z3.BitVecVal(rng.getrandbits(v.size()), v.size()) for n, v in r.state.items()},
                          **{q + ".cnt": z3.BitVecVal(7 if k % 2 == 0 else rng.randrange(8), 3) for q in ("u_txf", "u_rxf")}}
        try:
            washed(leave, draw)
        except Counterexample:
            return 0
    raise Counterexample("the washing is as good without it")


def jobs():
    r = load()
    a, b = two(r)
    out = [("washed, from every state", washed, ()), ("a stopped engine rests", rests, ())]
    out += [(f"alike stays alike: {n}", stay, (n, "next")) for n, _ in alike(a, b, z3.BitVecVal(0, 1))]
    out += [(f"alike looks alike: {n}", stay, (n, "seen")) for n in r.outputs]
    # Not among them: the stop, which only keeps the old program from running through the new words; `ld x 0` (11), as the loop has left a 0 there; and CODE before
    # the program, without which it takes longer
    steps = ["program", "queue"] + [i for i in range(len(wash.EMPTY.words)) if i != 11 and (i != 14 or "sum_bad" in r.state)]
    steps += [("before", a + i) for a, w in wash.BEFORE for i in range(len(w)) if a + i != R.E_CODE] + [("after", a + i) for a, w in wash.AFTER for i in range(len(w))]
    return out + [(f"control: without {x}", needed, (x,)) for x in steps]


if __name__ == "__main__":
    load()
    sys.exit(not run_jobs(jobs()))
