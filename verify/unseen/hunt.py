"""Pairs of situations that no test has seen together: which are impossible, and how does one get to the others?

`seen(files)` reads what the tests passed through. `impossible(pairs)` proves pairs away: it assumes that none of them ever
happens and drops those that can then happen a clock later, until nothing drops out; what is left never happens, however
long the chip runs. `reach(pairs, clocks)` searches for the shortest way to the rest: settings, a program, wires and
register traffic from a reset on, which can be played on the Verilog."""

import os
import sys

import numpy as np
import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

from lib import pins  # noqa: E402

try:
    from unseen.situations import NAMES, PORTS
except ImportError:
    from situations import NAMES, PORTS

N = len(NAMES)
SETTINGS = ("cfg_", "rf_")


def text(pair):
    """A pair is two literals; literal k is situation k, literal N + k is its opposite."""
    return " + ".join(NAMES[k] if k < N else f"not {NAMES[k - N]}" for k in sorted(set(pair)))


def seen(files):
    """What a simulation noted in files: one hexadecimal number per combination"""
    return together(int(line, 16) for f in files for line in open(f) if "x" not in line and "z" not in line)


def together(rows):
    """2N x 2N: were these two ever true together?"""
    bits = np.array([[v >> k & 1 for k in range(N)] for v in set(rows)], dtype=np.float32).reshape(-1, N)
    both = np.concatenate([bits, 1 - bits], axis=1)
    return both.T @ both > 0


def unseen(matrix):
    return [(a, b) for a in range(2 * N) for b in range(a, 2 * N) if not matrix[a, b] and b != a + N]


class Engine:
    """The bit-engine's Verilog with its two queues, one clock as z3 terms"""

    def __init__(self, src):
        r = self.r = pins.engine(src, cut=["braavos_fifo"])                 # half-clock pins switched off, as the golden model has it
        self.watched = z3.Concat(*(r.outputs[f"a{k}"] for k in reversed(range(PORTS))))
        self.state = dict(r.state, **{n: z3.BitVec("q:" + n, w) for n, w in (("tl", 3), ("rl", 3), ("q0", 16), ("q1", 16), ("q2", 16), ("q3", 16))})
        s = self.state
        tl, rl, q = s["tl"], s["rl"], [s[f"q{k}"] for k in range(4)]
        bit = lambda c: z3.If(c, z3.BitVecVal(1, 1), z3.BitVecVal(0, 1))  # noqa: E731
        i = r.inputs
        self.queues = [(i["u_txf.empty"], bit(tl == 0)), (i["u_txf.full"], bit(tl == 4)), (i["u_txf.level"], tl), (i["u_txf.rdata"], q[0]),
                       (i["u_rxf.empty"], bit(rl == 0)), (i["u_rxf.full"], bit(rl == 4)), (i["u_rxf.level"], rl)]
        o = {n: z3.substitute(t, *self.queues) for n, t in r.outputs.items() if n.startswith("u_")}
        push, pop = (z3.And(o["u_txf.push"] == 1, tl != 4), z3.And(o["u_txf.pop"] == 1, tl != 0))
        rpush, rpop = (z3.And(o["u_rxf.push"] == 1, rl != 4), z3.And(o["u_rxf.pop"] == 1, rl != 0))
        one = z3.BitVecVal(1, 3)
        after = z3.If(pop, tl - one, tl)
        nxt = {n: z3.substitute(t, *self.queues) for n, t in r.next.items()}
        zero = z3.BitVecVal(0, 3)
        nxt["tl"] = z3.If(o["u_txf.clear"] == 1, zero, z3.If(push, after + one, after))
        nxt["rl"] = z3.If(o["u_rxf.clear"] == 1, zero, rl + z3.ZeroExt(2, bit(rpush)) - z3.ZeroExt(2, bit(rpop)))
        for k in range(4):
            stay = z3.If(pop, q[k + 1] if k < 3 else q[k], q[k])
            nxt[f"q{k}"] = z3.If(z3.And(push, after == k), o["u_txf.wdata"], stay)
        self.next = nxt
        self.shows = z3.substitute(self.watched, *self.queues)
        self.free = [n for n in i if not n.startswith("u_") and n != "rst"]
        self.live = [i["rst"] == 0, z3.ULE(tl, 4), z3.ULE(rl, 4), self.one_bus(i)]

    @staticmethod
    def one_bus(i):
        """The chip has one bus to the engines: a clock reads or writes. Left out: the feeder's hand on the queues, and pins on
        half clocks, which the golden model does not have (verify/half looks at them)."""
        return z3.And(z3.Not(z3.And(i["csr_we"] == 1, i["csr_re"] == 1)), i["rx_take"] == 0, i["tx_clear"] == 0, i["tx_put"] == 0,
                      z3.Implies(z3.And(i["csr_we"] == 1, i["csr_addr"] == 4), z3.Extract(15, 8, i["csr_wdata"]) == 0))

    def literal(self, shows, k):
        return z3.Extract(k % N, k % N, shows) == (1 if k < N else 0)

    def at(self, k):
        """(replacement of state and inputs by constants of clock k)"""
        return ([(c, z3.BitVec(f"{n}@{k}", c.size())) for n, c in self.state.items()]
                + [(self.r.inputs[n], z3.BitVec(f"{n}@{k}", self.r.inputs[n].size())) for n in self.free] + [(self.r.inputs["rst"], z3.BitVecVal(0, 1))])

    def start(self):
        """After a reset and any settings: what the settings' registers hold is free, all else is as the reset leaves it."""
        out = [self.state["tl"] == 0, self.state["rl"] == 0]
        for n, t in self.r.next.items():
            if not n.startswith(SETTINGS) and n != "lane_d":          # the levels seen a clock ago follow the wires
                out.append(self.state[n] == z3.simplify(self.r.subst(t, {"rst": 1})))
        return out


def impossible(e, pairs, say=lambda *a: None):
    s = z3.SolverFor("QF_BV")
    now = {p: z3.Not(z3.And(e.literal(e.shows, p[0]), e.literal(e.shows, p[1]))) for p in pairs}
    # one clock later, with new inputs
    later_in = [(e.r.inputs[n], z3.BitVec("later:" + n, e.r.inputs[n].size())) for n in e.free]
    shows = z3.BitVec("later:shows", e.shows.size())
    s.add(*e.live, e.one_bus({n: c for (_, c), n in zip(later_in, e.free)}))
    s.add(shows == z3.substitute(z3.substitute(e.shows, *later_in, (e.r.inputs["rst"], z3.BitVecVal(0, 1))), *((e.state[n], t) for n, t in e.next.items())))
    # right after the reset
    left = set(pairs)

    def drop(solver, view):
        n = 0
        while left:
            flags = {p: z3.Bool(f"keep{p}") for p in left}
            solver.push()
            if solver is s:
                solver.add(*(now[p] for p in left))
            solver.add(z3.Or([z3.And(e.literal(view, a), e.literal(view, b)) for a, b in left]))
            if solver.check() == z3.unsat:
                solver.pop()
                return n
            v = solver.model().eval(view, model_completion=True).as_long()
            solver.pop()
            true = lambda k: bool(v >> k % N & 1) == (k < N)  # noqa: E731
            gone = {p for p in left if true(p[0]) and true(p[1])}
            left.difference_update(gone)
            n += 1
            del flags
        return n
    first = z3.SolverFor("QF_BV")
    first.add(*e.live, *[c for c in e.start()])
    say("at reset:", drop(first, e.shows), "rounds,", len(left), "left")
    say("a clock later:", drop(s, shows), "rounds,", len(left), "proved impossible")
    return left


def reach(e, pairs, clocks, say=lambda *a: None, seed=0):
    """{pair: (clock, values)}: values holds every input and the starting state by name"""
    s, left, found = z3.SolverFor("QF_BV"), set(pairs), {}
    s.set("random_seed", seed)
    s.add(*(z3.substitute(c, *e.at(0)) for c in e.start()))
    pcs = []
    for k in range(clocks):
        here = e.at(k)
        shows = z3.BitVec(f"shows@{k}", e.shows.size())
        s.add(shows == z3.substitute(e.shows, *here), z3.substitute(e.one_bus(e.r.inputs), *here))
        name = lambda n: z3.BitVec(f"{n}@{k}", (e.state.get(n) if n in e.state else e.r.inputs[n]).size())  # noqa: E731
        for pc, instr in pcs:
            s.add(z3.Implies(pc == z3.Extract(4, 0, name("pc")), instr == name("instr")))
        pcs.append((z3.Extract(4, 0, name("pc")), name("instr")))
        todo = sorted(left)                         # a few at a time: one long list keeps the solver busy for minutes
        while todo:
            some = todo[:200]
            s.push()
            s.add(z3.Or([z3.And(e.literal(shows, a), e.literal(shows, b)) for a, b in some]))
            if s.check() != z3.sat:
                s.pop()
                del todo[:200]
                continue
            m = s.model()
            s.pop()
            v = m.eval(shows, model_completion=True).as_long()
            true = lambda j: bool(v >> j % N & 1) == (j < N)  # noqa: E731
            gone = [p for p in left if true(p[0]) and true(p[1])]
            values = {d.name(): m[d].as_long() for d in m.decls() if "@" in d.name()}
            for p in gone:
                found[p] = (k, values)
            left.difference_update(gone)
            todo = [p for p in todo if p in left]
        say(f"clock {k}: {len(found)} reached, {len(left)} left")
        nxt = e.at(k + 1)[:len(e.state)]
        s.add(*(new == z3.substitute(e.next[n], *here) for n, (_, new) in zip(e.state, nxt)))
    return found, left
