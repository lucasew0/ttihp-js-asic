"""ANY CABLE with a needle in one of its two chips"""

import copy
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../cable")]

import flip  # noqa: E402
import link as L  # noqa: E402
from lib.board import R  # noqa: E402
from nurse import SETTINGS  # noqa: E402
from lib.sim import Sim  # noqa: E402


class Link(L.Link):
    def make(self):
        s = Sim(flip.files([os.path.join(L.HERE, "cable.v")], "cable_top", "dut.a."), flip.TOP)
        s.put = 0
        return s


class Bench:
    """Two chips that talk, and any number of trials from there"""
    def __init__(self, seed=0, **k):
        r = random.Random(f"bruise{seed}")
        order = r.sample(range(4), 4)
        self.link = Link((0, 1, 2, 3), [order.index(i) for i in range(4)], **k)
        self.talk = L.Talk(self.link, seed)
        self.talk.go(400_000)
        assert self.talk.right()[0] and min(self.talk.right()[1]) > 20, self.talk.right()
        self.begin = self.link.sim.snapshot(), self.link.n
        self.keep = copy.deepcopy({k: v for k, v in self.talk.__dict__.items() if k != "link"})

    def again(self):
        self.link.sim.restore(self.begin[0])
        self.link.n = self.begin[1]
        self.talk.__dict__.update(copy.deepcopy(self.keep))

    def trial(self, spot, bit, late, nurse=None, clocks=600_000, last=120_000, longer=1_500_000):
        """(what became of it, how many mistakes, clocks until the last of them). Whoever is not well after `clocks` gets the `longer` time"""
        self.again()
        link, talk = self.link, self.talk
        talk.go(late)
        flip.prick(link.sim, spot, bit, lambda: link.clocks(1))
        t0 = link.n
        n = {k: len(v) for k, v in talk.got.items()}
        seen = {k: [] for k in n}                               # when each word came
        for until in (clocks, longer):
            while link.n < t0 + until:
                talk.step()
                if nurse:
                    nurse(link.a)
                for k in n:
                    seen[k] += [link.n - t0] * (len(talk.got[k]) - n[k] - len(seen[k]))
            out = self.judge(n, seen, until, last)
            if out[0] in ("right", "healed"):
                break
        return out

    def judge(self, n, seen, clocks, last):
        talk, breaks = self.talk, []
        for k, other in (("a", "b"), ("b", "a")):
            sent, before = talk.sent[other], n[k] - 1
            for w, t in zip(talk.got[k][n[k]:], seen[k]):
                if sent[before + 1:before + 2] == [w]:
                    before += 1
                    continue
                breaks.append(t)
                near = [i for i, x in enumerate(sent) if x == w]
                before = min(near, key=lambda i: abs(i - before)) if near else before + 1
        alive = all(sum(t > clocks - last for t in v) >= 6 for v in seen.values())
        end = max(breaks, default=0)
        return "dead" if not alive else "right" if not breaks else "wrong" if end > clocks - last else "healed", len(breaks), end


def fixed(role=0, change=()):
    """Everything in this chip that never changes while ANY CABLE runs"""
    ram, bits, names, size = L.image(role, change=change)
    first = names["main"]
    out = {i: w for i, w in enumerate(ram) if i == 0 or i >= first}
    out |= {names[n]: ram[names[n]] for n in ("MINE", "THEIRS", "ROLE")}
    shift = R.shift_cfg(tx_bits=16, rx_bits=16, tx_lsb=False, rx_lsb=False, autopull=True, autopush=True)
    for e in range(4):
        out[names["WIRES"] + 8 * e + 7] = 0x8000 + 0x20 * e
        out |= {R.BANK_BASE + 32 * e + i: w for i, w in enumerate(bits)}
        out |= {R.eng(e, a): {R.E_WRAP: 63, R.E_SHIFT: shift, R.E_LANEIN0: R.lane_in(R.uio(e))}.get(a, 0) for a in SETTINGS}
    out |= {R.glob(R.G_PINSEL) + p: R.pinsel(p, 0) if p < 4 else 0 for p in range(14)}
    out |= {0x8090 + i: w for i, w in enumerate((15, 0x1021, 0, 0xFFFF, 0))}
    return out


PATIENCE, NEW = L.image(0)[2]["WIRES"] + 1, L.image(0)[2]["NEW"]


def look(end):
    """Four questions: is every speed one of those that the program knows, is every wire's patience a sensible number, is what it thinks of the
    other end something that it can think, and does the byte-engine move? It can begin anew at any time, because
    all that it has to remember is in the SRAM."""
    for e in range(4):
        if end.read(R.eng(e, R.E_DIV_INT)) not in (1, 2, 4, 8, 16, 32):
            end.write(R.eng(e, R.E_DIV_INT), L.SLOWEST)
        if end.read(PATIENCE + 8 * e) > 255:
            end.write(PATIENCE + 8 * e, 1)
    if end.read(NEW) > 256:
        end.write(NEW, 256)
    if len({end.read(R.glob(R.BE_STAT)) for _ in range(4)}) == 1:
        end.write(R.glob(R.G_CTRL), 0x500)
