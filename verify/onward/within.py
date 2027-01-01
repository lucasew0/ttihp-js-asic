"""Proof: a running byte-engine starts an instruction at least every few clocks, with the bus it really has.

onward.py asks one clock at a time and is handed a grant and an answer on every clock. On such a bus an engine that waits
for an answer it never asked for looks alive. Here the engine is closed with the arbiter of project.v: the host comes first,
and an answer comes two clocks after a read was granted, and only then. Four steps:
0. arbiter: these rules are what the wiring and the registers of project.v do.
1. host: after the host port has asked it doesn't ask again for APART clocks, whatever arrives at its pins. So it can delay the
   engine, not starve it.
2. kept: which states the engine and its bus can be in (`usual`), true after a reset and kept by every clock and by a restart.
3. within: from every such state, with run up, no halt and no WAITEV whose event is missing, an instruction is carried out
   within BOUND clocks, whatever the host does and whatever the instruction is. BOUND is the smallest number that is true."""

import os

import z3

from lib.prove import Counterexample, valid
from lib.rtl import Rtl

SRC = os.environ.get("VERIFY_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")
S_FETCH, S_FWAIT, S_EXEC, S_MEM, S_MWAIT, S_WAITEV = range(6)
BOUND, APART = 9, 14
# What no step depends on is forgotten after every clock: it may be anything. That proves more, and quicker.
DATA = ("pc", "bus_addr", "bus_wdata", "ld_rd", "fz", "fc", "fn", *(f"r_{k}_" for k in range(1, 8)))


def load(src=None):
    return Rtl([os.path.join(src or SRC, "braavos_byte_engine.v")], "braavos_byte_engine")


class Loop:
    """The engine, and the two registers with which project.v remembers that a read of its own is on its way."""

    def __init__(self, r):
        self.r = r
        self.now = dict(r.state, asked1=z3.BitVec("asked1", 1), asked2=z3.BitVec("asked2", 1))
        self.start = {n: z3.BitVec(f"start:{n}", v.size()) for n, v in self.now.items()}

    def step(self, s, k, **fixed):
        """(the state a clock later, the events on this clock, whether the host asked)"""
        i = {n: z3.BitVec(f"{n}@{k}", v.size()) for n, v in self.r.inputs.items()}
        host = z3.BitVec(f"host@{k}", 1)
        i["bus_gnt"] = s["bus_req"] & ~host                         # project.v: host wins
        i["bus_rvalid"] = s["asked2"]                               # bus_rvalid & rd_by_be2
        i.update({n: z3.BitVecVal(v, self.r.inputs[n].size()) for n, v in fixed.items()})
        sub = [(self.r.inputs[n], i[n]) for n in i] + [(self.r.state[n], s[n]) for n in self.r.state]
        after = {n: z3.simplify(z3.substitute(t, *sub)) for n, t in self.r.next.items()}
        after.update(asked1=i["bus_gnt"] & ~s["bus_we"], asked2=s["asked1"])
        after.update({n: z3.BitVec(f"{n}@{k + 1}", after[n].size()) for n in DATA})
        return after, i["events"], host


def usual(s):
    st, coming = s["state"], s["asked1"] ^ s["asked2"]
    waits = z3.Or(st == S_FWAIT, st == S_MWAIT)
    none = z3.And(s["asked1"] == 0, s["asked2"] == 0)
    return z3.And(z3.ULE(st, S_WAITEV), s["asked1"] & s["asked2"] == 0, z3.Implies(waits, coming == 1),
                  z3.Implies(z3.Not(waits), z3.Or(none, st == S_FETCH)),            # an answer from before a restart may still come,
                  z3.Implies(z3.And(st == S_FETCH, s["bus_req"] == 1), s["asked1"] == 0),       # but before one could be taken for it
                  z3.Implies(st == S_MEM, s["bus_req"] == 1),
                  z3.Implies(s["bus_req"] == 1, z3.Or(st == S_MEM, st == S_FETCH)),
                  z3.Implies(z3.And(st == S_FETCH, s["bus_req"] == 1), s["bus_we"] == 0))


def arbiter(src=None):
    """The rules that `Loop` closes the engine with, read off the top level with every block taken out."""
    from prove import top
    r = top.load(src or SRC, top.BLOCKS + top.MEMORIES)
    i, o, s, n = r.inputs, r.outputs, r.state, r.next
    asked1, asked2 = (lambda x: x["rd1"] & x["rd_by_be1"]), (lambda x: x["rd2"] & x["rd_by_be2"])
    grant = i["u_be.bus_req"] & ~i["u_host.bus_req"]
    valid(z3.And(o["u_be.bus_gnt"] == grant, o["u_be.bus_rvalid"] == asked2(s)))
    valid(z3.And(asked1(n) == grant & ~i["u_be.bus_we"], asked2(n) == asked1(s)), [s["rst"] == 0])
    valid(z3.And(asked1(n) == 0, asked2(n) == 0), [s["rst"] == 1])
    valid(o["u_be.rst"] == 1, [s["rst"] == 1])


def host(src=None, apart=APART):
    """After a request of the host port the next one is at least `apart` clocks away. Nothing is assumed about its state."""
    r = Rtl([os.path.join(src or SRC, "braavos_host_spi.v")], "braavos_host_spi")
    data = ("sr_in", "sr_out", "hi_byte", "addr", "rbuf", "cur", "bus_addr", "bus_wdata", "bus_spec")
    s, asks = dict(r.state), []
    for k in range(apart):
        pins = [(c, z3.BitVec(f"{n}@{k}", c.size())) for n, c in r.inputs.items()]
        s = {n: z3.simplify(z3.substitute(t, *pins, *[(r.state[n], s[n]) for n in r.state])) for n, t in r.next.items()}
        s.update({n: z3.BitVec(f"{n}@{k + 1}", s[n].size()) for n in data})
        asks.append(s["bus_req"] == 1)
    valid(z3.Not(z3.Or(asks[1:])), [asks[0]])


def kept(r):
    loop = Loop(r)
    fresh = loop.step(loop.start, 0, rst=1)[0]
    valid(usual(dict(fresh, asked1=z3.BitVecVal(0, 1), asked2=z3.BitVecVal(0, 1))))            # the reset pin: nothing is on its way
    for rst in (0, 1):                                                                  # a restart by G_CTRL leaves a read on its way
        valid(usual(loop.step(loop.start, 0, rst=rst)[0]), [usual(loop.start)])


def within(r, bound=BOUND, apart=APART):
    """Counted from any clock on: how long until an instruction is carried out (S_EXEC is entered and left)."""
    loop = Loop(r)
    s, ran, easy, asked = loop.start, [], [usual(loop.start)], []
    for k in range(bound):
        easy.append(s["hlt"] == 0 if "hlt" in s else s["halted"] == 0)
        after, events, asks = loop.step(s, k, rst=0, run=1)
        ran.append(z3.And(s["state"] == S_EXEC, after["state"] != S_EXEC))
        easy.append(z3.Or(s["state"] != S_WAITEV, events & z3.Extract(7, 0, s["ir"]) != 0))
        easy += [asks & a == 0 for a in asked[len(asked) - min(len(asked), apart - 1):]]
        asked.append(asks)
        s = after
    valid(z3.Or(ran), easy)


def holds(what, *args, **kw):
    try:
        what(*args, **kw)
        return True
    except Counterexample:
        return False
