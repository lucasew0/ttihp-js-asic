"""A receive program against an opponent who draws the line.

The opponent picks every bit and moves every edge as it likes, up to `jitter` away from where a perfect sender would put it,
and may stretch or shrink every cell by `drift`. The search visits every state that program and line can reach together, so a
frame may be of any length. The program loses when it reads a bit that was not sent, skips one, or raises ERROR.

After Vaandrager and de Groot's and Brown and Pike's proofs of the biphase mark protocol; here the receiver is a program for the chip.

The engine is model/engine.py, which `python -m prove` shows to be the Verilog. Time on the line is counted in 1/grid clocks.
"""

import dataclasses
import os
import sys
from collections import deque

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]
from lib.board import R  # noqa: E402
from model.engine import Config, Engine, Fifos, State  # noqa: E402

FIELDS = [f.name for f in dataclasses.fields(State)]
IDLE = "idle"


class Uart:
    """8N1, the next byte at once or any time later."""
    idle, first, first_read = 1, 0, ()

    @staticmethod
    def begin():
        return ("bit", 0)

    @staticmethod
    def cells(level, src):
        """Choices at the end of a cell: (level, state of the sender, bit that the program must read or None)."""
        k = src[1]
        if k < 8:
            return [(b, ("bit", k + 1), b) for b in (0, 1)]
        if k == 8:
            return [(1, ("bit", 9), None)]
        return IDLE


class Manchester:
    """IEEE 802.3. The first rise is the middle of a 1 that the program skips."""
    idle, first, first_read = 0, 1, ()

    @staticmethod
    def begin():
        return ("start",)

    @staticmethod
    def cells(level, src):
        if src[0] == "start":
            return [(1 - b, ("middle", b), b) for b in (0, 1)]
        return [(src[1], ("start",), None)]


class Nrzi:
    """USB: a 0 changes the level, a 0 is stuffed after six 1s. The program reads the first K, which has no level before it, as a 1."""
    idle, first, first_read = 1, 0, (1,)

    @staticmethod
    def begin():
        return ("sync",)

    @staticmethod
    def cells(level, src):
        if src[0] == "sync":                    # after the first edge comes a 0
            return [(1 - level, ("ones", 0), 0)]
        ones = src[1]
        if ones == 6:
            return [(1 - level, ("ones", 0), None)]
        return [(1 - level, ("ones", 0), 0), (level, ("ones", ones + 1), 1)]


class Game:
    def __init__(self, line, prog, config, cell, grid, jitter, drift=0, forget=True):
        """`cell`, `jitter`, `drift` in 1/`grid` clocks. `config`: register -> value.
        `forget`: the count of bits in the word is dropped too. It only says when a full word goes to the FIFO, and leaves an eighth
        of the states or less."""
        self.line, self.prog, self.cell, self.jitter, self.drift = line, list(prog) + [0] * 64, cell, jitter, drift
        self.grid, self.forget = grid, forget
        assert cell - 2 * jitter - drift >= grid, "two edges could fall into one clock"
        self.first_read = line.first_read
        self.cfg = Config()
        e = Engine(True, self.cfg)
        for r, v in config.items():
            e.write(r, v, 0)
        e.start()
        e.s.lin_d = line.idle                                   # the line has been idle for a while
        self.memo = {}
        self.start = (self.freeze(e.s), line.idle, IDLE, -jitter - grid, ())

    @staticmethod
    def freeze(s):
        return tuple(getattr(s, f) for f in FIELDS)

    def engine(self, frozen, level):
        """One clock: (next state, bit read or None, whether ERROR rose). What was read leaves the shift register at once."""
        key = frozen, level
        if key not in self.memo:
            e = Engine(True, self.cfg, State(**dict(zip(FIELDS, frozen))))
            before = e.s.rx_cnt
            e.step(self.prog[e.s.pc], level, Fifos(0, 1, 0))
            read = None
            if e.s.rx_cnt != before:
                read = int(e.s.rsr != 0)
                e.s.rsr = 0
                if self.forget:
                    e.s.rx_cnt = 0
            self.memo[key] = self.freeze(e.s), read, e.s.error
        return self.memo[key]

    def land(self, level, src, due, sent):
        """The line moves on to a cell. The opponent settles what the cell after it will be: [(level, next cell, due, bit sent)]"""
        nxt = self.line.cells(level, src)
        return [(level, c, due + d, sent) for c in (nxt if isinstance(nxt, list) else [nxt]) for d in range(-self.drift, self.drift + 1)]

    def moves(self, level, nxt, due):
        """What the line may do in this clock, which is the time from -grid (not included) to 0 on the scale of `due`."""
        J, G, out = self.jitter, self.grid, []
        if nxt == IDLE:
            # an edge in this clock belongs to a perfect edge at most J away, and not before the last frame's end
            for perfect in range(max(due, 1 - G - J), J + 1):
                out += self.land(self.line.first, self.line.begin(), perfect + self.cell, None)
            return out + [(level, IDLE, max(due, -J - G), None)]
        lv, src, sent = nxt
        if lv == level:                                         # no edge to move
            return self.land(lv, src, due + self.cell, sent) if due <= 0 else [(level, nxt, due, None)]
        if due - J <= 0:
            out += self.land(lv, src, due + self.cell, sent)
        if due + J > 0:
            out.append((level, nxt, due, None))
        return out

    def step(self, state):
        """[(next state, what went wrong or None)]"""
        frozen, level, cell, due, queue = state
        out = []
        for lv, nxt, d, sent in self.moves(level, cell, due):
            after, read, error = self.engine(frozen, lv)
            q, wrong = queue, None
            if cell == IDLE and nxt != IDLE:
                q += self.first_read
            if sent is not None:
                q += (sent,)
            if read is not None:
                if not q:
                    wrong = f"read a {read} that nobody sent"
                elif q[0] != read:
                    wrong = f"read a {read} for a {q[0]}"
                q = q[1:]
            if error:
                wrong = wrong or "raised ERROR"
            if len(q) > 2:
                wrong = wrong or "skipped a bit"
            out.append(((after, lv, nxt, d - self.grid, q), wrong))
        return out

    def play(self, limit=5_000_000):
        """(None, states) if the program always wins, else (the opponent's shortest win as [state], what went wrong)."""
        came, todo = {self.start: None}, deque([self.start])
        while todo:
            state = todo.popleft()
            for nxt, wrong in self.step(state):
                if wrong:
                    path = [nxt, state]
                    while came[path[-1]] is not None:
                        path.append(came[path[-1]])
                    return path[::-1], wrong
                if nxt not in came:
                    came[nxt] = state
                    todo.append(nxt)
            if len(came) > limit:
                raise RuntimeError(f"more than {limit} states")
        return None, len(came)
