"""python events/mistakes.py: one mistake at a time in the I2C target program; which check notices?

The walk over all orders of events, against a test of the usual kind: another person's I2C controller (verilog-i2c) sends
two bytes to our address, one to a wrong address and one more to ours, and the bytes and acknowledges are compared."""

import collections
import copy
import multiprocessing
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../cores"), os.path.join(HERE, "../fuzz")]
from i2c import IDLE_BUS, Rules, target  # noqa: E402
from walk import R, walk  # noqa: E402


def changes(words):
    """(place, what, new word) for every single change of an instruction: condition, place to jump to, number, lane, left out."""
    for at, w in enumerate(words):
        op, out = w >> 13, [("left out", 0xE000)]
        if op == 0:
            out += [("condition the other way", w ^ 0x1000), ("jumps one further", w & ~63 | (w + 1) & 63), ("jumps one short", w & ~63 | (w - 1) & 63)]
            if w >> 8 & 15 == 3:
                out.append(("other lane", w ^ 0x40))
        elif op == 1:
            out += [("other level", w ^ 0x80), ("other lane", w ^ 0x10), ("level for edge", w ^ 1)]
        elif op == 3:
            out.append(("other lane", w ^ 0x40))
        elif op == 4:
            out += [("other level", w ^ 2), ("other lane", w ^ 0x30)]
        elif op == 5:
            out += [("one more", w + 1), ("one less", w - 1), ("other counter", w ^ 0x1000)]
        for what, v in out:
            if v != w:
                yield at, what, v


def by_walk(program):
    try:
        bus = {**IDLE_BUS, "full": 0}                          # with a host that stops and starts
        return bool(walk(program, Rules(), tuple(bus), bus)[2])
    except AssertionError:
        return True                                             # never at rest


def by_core(program):
    from test_cores import assemble, basic, collect, i2c_bench
    b = i2c_bench()
    b.setup_engine(2, program.words, div=1, shift=program.shift, lanecfg=program.cfg.lane, lanein0=R.lane_in(R.uio(1), R.uio(0)))
    b.write(R.eng(2, R.E_REFLEX), list(program.reflex))
    b.write(R.glob(R.G_PINSEL) + R.uio(0), R.pinsel(2, 1))
    b.write(R.glob(R.G_CTRL), 4)
    missed, s, got = collect(b, "missed_ack", "missed_ack"), b.sim, []

    def command(address, start, stop, data):
        missed.clear()
        s.m_tx_data, s.m_tx_valid = data, 1
        s.cmd_address, s.cmd_start, s.cmd_write, s.cmd_stop, s.cmd_valid = address, start, 1, stop, 1
        b.until(lambda s: s.cmd_ready, 40000)
        b.clock()
        s.cmd_valid = 0
        b.until(lambda s: s.m_tx_ready, 40000)
        b.clock()
        s.m_tx_valid = 0
    try:
        for address, missing, data in ((0x50, 0, (0x3C, 0xC5)), (0x51, 1, (0x77,)), (0x50, 0, (0x81,))):
            for k, v in enumerate(data):
                command(address, k == 0, k == len(data) - 1, v)
            b.until(lambda s: not s.m_busy, 40000)
            b.clock(1500)
            if bool(missed) != bool(missing):
                return True
        while b.read(R.eng(2, R.E_STATUS)) & 0x20:
            got.append(b.read(R.eng(2, R.E_RXFIFO)))
    except AssertionError:
        return True
    return got != [0x3C, 0xC5, 0x81]


def one(change):
    at, what, v = change
    p = target()
    p.words = copy.deepcopy(p.words)
    p.words.words[at] = p.code[at] = v
    return at, what, by_walk(p), by_core(p)


if __name__ == "__main__":
    assert not by_walk(target()) and not by_core(target())
    count = collections.Counter()
    with multiprocessing.Pool(4) as pool:
        for at, what, w, c in pool.imap(one, list(changes(target().words.words))):
            count[w, c] += 1
            if not w:
                print(f"instruction {at}, {what}: the walk finds nothing, the core {'something' if c else 'nothing'}")
    print(f"{count.total()} mistakes: both {count[True, True]}, only the walk {count[True, False]}, only the core {count[False, True]}, neither {count[False, False]}")
