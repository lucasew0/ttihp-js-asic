"""A chip for people who have only its manual: load a program, play levels on the pins, see every clock."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "../fuzz")]

from design import CHIP, TOP  # noqa: E402
from lib.board import Board, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402

OUTS = R.lane_cfg({i: {"oe"} for i in range(4)})                    # all lanes push-pull
SHOWN = [R.pinsel(0, i) for i in range(4)]                          # engine 0's lanes at uo0 to uo3
IN = [R.ui(i) for i in range(4)]                                    # and it hears ui0 to ui3


class Chip(Board):
    def __init__(self, half=4, **k):
        super().__init__(CHIP, TOP, half=half, ena=1, **{"uio_in": 0xFF, **k})
        self.write(R.glob(R.G_PINSEL) + 8, SHOWN)

    def engine(self, words, e=0, div=1, frac=0, shift=0, code=0, lanes=OUTS, inputs=IN, ss=0, wrap=None, start=0):
        self.write(R.BANK_BASE + 32 * e, list(words))
        self.write(R.eng(e, R.E_START), [start, wrap if wrap is not None else 63, div, frac, shift, code, lanes, R.lane_in(*inputs[:2]), R.lane_in(*inputs[2:]), ss])

    def reg(self, off, e=0):
        return self.read(R.eng(e, off))

    def put(self, off, v, e=0):
        self.write(R.eng(e, off), v)

    def go(self, mask=1):
        self.write(R.glob(R.G_CTRL), mask)

    def see(self, n, uio=False, ui=None):
        """[level of uo0 to uo5] for n clocks; ui: function of the clock that gives ui0 to ui4"""
        out = []
        for t in range(n):
            if ui:
                self.ui = ui(t)
            self.clock()
            out.append((self.sim.uio_out, self.sim.uio_oe) if uio else self.sim.uo_out & 63)
        return out

    def play(self, levels, clocks, samples, **how):
        """Engine 0 runs `set l3=0`, then these samples of ui0, one tick each, and stops. It gets one level per tick. Its flags then"""
        self.engine([*assemble("set l3=0").words, *assemble("\n".join(samples)).words, *assemble("halt").words], div=clocks, **how)
        self.put(0x0F, 15)
        self.put(R.E_FLAGS, 0x20F)
        self.ui, start = levels[0], []

        def hook(sim):
            if start:
                start[0] += 1
                self.ui = levels[max(0, min(len(levels) - 1, (start[0] - clocks // 2) // clocks))]
            elif not sim.uo_out & 8:
                start.append(0)
        self.every_clock.append(hook)
        self.go(1)
        self.clock(clocks * (len(levels) + 5))
        self.every_clock.remove(hook)
        assert start and not self.reg(R.E_CTRL) & 1
        return self.reg(R.E_FLAGS)

    def watched(self, n, mask=1):
        """Starts these engines; [level of uo0 to uo5] from the start on, for n clocks"""
        out = []
        self.every_clock.append(lambda sim: out.append(sim.uo_out & 63))
        self.go(mask)
        self.clock(n)
        self.every_clock.pop()
        return out

    def byte(self, words, n=2000, at=0, data=None):
        """Runs a program on the byte-engine from a reset until it halts; [the memory from 256 on], 16 words"""
        self.write(at, list(words))
        if data:
            self.write(256, data)
        self.write(R.glob(R.G_CTRL), 0x500)
        for _ in range(n // 50):
            self.clock(50)
            if not self.read(R.glob(R.G_CTRL)) & 0x100:
                return self.read(256, 16)
        raise AssertionError("it never halts")


def when(levels, bit=0):
    """Clocks at which a wire changes: [(clock, new level)]"""
    out, old = [], levels[0] >> bit & 1
    for t, v in enumerate(levels):
        if v >> bit & 1 != old:
            old ^= 1
            out.append((t, old))
    return out


def gaps(levels, bit=0):
    w = when(levels, bit)
    return [b[0] - a[0] for a, b in zip(w, w[1:])]
