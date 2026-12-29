"""One wrong clock edge on the chip's JTAG port (`chip.Tap`, the target of test/test_jtag.py), beside the Python model of the standard's state machine.

A step is one period of TCK: low, then high; TDO is read just before the rise. An accident happens at one step:
  lose    the target sees no rising edge, the probe thinks it sent one
  double  the target sees the edge twice
  runt    a second pulse of only a few clocks right after the first one falls"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../cores")]

import test_cores  # noqa: E402,F401  (sets paths)
import chip  # noqa: E402
from protocols import jtag  # noqa: E402

IDCODE, OLD, NEW = chip.jtag_fw.IDCODE, 0x5AA5, 0xBEEF
USER = jtag.scan("IR", jtag.bits(0xA, 4))
WRITE = jtag.scan("DR", jtag.bits(NEW, 16))
READ_ID = jtag.scan("DR", [0] * 32)


def drive(steps, kind=None, at=None, width=None, tap=None):
    """Clock (tms, tdi) steps into the chip. Returns (TDO as the probe reads it, the chip)."""
    t = tap or chip.Tap()
    b, f = t.b, chip.jtag_fw
    half, line = round(3e4 / t.khz), []

    def pins(tck, tms, tdi, n):
        b.ui = tck << f.TCK | tms << f.TMS | tdi << f.TDI
        b.clock(n)
    for k, (tms, tdi) in enumerate(steps):
        hit = kind if k == at else None
        pins(0, tms, tdi, half)
        line.append(b.sim.uo_out & 1)
        pins(int(hit != "lose"), tms, tdi, half)
        if hit == "double":
            pins(0, tms, tdi, half)
            pins(1, tms, tdi, half)
        elif hit == "runt":
            pins(0, tms, tdi, width)
            pins(1, tms, tdi, width)
    pins(0, 0, 1, half)
    return line, t


def model(steps, kind=None, at=None, old=OLD):
    """The same on the model. Returns (TDO as the probe reads it, the model)."""
    tap, line = jtag.Tap(IDCODE, user=old), []
    for k, s in enumerate(steps):
        line.append(tap.tdo)
        for _ in range({"lose": 0, "double": 2, "runt": 2}.get(kind, 1) if k == at else 1):
            tap.step(*s)
    return line, tap


def ones(n):
    return [(1, 1)] * n + [(0, 1)]


def read_user(tail=OLD):
    """Select the register and read it (this writes `tail` when it ends)."""
    return USER + jtag.scan("DR", jtag.bits(tail, 16))


def last_dr(steps, line):
    """What the probe believes the last scan gave."""
    return jtag.value(jtag.decode([(*s, t) for s, t in zip(steps, line)])[-1].tdo)


def write(new, old, times=1):
    """A write of `new`, sent `times` times in one scan, and what a careful probe expects back: the old value, then its own bits."""
    return jtag.scan("DR", jtag.bits(new, 16) * times), jtag.bits(old, 16) + jtag.bits(new, 16) * (times - 1)


def outcome(new, old, times, kind, k, play=None):
    """(what the register holds after an accident at step k of a write, whether the write's own answer looked right to the probe).
    On the model, or on the chip with play=drive (whose register starts as OLD)."""
    pre = jtag.reset() + USER
    scan, want = write(new, old, times)
    steps = pre + scan + ones(6) + read_user(old)
    assert play is None or old == OLD
    line = (play(steps, kind, len(pre) + k) if play else model(steps, kind, len(pre) + k, old))[0]
    answer = [d for (tms, _), d in zip(scan[3:], line[len(pre) + 3:])][:len(want)]
    return last_dr(steps, line), answer == want


def ways_out():
    """The states that can be reached from SHIFT-DR without passing UPDATE-DR"""
    seen, todo = set(), ["SHIFT-DR"]
    while todo:
        s = todo.pop()
        if s not in seen and s != "UPDATE-DR":
            seen.add(s)
            todo += jtag.NEXT[s]
    return seen


def path(start, state):
    """The shortest way from one state to another, as steps"""
    todo, seen = [(start, [])], set()
    while todo:
        s, p = todo.pop(0)
        if s == state:
            return [(b, 1) for b in p]
        if s not in seen:
            seen.add(s)
            todo += [(jtag.NEXT[s][b], p + [b]) for b in (0, 1)]


if __name__ == "__main__":
    import random
    from collections import Counter
    r, seen = random.Random(78), Counter()
    for _ in range(500):
        new, old = r.getrandbits(16), r.getrandbits(16)
        for kind in ("lose", "double"):
            for k in range(len(WRITE)):
                v, fine = outcome(new, old, 1, kind, k)
                seen["right" if v == new else "not written" if v == old else "wrong value", "answer looks right" if fine else "answer looks wrong"] += 1
    for k, n in seen.most_common():
        print(*k, n, sep=", ")
