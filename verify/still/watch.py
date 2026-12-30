"""Does the world outside the chip stand still while the host talks?

A bench has two hands: one moves the wires, the other is the host on SPI. If the first one rests while the second one works, the chip's clock goes on and the
wire's does not. Then the device seems to be slow for a moment, or a change of a pin is seen by nobody. A plugin for pytest looks for both in every bench:

  PYTHONPATH=. python -m pytest -p still.watch DIRECTORY          the list is at the end; STILL=file appends it there

  blind    a pin of the chip changed while the host talked, and the bench has nothing that looks at every clock
  frozen   a wire of the device moved shortly before and shortly after the host talked, but never meanwhile

Not looked at: benches with a hook in `every_clock`, a recorder or a `clock` of their own. They can keep the world going while the host talks, and the
watcher believes that they do. A pulse that comes and goes within one step of the transfer isn't seen either, and HOST changes no bench that sets `half`.

Neither is a mistake by itself: who reads in a pause of the device that he chose himself is right. It is a list of places to look at.

HOST=23 makes the host slower (clocks for half a period of SCK, 5 as a rule). A test that then fails hangs on how long the host takes."""

import os
import sys
from collections import Counter

from lib import board as lib_board
from lib.sim import Sim

Board = lib_board.Board
NEAR = 1500                                                     # clocks
found, texts, benches = Counter(), {}, Counter()
at_work = {}                                                    # id(sim) -> Board
transfer, setter, init = Board.transfer, Sim.__setattr__, Board.__init__


def place():
    """Who made the host talk: the first line outside of the bench's library"""
    f = sys._getframe(2)
    while f:
        name = f.f_code.co_filename
        if "/verify/" in name and "/lib/" not in name and not name.endswith("still/watch.py"):
            return f"{name.split('/verify/')[1]}:{f.f_lineno}"
        f = f.f_back
    return "?"


def outside(b):
    return b.sim.uio_in, b.ui


def pins(b):
    s = b.sim
    return s.uio_out & s.uio_oe, s.uio_oe, s.uo_out & 0x3F


def looks(b):
    """Does this bench see every clock, also while the host talks?"""
    return bool(b.every_clock or b.watch) or type(b).clock is not Board.clock


def watched_transfer(self, data):
    v = vars(self)
    benches[type(self).__module__ + "." + type(self).__name__] += 1
    if looks(self) or "uio_out" not in self.sim._get:
        return transfer(self, data)
    who, before, seen, start = place(), pins(self), outside(self), self.n
    moved = v.get("_moved")                                     # the last time that the device moved a wire
    if v.get("_wait") and moved is not None and moved > v["_wait"][1]:
        settle(self)
    clock, changed = self.clock, []

    def step(n=1):
        clock(n)
        if pins(self) != before:
            changed.append(1)

    v["clock"] = step
    try:
        return transfer(self, data)
    finally:
        del v["clock"]
        if changed:
            found["blind", who] += 1
        if outside(self) == seen and moved is not None and start - moved < NEAR:
            v["_wait"] = who, self.n


def settle(b):
    who, end = b._wait
    if 0 <= b._moved - end < NEAR:
        found["frozen", who] += 1
    b._wait = None


def watched_setter(self, n, v):
    if n in ("uio_in", "ui_in"):
        b = at_work.get(id(self))
        if b is not None and b.sim is self:
            now = getattr(self, n)
            if (now ^ v) & (0xFF if n == "uio_in" else 0x1F):
                b._moved = b.n
                if vars(b).get("_wait"):
                    settle(b)
    setter(self, n, v)


def watched_init(self, *a, **k):
    if "HOST" in os.environ:
        k.setdefault("half", int(os.environ["HOST"]))
    init(self, *a, **k)
    vars(self).pop("_moved", None)
    at_work[id(self.sim)] = self


def install():
    Board.transfer, Sim.__setattr__, Board.__init__ = watched_transfer, watched_setter, watched_init


def pytest_sessionfinish(session):
    lines = [f"{kind:7} {n:7} {who}" for (kind, who), n in sorted(found.items())]
    text = "\n".join([f"=== {' '.join(session.config.args)}: {sum(benches.values())} times the host talked, {dict(benches)}", *lines]) + "\n"
    if os.environ.get("STILL"):
        with open(os.environ["STILL"], "a") as f:
            f.write(text)
    print("\n" + text)


install()
