"""A line drawn by the search, played to the Verilog: does the real chip read what was sent?"""

import os
import random

from game import IDLE, R
from lib.sim import Sim
from programs import JOBS

SRC = os.environ.get("VERIFY_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../src")


def line_of(game, path, bits, rng=None):
    """Levels for every clock and the bits sent: along `path`, then until `bits` bits are out.
    Without `rng` the sender is perfect from there on; with it, every edge is off by a random amount, all amounts alike."""
    levels, sent = [], []

    def follow(a, b):
        """what was sent on the way from state a to state b"""
        level, cell, due, _ = a[1:]
        for lv, nxt, d, bit in game.moves(level, cell, due):
            if (lv, nxt, d - game.grid) == b[1:4]:
                return (game.first_read if cell == IDLE and nxt != IDLE else ()) + ((bit,) if bit is not None else ())
        raise AssertionError("no such move")

    for a, b in zip(path, path[1:]):
        sent += follow(a, b)
        levels.append(b[1])
    level, cell, due = path[-1][1:4]
    dice, off = random.Random(rng.random() if rng else 1), 0
    while len(sent) < bits:
        moves = game.moves(level, cell, due)
        if cell == IDLE:
            go = [m for m in moves if m[1] != IDLE]
            m = dice.choice(go) if go and dice.random() < 0.02 else moves[-1]
        elif due + off <= 0 and (off >= 0 or due <= 0 or cell[0] != level):     # in time, or as late as `rng` says
            m = dice.choice([m for m in moves if m[1] != cell or m[2] != due])
            off = rng.randint(-game.jitter, game.jitter) if rng else 0
        else:
            m = (level, cell, due, None)
        if cell == IDLE and m[1] != IDLE:
            sent += game.first_read
        if m[3] is not None:
            sent.append(m[3])
        level, cell, due = m[0], m[1], m[2] - game.grid
        levels.append(level)
    return levels, sent


def verilog_reads(name, levels):
    """The bits in the words that the bit-engine's Verilog receives while the line plays `levels`, and its ERROR flag."""
    line, words, config, *_ = JOBS[name]
    size = config[R.E_SHIFT] >> 4 & 15 or 16
    s = Sim([os.path.join(SRC, f) for f in ("braavos_bit_engine.v", "braavos_fifo.v")], "braavos_bit_engine")
    prog = list(words) + [0] * 64

    def clock(level, we=0, re=0, addr=R.E_STATUS, data=0):
        s.lane_in, s.csr_we, s.csr_re, s.csr_addr, s.csr_wdata = level, we, re, addr, data
        s.instr = prog[s.pc_o]
        s.settle()
        seen = s.csr_rdata
        s.clock()
        return seen

    s.rst = 1
    clock(line.idle)
    s.rst = 0
    for r, v in {**config, R.E_CTRL: 1}.items():
        clock(line.idle, 1, 0, r, v)
    got, waiting, error = [], False, 0
    for level in levels:
        seen = clock(level, 0, waiting, R.E_RXFIFO if waiting else R.E_STATUS)
        if waiting:
            got += [seen >> i & 1 for i in range(size)]
            waiting = False
        else:
            waiting, error = bool(seen >> 11 & 7), error | seen >> 2 & 1
    return got, error


def right(name, game, path, bits=200, rng=None):
    """Does the Verilog read exactly what was sent (but for the last word, which may be under way)?"""
    levels, sent = line_of(game, path, bits, rng)
    got, error = verilog_reads(name, levels)
    return not error and got == sent[:len(got)] and len(got) >= len(sent) - 20
