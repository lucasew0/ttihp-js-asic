"""Independent random runs of one bit-engine, and what each of them shows.

The recipe is that of fuzz/test_lockstep.py, with a plain dice instead of Hypothesis: the estimates in count.py need runs that
know nothing of each other. `Field(files).run(rng)` plays one and returns the combinations of situations (unseen/situations.py)
that it passed through."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "..", "sw")]

from braavos import regs as R  # noqa: E402
from lib.sim import Sim  # noqa: E402

INPUTS = ("csr_we", "csr_re", "csr_addr", "csr_wdata", "g_start", "g_stop", "instr", "lane_in")


def instruction(r):
    op = r.choice((0, 1, 2, 2, 3, 3, 4, 5, 6, 6, 7))
    if op == 0:
        return r.randrange(11) << 8 | r.randrange(2) << 12 | r.randrange(4) << 6 | r.randrange(12)
    timing = r.randrange(4) << 11 | r.choice((0, 0, 0, 1, 2, 7)) << 8
    if op == 1:
        return 1 << 13 | timing | r.randrange(16) << 4 | r.choice((0, 0, 1, 1, 1, 2, 3, 4))
    if op == 2:
        return 2 << 13 | timing | r.randrange(4) << 6 | r.choice((0, 0, 0, 1, 2, 3)) << 4 | r.randrange(2) << 3
    if op == 6:
        return 6 << 13 | timing | r.choice((0, 0, 1, 1, 2, 3, 4, 5, 6, 7)) << 4 | r.randrange(16)
    if op == 5:
        return 5 << 13 | r.randrange(2) << 12 | r.randrange(3) << 10 | r.randrange(16)
    return op << 13 | timing | r.randrange(256)


def registers(r):
    top = r.randrange(12)
    s = {R.E_WRAP: r.randint(0, top) << 8 | top, R.E_DIV_INT: r.choice((0, 1, 2, 3, 5, 8))}
    for reg, size in ((R.E_DIV_FRAC, 256), (R.E_SHIFT, 4096), (R.E_CODE, 65536), (R.E_LANECFG, 65536), (R.E_SSCFG, 16), (R.E_START, 12)):
        if r.random() < 0.5:
            s[reg] = r.randrange(size)
    for slot in range(r.randrange(5)):
        s[R.E_REFLEX + 2 * slot] = r.choice((0, 0x0100, 0x0101, 0x0302)) if r.random() < 0.5 else r.getrandbits(16)
        s[R.E_REFLEX + 2 * slot + 1] = 0x80 | (r.randrange(128) if r.random() < 0.5 else r.choice((1, 2, 8, 0x21, 0x68)))
    return s


def actions(r):
    """[(clocks, wires, register write or None, register being read, pop)]"""
    out = []
    for _ in range(r.randint(1, 40)):
        reg = r.choice((12, 12, 12, 12, 14, 14, 15, 0, 6)) if r.random() < 0.6 else r.randrange(32)
        look = r.choice((11, 13, 14, 15, 24, 25, 6)) if r.random() < 0.6 else r.randrange(32)
        out.append((r.randint(1, 12), r.randrange(16), (reg, r.getrandbits(16)) if r.random() < 0.5 else None, look, r.random() < 0.5))
    return out


def draw(r):
    return [instruction(r) for _ in range(r.randint(1, 12))], registers(r), actions(r), r.randrange(16)


class Field:
    """One simulation, used again and again: every run begins with a reset."""

    def __init__(self, files, **wires):
        self.files, self.wires = files, wires

    def play(self, case, look, before=None):
        """`look(sim)` is called in every clock, before the edge. `before`: a dice for what the engine did ahead of the reset."""
        program, config, todo, loop = case
        s = Sim(self.files, "braavos_bit_engine")
        for n in INPUTS:
            setattr(s, n, 0)
        for n, v in self.wires.items():
            setattr(s, n, v)
        for k in range(80 if before else 0):
            s.csr_we, s.csr_addr, s.csr_wdata = int(k < 24 or before.random() < 0.3), k if k < 24 else before.randrange(32), before.getrandbits(16)
            s.instr, s.lane_in, s.g_start = before.getrandbits(16), before.getrandbits(4), int(before.random() < 0.1)
            s.clock()
        s.rst = 1
        s.csr_we = s.csr_wdata = s.csr_addr = s.instr = s.lane_in = s.g_start = 0
        s.clock()
        s.rst = 0

        def clock(wires, write=None, start=0, reading=11, pop=False):
            s.settle()
            level = (s.lane_out & s.lane_oe) | (s.lane_oe ^ 15)
            pc = s.pc_o
            s.instr, s.g_start = program[pc] if pc < len(program) else 0xE000, start
            s.lane_in = (wires & ~loop & 15) | (level & loop)
            s.csr_we, s.csr_re = int(write is not None), int(pop and write is None)
            s.csr_addr, s.csr_wdata = write or (reading, 0)
            s.settle()
            look(s)
            s.clock()

        for reg, v in config.items():
            clock(15, (reg, v))
        clock(15, start=1)
        for clocks, wires, write, reading, pop in todo:
            clock(wires, write, reading=reading, pop=pop)
            for _ in range(clocks - 1):
                clock(wires, reading=reading)

    def run(self, r):
        rows = set()
        self.play(draw(r), lambda s: rows.add(s.a2 << 64 | s.a1 << 32 | s.a0))
        return rows
