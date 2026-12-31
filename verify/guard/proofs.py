"""python guard/proofs.py. For every program and every message, from every state of the chip:

  fence     nothing that the byte-engine does writes a word of the memory in the lowest `low` or the highest `high`, or a bit-engine's program when these are shut; only the host moves the fence
  watchdog  switched on, the byte-engine stays switched on, and after at most 131,072 clocks (2.2 ms) it has given a sign of life or starts again at word 0
  old       with the new registers as they are after a reset, the chip does what the chip that we have does, on every clock and every pin
  model     the Verilog of the top level is guard.py

Controls: each promise fails when its condition is left out."""

import os
import sys

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
import prove.top as top  # noqa: E402
from guard import Guard  # noqa: E402
from lib.prove import Counterexample, run_jobs, valid  # noqa: E402
from lib.sym import Sym  # noqa: E402
from prove.top import MEMORIES, load  # noqa: E402

SRC, OLD = os.environ["VERIFY_SRC"], os.path.join(HERE, "../../src")
NEW = dict(low=0, high=0, bank_shut=0, dog=0, dog_sleep=0, lost=None, barked=0, refused=0, even=0, even_high=0)  # after a reset (lost comes and goes unseen)
RUNS = 131_072


def model(lo, hi):
    r = load(SRC, top.BLOCKS + MEMORIES)

    class Here(Guard):
        asleep, woken = Sym(r.inputs["u_be.asleep"]), Sym(r.inputs["u_be.woken"])
    top.C.Glue = Here
    top.REGS.update({n: n for n in NEW})
    return top.glue(SRC, lo, hi)


def resets():
    r = load(SRC, MEMORIES)
    valid(z3.And([r.subst(r.next[n], {"rst": 1}) == (v or 0) for n, v in NEW.items()]))
    return 0


class Now:
    """What goes over the bus in this clock"""

    def __init__(self, r):
        s = r.state
        self.host, self.byte = s["u_host.bus_req"] == 1, z3.And(s["u_host.bus_req"] == 0, s["u_be.bus_req"] == 1)
        self.we = z3.If(self.host, s["u_host.bus_we"], s["u_be.bus_we"]) == 1
        self.addr = z3.If(self.host, s["u_host.bus_addr"], s["u_be.bus_addr"])
        self.csr = z3.And(z3.Or(self.host, self.byte), z3.Extract(15, 14, self.addr) == 2)

    def at(self, reg):
        return z3.And(self.csr, z3.Extract(7, 0, self.addr) == reg)


def sound(s):
    """No bit of the two registers has turned over"""
    ones = lambda x: z3.simplify(sum((z3.ZeroExt(3, z3.Extract(k, k, x)) for k in range(x.size())), z3.BitVecVal(0, 4))) & 1
    return z3.And(ones(z3.Concat(s["dog_sleep"], s["dog"], s["bank_shut"], s["low"], s["even"])) == 0, ones(z3.Concat(s["high"], s["even_high"])) == 0)


def stays_sound():
    """Whatever host and program write, the parities fit; and when one bit turns over they don't"""
    r = load(SRC, MEMORIES)
    s, n = r.state, r.next
    valid(sound(n), [sound(s)])
    valid(sound({x: z3.BitVecVal(0, s[x].size()) for x in s}))
    for x in ("low", "high", "bank_shut", "dog", "dog_sleep", "even", "even_high"):
        for b in range(s[x].size()):
            valid(z3.Not(sound({**{k: s[k] for k in NEW}, x: s[x] ^ (1 << b)})), [sound(s)])
    return 0


def open_when_hurt():
    """With a bit turned over the byte-engine is as free as without a fence, and nothing starts it again"""
    r = load(SRC, MEMORIES)
    s, n, now = r.state, r.next, Now(r)
    hurt = [s["rst"] == 0, z3.Not(sound(s))]
    valid(z3.Implies(z3.And(now.byte, now.we, z3.Extract(15, 14, now.addr) == 0), n["sram_wen"] == 1), hurt)
    valid(n["barked"] == 0, hurt + [s["barked"] == 0])
    return 0


def fence(less=0, stores=True):
    r = load(SRC, MEMORIES)
    s, n, now = r.state, r.next, Now(r)
    known = [z3.Not(now.host), s["rst"] == 0, sound(s)]
    writes = n["sram_wen"] == 1                                     # what the memory will be told in the next clock; outputs: what it is told then
    wide = lambda x: z3.ZeroExt(3, x)
    valid(z3.Implies(writes, z3.And(z3.UGE(n["sram_addr"], s["low"]), z3.ULT(wide(n["sram_addr"]) + wide(s["high"]), 512 - less))), known)
    valid(z3.And(r.outputs["sram.A_WEN"] == s["sram_wen"], r.outputs["sram.A_ADDR"] == s["sram_addr"]))
    for k in range(4):
        valid(r.outputs[f"g_store_{k}_.u_store.we"] == 0, known + [s["bank_shut"] == 1] * stores)
    for x in ("low", "high", "bank_shut", "dog", "dog_sleep"):    # the byte-engine can't move it
        valid(n[x] == s[x], known)
    return 0


def watchdog(quiet=True):
    """`left` clocks are left to it. Every clock takes one away, whatever the program does, as long as it gives no sign of life and is not started again"""
    r = load(SRC, MEMORIES)
    s, n, now = r.state, r.next, Now(r)
    left = lambda at: z3.If(at["lost"] == 1, z3.BitVecVal(0, 18), z3.BitVecVal(65536, 18)) + z3.ZeroExt(2, ~at["timer"])
    on = [s["rst"] == 0, sound(s), s["dog"] == 1, s["be_run"] == 1]
    host_acts = z3.And(now.host, now.we, z3.Or(now.at(0x80), now.at(0xB6)))
    valid(n["be_run"] == 1, on + [z3.Not(host_acts)])               # nothing but the host switches it off, a HALT neither
    asleep = s["u_be.state"] == 5
    woken = z3.And(asleep, n["u_be.state"] != 5)
    alive = z3.Or(z3.And(asleep, s["dog_sleep"] == 0), woken, z3.And(now.at(0xB6), now.we))
    again = n["be_rst_req"] == 1
    valid(z3.Or(alive, again, left(n) == left(s) - 1, z3.ULT(left(n), left(s))), on)
    valid(z3.Implies(z3.And(left(s) == 0, z3.Not(alive)), again), on)
    valid(z3.ULT(left(s), RUNS))
    # and starting again means word 0, with everything else in the byte-engine as after a reset
    fresh = z3.And(n["u_be.pc"] == 0, n["u_be.state"] == 0, n["u_be.hlt"] == 0, n["u_be.bus_req"] == 0)
    valid(fresh, [s["be_rst_req"] == 1] * quiet)
    return 0


def same(assume=True):
    """The whole chip, new and old, in any state that they share. The host never writes to 0xB6 and 0xB7"""
    a, b = load(OLD, MEMORIES), load(SRC, MEMORIES)
    now = Now(b)
    known = [b.state[n] == v for n, v in NEW.items() if v is not None] * assume + [
        z3.Not(z3.And(now.host, now.we, z3.Or(now.at(0xB6), now.at(0xB7))))]
    assert set(b.next) - set(a.next) == set(NEW) and set(a.outputs) == set(b.outputs) and not set(a.next) - set(b.next)
    for n in sorted(a.next):
        valid(a.next[n] == b.next[n], known)
    for n in a.outputs:
        valid(a.outputs[n] == b.outputs[n], known)
    for n, v in NEW.items():
        if v is not None and assume:
            valid(b.next[n] == v, known + [b.state["rst"] == 0])
    return 0


def control(proof, *a, **k):
    try:
        proof(*a, **k)
    except Counterexample as x:
        if "never hold" not in str(x):
            return 0
        raise
    raise Counterexample("it holds without its condition")


def jobs():
    return [(f"model, registers {lo:#x} to {hi:#x}", model, (lo, hi)) for lo, hi in ((0, 0x7F), (0x80, 0x8F), (0x90, 0xAF), (0xB0, 0xB7), (0xB8, 0xFF))] + [
        ("reset", resets, ()), ("the parity bits", stays_sound, ()), ("a bit of the fence turns over", open_when_hurt, ()), ("fence", fence, ()), ("watchdog", watchdog, ()), ("old programs", same, ()),
        ("control: one word less", control, (fence, 1)), ("control: programs of the bit-engines not shut", control, (fence, 0, False)),
        ("control: not started again", control, (watchdog, False)), ("control: the new registers in use", control, (same, False))]


if __name__ == "__main__":
    load(OLD, MEMORIES), load(SRC, MEMORIES), load(SRC, top.BLOCKS + MEMORIES)
    sys.exit(not run_jobs(jobs()))
