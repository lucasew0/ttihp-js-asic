"""Does a bit-engine program keep a protocol's timing, whatever the data, the other end and the host do?

`Program` holds a program and its settings. `times(first, then)` walks through everything it can do, tick by tick, with the
very model that `prove/` shows equal to the Verilog, and returns every time that can pass between two edges of its own lanes.
Where the model meets something from outside (a bit of the message, a pin, an empty queue) the walk takes both ways.

A time comes with what stretched it: "" (the program alone), "host" (a queue was empty or full), "other" (the program waited for
a pin), or both. So "host" times are what a host that is too slow does to the wire.

An event is "l0+" (rise), "l0-" (fall) or "l0*" (either)."""

import math
import os
import sys
from collections import namedtuple
from dataclasses import fields

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (os.path.join(HERE, ".."), os.path.join(HERE, "../../sw")) if p not in sys.path]
from braavos import regs as R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from model import engine as M  # noqa: E402

CLOCK = 1e3 / 60                                                # ns
NAMES = [f.name for f in fields(M.State)]
At = namedtuple("At", NAMES)
HOST, OTHER, RESYNC = 1, 2, 4
Time = namedtuple("Time", "lo hi late")                         # ns, ns, what stretched it


class TooBig(Exception):
    pass


class Program:
    def __init__(self, text, div, shift=0, code=0, lanecfg=0, sscfg=0, start=15, reads=None, reflex=()):
        """`div` in clocks. `reads`: lanes that listen to a pin this engine does not drive. `reflex`: slots in use."""
        self.text, self.prog, self.div = text, assemble(text), round(div * 256) / 256
        self.lines = {}
        self.cfg = M.Config(start=self.prog.start, wrap_top=self.prog.wrap, wrap_bot=self.prog.wrap_target, div_int=2, shift=shift, code=code,
                            lane=lanecfg, ss=sscfg)
        self.start, self.reflex = start, set(reflex)
        self.reads = set(reads or ())
        self.ops = [(w >> 13, w) for w in self.prog.words] + [(M.NOP, 0xE000)] * (64 - len(self.prog.words))
        words = [w for w in self.prog.words]
        cond = lambda n: any(w >> 13 == M.JMP and w >> 8 & 15 == n for w in words)  # noqa: E731
        self.sees_coll, self.sees_err, self.sees_hit = cond(5), cond(8), cond(4) or any(
            w >> 13 == M.OUT and w >> 4 & 3 == 3 or w >> 13 == M.WAIT and w & 15 == 4 for w in words)
        self.counts_rx = any(w >> 13 == M.LD and w >> 10 & 3 == 2 for w in words)
        self.stuffs_tx = bool(code & 0x100) or any(w >> 13 == M.CTL and w >> 4 & 15 == 5 for w in words)
        self.stuffs_rx = bool(code & 0x200) or any(w >> 13 == M.CTL and w >> 4 & 15 == 5 for w in words)
        self.half_ticks = bool(sscfg & 8)
        assert not code & 0x800, "clock recovery from edges is not covered"
        assert div >= 2, "with one clock a tick there is no time between two of them for a wait"

    # -- one step of the model ---------------------------------------------------------------------
    def tidy(self, s, code):
        """Forget what the program cannot notice, so that fewer situations are different."""
        s.tsr = s.rsr = s.irq = s.lin_d = s.frac = 0
        s.div = 1
        if not self.sees_coll:
            s.collision = 0
        if not self.sees_err:
            s.error = 0
        if not self.sees_hit:
            s.hit, s.hit_value = 0, 1
        if not self.counts_rx:
            s.rx_cnt = 0
        if not self.stuffs_tx:
            s.tx_run = s.tx_last = s.tx_gap = s.tx_wait = s.tx_seen = s.tx_timed = 0
        if not self.stuffs_rx:
            s.rx_run = s.rx_last = s.rx_gap = s.rx_wait = s.rx_seen = s.rx_timed = 0
        return tuple(getattr(s, n) for n in NAMES), code

    def run(self, at, ticking, bit=0, wires=0, before=0, empty=0, full=0, bell=None, hit=None, coll=None, err=None, x=None):
        state, code = at
        s = M.State(*state)
        s.div, s.lin_d = 1 if ticking else 2, before
        s.tsr = 0xFFFF * bit
        if bell is not None:
            s.doorbell = bell
        inv = sum((self.cfg.lane >> (4 * i + 2) & 1) << i for i in range(4))
        cfg = self.cfg
        cfg.code = code
        e = M.Engine(True, cfg, s)
        old = s.pc
        e.step(self.ops[s.pc][1], wires ^ inv, M.Fifos(0xFFFF * bit, empty, full))
        if hit is not None:
            s.hit, s.hit_value = 1, hit
        if coll is not None:
            s.collision = coll
        if err is not None:
            s.error = err
        if x is not None:
            setattr(s, "y" if self.ops[old][1] >> 12 & 1 else "x", x)
        return self.tidy(s, cfg.code)

    def level(self, s, lane):
        """What the lane reads: its own level where only this engine drives it, else unknown."""
        c = self.cfg.lane >> 4 * lane & 15
        waits = self.ops[s.pc][0] == M.WAIT                     # it may still see the level from before the last change
        if lane in self.reads or not c & 9 or waits or self.div < 6:
            return (0, 1)
        own = s.lanes >> lane & 1
        if c & 1:
            return (0,) if not own else (0, 1)                  # open drain: someone else may hold it low
        return ((own ^ c >> 1 & 1),)

    def moves(self, at, ticking):
        """Every (next situation, what was late) that one clock can bring."""
        s = At(*at[0])
        op, w = self.ops[s.pc]
        run = self.run
        if not s.run or s.delay:
            return [(run(at, ticking), 0)]
        put = lambda lane, v: v << lane  # noqa: E731
        if op == M.WAIT:
            src, lane, pol = w & 15, w >> 4 & 3, w >> 7 & 1
            again = RESYNC if w >> 6 & 1 else 0
            if src == 0:
                out = []
                for v in self.level(s, lane):
                    done = v == pol
                    out.append((run(at, ticking, wires=put(lane, v), before=put(lane, v)), again if done else OTHER))
                return out
            if src == 1:
                return [(run(at, ticking, wires=put(lane, pol), before=put(lane, 1 - pol)), again), (run(at, ticking), OTHER)]
            if src == 2:
                if s.tx_cnt:
                    return [(run(at, ticking), 0 if pol else HOST)]
                return [(run(at, ticking, empty=v), HOST if v == pol else 0) for v in (0, 1)]
            if src == 3:
                return [(run(at, ticking, bell=v), 0 if v == pol else HOST) for v in (0, 1)]
            return [(run(at, ticking), 0 if s.hit == pol else OTHER)]
        if not ticking:
            return []
        if op == M.JMP:
            c, lane = w >> 8 & 15, w >> 6 & 3
            if c == 3:
                return [(run(at, 1, wires=put(lane, v)), 0) for v in self.level(s, lane)]
            if c == 6 and not s.tx_cnt:
                return [(run(at, 1, empty=v), 0) for v in (0, 1)]
            if c == 7:
                return [(run(at, 1, full=v), 0) for v in (0, 1)]
            if c == 10:
                return [(run(at, 1, bell=v), 0) for v in (0, 1)]
            return [(run(at, 1, empty=0), 0)]
        if op == M.OUT and w >> 4 & 3 == 0:
            if s.half:
                return [(run(at, 1), 0)]
            out = [(run(at, 1, bit=v), 0) for v in (0, 1)]
            if self.cfg.shift >> 10 & 1 and not s.tx_cnt:
                out.append((run(at, 1, empty=1), HOST))
            return out
        if op == M.IN:
            lane = w >> 6 & 3
            ways = [dict(wires=put(lane, v)) for v in (0, 1)]
            if self.reflex and not s.hit and self.sees_hit:
                ways += [dict(a, hit=v) for a in ways for v in (0, 1)]
            if self.sees_err:
                ways += [dict(a, err=1) for a in ways]          # a full queue
            return [(run(at, 1, **a), 0) for a in ways]
        if op == M.LD and w >> 10 & 3 == 1:
            return [(run(at, 1, x=v), 0) for v in range(256)]
        if op == M.CTL and w >> 4 & 15 in (0, 1):
            # a push that does not block loses its word and raises the error flag
            return [(run(at, 1, empty=v, full=v), HOST if v and w & 1 else 0) for v in (0, 1)]
        return [(run(at, 1), 0)]

    def tick(self, at):
        """One tick, and the waits that end before the next: [(situation, what was late)]"""
        out, todo, seen = {}, [(n, late, 0) for n, late in self.moves(at, True)], set()
        while todo:
            n, late, deep = todo.pop()
            if (n, late, deep) in seen:
                continue
            seen.add((n, late, deep))
            s = At(*n[0])
            if s.run and not s.delay and self.ops[s.pc][0] == M.WAIT and deep < min(3, int(self.div) - 1):
                for m, more in self.moves(n, False):
                    if m == n:                                  # it did not end: it goes on at the next tick
                        out[(n, late | more)] = 1
                    else:
                        todo.append((m, late | more, deep + 1))
            else:
                out[(n, late)] = 1
        return list(out)

    # -- the walk ----------------------------------------------------------------------------------
    def first(self):
        s = M.State(lanes=self.start)
        e = M.Engine(True, self.cfg, s)
        e.start()
        return self.tidy(s, self.cfg.code)

    def times(self, first, then, upto, limit=400000):
        """{(ticks, what was late): the way there} for all times between `first` and the next `then` or `first`.
        Times over `upto` ns are all given as one tick more than that."""
        top = math.ceil(upto / CLOCK / self.div) + 1
        begin = (self.first(), None, 0)
        self.came, todo, found = {begin: None}, [begin], {}
        steps = {}
        while todo:
            here = todo.pop()
            at, age, tag = here
            if at not in steps:
                steps[at] = self.tick(at)
            for n, late in steps[at]:
                a, g = age, tag
                old, new = At(*at[0]).lanes, At(*n[0]).lanes
                if a is not None:
                    a = min(a + 1, top)
                if a is not None and happens(then, old, new):
                    # what was late in this very tick came after the edge
                    found.setdefault((a, g), here)
                    a = None
                if a is not None:
                    g = (g | late) & 3 | min(3, (g >> 2) + (late >> 2)) << 2
                if happens(first, old, new):
                    a, g = 0, late
                if a is None:
                    g = 0
                nxt = (n, a, g)
                if nxt not in self.came:
                    self.came[nxt] = here
                    todo.append(nxt)
                    if len(self.came) > limit:
                        raise TooBig(f"more than {limit} situations")
        self.situations = len(self.came)
        self.top = top
        return found

    def ns(self, ticks, tag):
        """The shortest and longest that so many ticks can take, on the chip's clock."""
        n = tag >> 2                                            # restarts of the tick on the way, 3 means 3 or more
        restart = int(self.div) >> self.half_ticks
        lo = math.floor((ticks - n) * self.div + n * restart if n < 3 else ticks * restart) * CLOCK
        hi = math.inf if ticks >= self.top else math.ceil((ticks + (n if n < 3 else ticks)) * self.div) * CLOCK
        return Time(lo, hi, " and ".join(n for v, n in ((HOST, "host"), (OTHER, "other")) if tag & v))

    def way(self, here):
        """The program lines on the way to a finding."""
        out = []
        while here is not None:
            out.append(At(*here[0][0]).pc)
            here = self.came[here]
        return out[::-1]


def happens(event, old, new):
    lane, how = int(event[1]), event[2]
    a, b = old >> lane & 1, new >> lane & 1
    return a != b and (how == "*" or b == (how == "+"))


def check(p, first, then, allowed, **kw):
    """`allowed`: ranges in ns, an upper end may be inf. Returns (verdict, all times, the bad ones).
    "kept", "host": broken only when the host is late, "other": only when a wait stretches it, "broken"."""
    ends = [x for r in allowed for x in r if x < math.inf]
    found = p.times(first, then, max(ends) * 1.01, **kw)
    times = {k: p.ns(*k) for k in found}
    bad = {k: t for k, t in times.items() if not any(lo <= t.lo and t.hi <= hi for lo, hi in allowed)}
    if not bad:
        return ("kept" if times else "no such edge"), times, bad
    kinds = {k[1] & 3 for k in bad}
    return ("broken" if 0 in kinds else "other" if kinds & {2, 3} else "host"), times, bad
