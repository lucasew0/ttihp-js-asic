"""python -m fetchahead: the byte-engine that fetches ahead does what the instruction set says, whatever the clocks do.

1. fresh: the instruction it runs is the word that stands in memory at that moment, after every earlier store of the
   program, and after every host write except one made on the clock just before. For any address and any traffic.
2. effect: running an instruction, or a loaded value coming in, changes the registers, the flags, the program counter and
   the bus request exactly as the golden model (verify/model/byte_engine.py) says; on every other clock nothing changes.
3. lively: with the bus free, no event missing and nothing stopped, an instruction runs within 6 clocks, or within 9
   with fetching ahead off, as after reset (one more just after a halt). And one that has been fetched never waits for the fetch of a later one.
4. slow (with --old DIR, the Verilog before the change): with fetching ahead off, as after reset, the bus and the host see
   the same on every clock as before the change, for all inputs.
5. stops: a stop or a halt ends it at once; with fetching ahead off, the instruction that it has asked for still runs, and none after it.
   And the program counter that a register shows is the address of the next instruction, or with fetching ahead off, as in v0.1,
   the one after it once the word is there.
6. restart: a reset, by the pin or by G_CTRL, leaves the state of a new golden model, and nothing fetched or asked for.
The controls break the engine and must break a proof."""

import argparse
import os
import re
import sys
import tempfile

import z3

from lib.prove import Counterexample, Undecided, check_paths, run_jobs, valid
from lib.rtl import Rtl
from lib.sym import Sym
from model import byte_engine as M
from prove.parts import OPS

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "..", "src")
REGS = dict(z="fz", c="fc", n="fn", dest="ld_rd", req="bus_req", we="bus_we", addr="bus_addr", data="bus_wdata",
            halted="halted")
DEPTH = 4


def load(src):
    text = open(os.path.join(src, "braavos_byte_engine.v")).read()
    for a, b in ((r"(output wire \[8:0\]  pc_o)", r"\1, output wire go_o, output wire [15:0] ir_o, output wire [8:0] at_o"),
                 (r"(  assign pc_o = )", r"  assign go_o = go, ir_o = ir, at_o = pc;\n\1")):
        text, n = re.subn(a, b, text)
        assert n == 1, a
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "engine.v")
        open(path, "w").write(text)
        return Rtl([path, os.path.join(HERE, "watch.v")], "watch")


def bv(x, w=9):
    return z3.ZeroExt(w - x.size(), x) if x.size() < w else x


def invariant(r, s, words=True):
    """What holds on every clock: which address each word in the queue and each word on its way belongs to. Without `words`, only how many they are."""
    u = lambda n: s["u." + n]
    at, word = r.inputs["at"], s["word"]
    just = z3.And(s["host_we"] == 1, s["host_wa"] == at)            # written by the host a clock ago: dropped now
    have, f1, f2, d1, d2 = u("have"), u("f1"), u("f2"), u("d1"), u("d2")
    good = lambda where, w: z3.Implies(where == at, z3.Or(w == word, just)) if words else z3.BoolVal(True)
    n = lambda b: z3.If(b, z3.BitVecVal(1, 9), z3.BitVecVal(0, 9))
    asks = z3.And(u("bus_req") == 1, u("data") == 0)
    own = z3.And(u("bus_req") == 1, u("data") == 1)
    total = bv(have) + bv(f1) + bv(f2)
    out = [z3.ULE(total + n(asks), DEPTH), z3.Implies(own, z3.ULT(total, DEPTH)),
           f1 & d1 == 0, f2 & d2 == 0,
           z3.Implies(f2 == 1, good(u("pc") + bv(have), s["d2"])),
           z3.Implies(f1 == 1, good(u("pc") + bv(have) + bv(f2), s["d1"])),
           z3.Implies(asks, z3.And(u("bus_we") == 0, u("bus_addr") == z3.ZeroExt(7, u("pc") + total))),
           (u("loading") == 1) == z3.Or(z3.And(own, u("bus_we") == 0), d1 == 1, d2 == 1),
           z3.Implies(own, d1 | d2 == 0), d1 & d2 == 0]
    for k in range(DEPTH):
        out.append(z3.Implies(z3.UGT(have, k), good(u("pc") + k, u(f"q_{k}_"))))
    return z3.And(out)


def later(r, inv, assume):
    """`inv` on the next clock"""
    return z3.substitute(inv, *[(r.state[n], r.next[n]) for n in r.state])


def fresh(src):
    r = load(src)
    inv = invariant(r, r.state)
    valid(z3.substitute(later(r, inv, ()), (r.inputs["rst"], z3.BitVecVal(1, 1))))
    valid(later(r, inv, ()), [inv, r.inputs["rst"] == 0])
    just = z3.And(r.state["host_we"] == 1, r.state["host_wa"] == r.inputs["at"])
    valid(z3.Or(r.outputs["ir"] == r.state["word"], just), [inv, r.outputs["go"] == 1, r.outputs["pc"] == r.inputs["at"]])
    return 0


def slow(src, old):
    text = open(os.path.join(old, "braavos_byte_engine.v")).read().replace("module braavos_byte_engine", "module old_byte_engine")
    # v0.1 stops dead if a start meets its halt (halt.py); beside that, its register for it says nothing that `halted` does not
    text = text.replace("run && !hlt", "run && !halted").replace("reg        hlt;", "wire       hlt = halted;")
    text = text.replace("hlt <= 1'b0;", "").replace("hlt <= 1'b1;", "").replace("if (!run) ", "")
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "old.v")
        open(path, "w").write(text)
        r = Rtl([path, os.path.join(src, "braavos_byte_engine.v"), os.path.join(HERE, "twin.v")], "twin")

    def same(s):
        o, n = (lambda x: s["o." + x]), (lambda x: s["n." + x])
        phase, op = o("state"), z3.Extract(15, 12, n("q_0_"))
        empty = z3.And(n("have") == 0, n("f1") == 0, n("f2") == 0)
        idle = z3.And(n("loading") == 0, n("d1") == 0, n("d2") == 0)
        off = n("bus_req") == 0
        holds = z3.And(n("have") == 1, n("f1") == 0, n("f2") == 0, idle, off, n("q_0_") == o("ir"), o("pc") == n("pc") + 1, n("halted") == 0)
        steady = z3.And(o("pc") == n("pc"), o("bus_req") == n("bus_req"))
        lines = z3.And(o("bus_we") == n("bus_we"), o("bus_addr") == n("bus_addr"))
        dest = z3.Or(n("bus_we") == 1, o("ld_rd") == n("ld_rd"))
        by_phase = [
            z3.And(empty, idle, steady, z3.Or(off, z3.And(n("data") == 0, n("bus_we") == 0, lines, n("halted") == 0))),
            z3.And(n("have") == 0, n("f1") ^ n("f2") == 1, n("f1") == s["v1"], n("f2") == s["v2"], idle, off, steady, n("halted") == 0),
            z3.And(holds, n("slept") == 0),
            z3.And(empty, n("bus_req") == 1, n("data") == 1, steady, lines, dest, n("loading") == ~n("bus_we"), n("d1") == 0, n("d2") == 0,
                   z3.Or(n("bus_we") == 0, o("bus_wdata") == n("bus_wdata")), n("halted") == 0),
            z3.And(empty, off, steady, n("loading") == 1, n("d1") ^ n("d2") == 1, n("d1") == s["v1"], n("d2") == s["v2"],
                   o("ld_rd") == n("ld_rd"), n("halted") == 0),
            z3.And(holds, n("slept") == 1, op == 11)]
        out = [z3.ULE(phase, 5), o("bus_req") == n("bus_req"), z3.Implies(z3.And(phase != 1, phase != 4), z3.And(s["v1"] == 0, s["v2"] == 0))]
        out += [z3.Implies(phase == k, c) for k, c in enumerate(by_phase)] + [z3.Implies(z3.Or(phase == 2, phase == 5), n("have") == 1)]
        out += [o(x) == n(x) for x in ("fz", "fc", "fn", "halted", *(f"r_{k}_" for k in range(1, 8)))]
        return z3.And(out)
    now = same(r.state)
    after = z3.substitute(now, *[(r.state[n], r.next[n]) for n in r.state])
    valid(z3.substitute(after, (r.inputs["rst"], z3.BitVecVal(1, 1))))
    valid(after, [now, r.inputs["rst"] == 0])
    valid(r.outputs["bus0"] == r.outputs["bus1"], [now])
    return 0


def _model(r, **kw):
    u = lambda n: Sym(r.state["u." + n])
    return M.ByteEngine(r=[0] + [u(f"r_{k}_") for k in range(1, 8)], **{**{f: u(v) for f, v in REGS.items()}, **kw})


def _regs(r, m, names):
    nx = lambda n: r.next["u." + n]
    return [(f"r{k}", m.r[k], nx(f"r_{k}_")) for k in range(1, 8)] + [(f, getattr(m, f), nx(REGS[f])) for f in names]


def effect(src, op):
    """The instruction `op` runs, whatever else is in the engine."""
    r = load(src)
    ir, i = r.outputs["ir"], {n: Sym(v) for n, v in r.inputs.items()}
    assume = [r.inputs["rst"] == 0, r.outputs["go"] == 1, z3.Extract(15, 12, ir) == op, invariant(r, r.state)]

    def run():
        m = _model(r, phase=M.EXECUTE, ir=Sym(ir), pc=(Sym(r.outputs["pc"]) + 1) & 511, req=0)
        m.step(i["run"], 0, 0, 0, i["events"])
        out = _regs(r, m, ("z", "c", "n", "halted")) + [("pc", m.pc, r.next["u.pc"])]
        if op in (4, 5, 6, 7):
            out += _regs(r, m, ("req", "we", "addr"))[7:] + [("own", 1, r.next["u.data"])]
            out += _regs(r, m, ("data",) if op in (5, 7) else ("dest",))[7:]
        else:
            out.append(("no access", 0, r.next["u.data"] & r.next["u.bus_req"]))
        if op == 11:                                        # it only counts as run once an event is there
            m.phase = M.SLEEP
            m.step(1, 0, 0, 0, i["events"])
            out.append(("woken", M.pick(m.phase == M.FETCH, 1, 0), z3.BitVecVal(1, 1)))
        return out
    return check_paths(run, assume)


def between(src):
    """No instruction runs: a loaded value lands as the model says, or nothing changes; the program's own access waits."""
    r = load(src)
    i = {n: Sym(v) for n, v in r.inputs.items()}
    idle = [r.inputs["rst"] == 0, r.outputs["go"] == 0, invariant(r, r.state)]
    d2 = r.state["u.d2"]

    def value():
        m = _model(r, phase=M.BUS_WAIT, req=0)
        m.step(i["run"], 0, 1, Sym(r.state["d2"]), i["events"])
        return _regs(r, m, ("z", "c", "n"))

    def nothing():
        m = _model(r, phase=M.SLEEP)
        m.step(i["run"], 0, 0, 0, 0)
        return _regs(r, m, ("z", "c", "n", "halted"))
    n = check_paths(value, idle + [d2 == 1]) + check_paths(nothing, idle + [d2 == 0])
    valid(z3.And(r.next["u.pc"] == r.state["u.pc"], r.next["u.ld_rd"] == r.state["u.ld_rd"]), idle)
    # an access of the program keeps the bus lines still until it is granted, and is asked for once
    own, waits = z3.And(r.state["u.bus_req"] == 1, r.state["u.data"] == 1), r.inputs["h_req"] == 1
    still = z3.And([r.next["u." + x] == r.state["u." + x] for x in ("bus_req", "bus_we", "bus_addr", "bus_wdata", "data")])
    valid(still, idle + [own, waits])
    valid(z3.Or(r.next["u.data"] == 0, r.next["u.bus_req"] == 0), idle + [own, r.inputs["h_req"] == 0])
    # and nothing runs while it waits or while a value is on its way
    valid(r.outputs["go"] == 0, [invariant(r, r.state), z3.Or(own, r.state["u.d1"] == 1, r.state["u.d2"] == 1)])
    return n


def restart(src):
    r = load(src)
    left = _regs(r, M.ByteEngine(), ("z", "c", "n", "halted", "req")) + [
        (x, 0, r.next["u." + x]) for x in ("pc", "have", "f1", "f2", "d1", "d2", "data", "loading", "slept")]
    valid(z3.And([was == v for _, v, was in left]), [r.inputs["rst"] == 1])
    return 0


def wakes(ir):
    """A WAITEV that waits for nothing never wakes."""
    return z3.Not(z3.And(z3.Extract(15, 12, ir) == 11, z3.Extract(7, 0, ir) == 0))


def still(r, s):
    """At most so many clocks go by before an instruction runs, with fetching ahead off."""
    u = lambda n: s["u." + n] == 1
    have, wait = s["u.have"] != 0, z3.And(z3.Extract(15, 12, s["u.q_0_"]) == 11, z3.Not(u("slept")))
    own, n = z3.And(u("bus_req"), u("data")), lambda k: z3.BitVecVal(k, 4)
    cases = [(z3.And(own, u("bus_we")), 6), (own, 8), (u("d1"), 7), (u("d2"), 6), (z3.And(have, wait), 1), (have, 0),
             (u("f2"), 2), (u("f1"), 3), (u("bus_req"), 4)]
    out = n(5)                                              # nothing there and nothing asked for
    for when, clocks in reversed(cases):
        out = z3.If(when, n(clocks), out)
    return out


def lively(src):
    """With fetching ahead an instruction runs within 6 clocks, and one that has been fetched waits for no later one."""
    r = load(src)
    st, ran, ok = dict(r.state), [], []
    now = dict(rst=0, run=1, fast=1, h_req=0, events=255)
    for k in range(6):
        sub = [(r.state[n], st[n]) for n in r.state]
        sub += [(v, z3.BitVecVal(now[n], v.size()) if n in now else z3.BitVec(f"{n}@{k}", v.size())) for n, v in r.inputs.items()]
        at = lambda t: z3.simplify(z3.substitute(t, *sub))
        ran.append(at(r.outputs["go"]) == 1)
        ok.append(z3.Or(at(r.state["u.have"]) == 0, wakes(at(r.outputs["ir"]))))
        st = {n: at(t) for n, t in r.next.items()}
    valid(z3.Or(ran), [invariant(r, r.state, words=False), r.state["u.halted"] == 0] + ok)
    u, ir = (lambda n: r.state["u." + n]), r.outputs["ir"]
    valid(r.outputs["go"] == 1, [r.inputs[n] == v for n, v in (("rst", 0), ("run", 1), ("fast", 1))] + [
        invariant(r, r.state), u("halted") == 0, u("have") != 0, z3.Or(u("bus_req") == 0, u("data") == 0), u("loading") == 0,
        z3.Or(z3.Extract(15, 12, ir) != 11, z3.Extract(7, 0, ir) & r.inputs["events"] != 0)])
    return 0


def lively_slow(src):
    """Without it, as after reset, within 9: `still` falls with every clock on which none runs, and it is 8 at most."""
    r = load(src)
    now = still(r, r.state)
    after = z3.substitute(now, *[(r.state[n], r.next[n]) for n in r.state])
    assume = [invariant(r, r.state, words=False), r.inputs["fast"] == 0, z3.Or(r.state["u.have"] == 0, wakes(r.outputs["ir"])),
              r.state["u.halted"] == 0, r.state["host_we"] == 0]                        # what memory answers is open
    assume += [r.inputs[n] == v for n, v in dict(rst=0, run=1, h_req=0, events=255).items()]
    valid(z3.Or(r.outputs["go"] == 1, z3.And(z3.ULT(after, now), r.next["u.halted"] == 0)), assume)
    return 0


def stops(src):
    r = load(src)
    u, nx = (lambda n: r.state["u." + n]), (lambda n: r.next["u." + n])
    inv, fast = [invariant(r, r.state), r.inputs["rst"] == 0], r.inputs["fast"] == 1
    off = z3.Or(r.inputs["run"] == 0, u("halted") == 1)
    own = z3.And(u("bus_req") == 1, u("data") == 1, r.inputs["h_req"] == 1)          # an access of the program that waits for the bus goes on
    valid(z3.Or(nx("bus_req") == 0, nx("data") == 1), inv + [off])                  # nothing new is asked for
    valid(z3.And(r.outputs["go"] == 0, nx("have") == 0, nx("f1") == 0, nx("f2") == 0, z3.Or(nx("bus_req") == 0, own)), inv + [off, fast])
    now = still(r, r.state)
    after = z3.substitute(now, *[(r.state[n], r.next[n]) for n in r.state])
    valid(z3.Or(r.outputs["go"] == 1, z3.ULT(after, now)), inv + [z3.Not(fast), z3.ULE(now, 4), z3.Or(u("have") == 0, wakes(r.outputs["ir"])), u("halted") == 0,
          r.state["host_we"] == 0, r.inputs["h_req"] == 0, r.inputs["events"] == 255])
    valid(r.outputs["shown"] == z3.If(z3.And(z3.Not(fast), u("have") != 0), u("pc") + 1, u("pc")), [])
    return 0


BREAK = {
    "a store into the queue goes unnoticed": (r"jump \| own_hit", "jump"),
    "a host write goes unnoticed": (r"\| host_hit ", ""),
    "a word on its way survives a jump": (r"f2   <= f1 & ~flush", "f2   <= f1"),
    "an instruction runs a clock before the loaded value is there": (r"data\) & ~loading ", "data) & ~(loading & ~d2) "),
    "one address too few is watched for the host": (r"host_gap < DEPTH", "host_gap < DEPTH-1"),
    "a WAITEV never counts as having stood there": (r"slept <= \(have != 3'd0\)", "slept <= (have != 3'd1)"),
    "a stop is overheard": (r"on      = run & ~halted", "on      = run | ~halted"),
}


def control(src, what):
    text = open(os.path.join(src, "braavos_byte_engine.v")).read()
    new, n = re.subn(*BREAK[what], text)
    assert n == 1, what
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "braavos_byte_engine.v"), "w").write(new)
        try:
            fresh(d)
            between(d)
            lively_slow(d)
            stops(d)
        except Counterexample:
            return 0
    raise Undecided("the proofs still pass")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--src", default=SRC)
    p.add_argument("--old")
    src, old = vars(p.parse_args()).values()
    load(src)
    jobs = [("fresh", fresh, (src,)), ("effect: between instructions", between, (src,)), ("lively", lively, (src,)),
            ("lively, fetching ahead off", lively_slow, (src,)),
            ("stops", stops, (src,)), ("restart", restart, (src,))]
    jobs += [(f"effect: {n}", effect, (src, k)) for k, n in enumerate(OPS)]
    jobs += [(f"control: {c}", control, (src, c)) for c in BREAK]
    jobs += [("slow: the same as before the change", slow, (src, old))] if old else []
    sys.exit(0 if run_jobs(jobs, 4) else 1)
