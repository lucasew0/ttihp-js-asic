"""Timing rules of real protocols, and the programs of `test/` and `heldout/` that must keep them.

    python verify/timing/rules.py [name ...] [-v]

Where a rule comes from is in its text. A gap after a message is a rule too: a host that queues two messages at once relies on it."""

import ast
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../heldout")]
from check import CLOCK, Program, TooBig, check  # noqa: E402
from bench import Bench, R  # noqa: E402

US, MS, EVER = 1e3, 1e6, math.inf


def about(x, part):
    return x * (1 - part), x * (1 + part)


def cells(bit, most, off):
    """Whole bits, up to `most` of them, each edge `off` ns from its place at most, or longer than all of them."""
    return [(n * bit - off, n * bit + off) for n in range(1, most + 1)] + [(most * bit, EVER)]


# name: (where the program is, engine, [(what, from, to, allowed ns)])
RULES = {
    "ir_nec": ("heldout", 0, [
        ("pulses are 562.5 us or 9 ms long (sigrok: 5 %)", "l0+", "l0-", [about(562.5 * US, .05), about(9 * MS, .05)]),
        ("pulse to pulse: 0, 1, leader (sigrok: 5 %), or a rest of 30 ms", "l0+", "l0+",
         [about(1.125 * MS, .05), about(2.25 * MS, .05), about(13.5 * MS, .05), (30 * MS, EVER)])]),
    "ir_rc5": ("heldout", 0, [
        ("half bits of 889 us, one or two together, then a gap", "l0*", "l0*", [about(889 * US, .1), about(1778 * US, .1), (8 * MS, EVER)])]),
    "ir_rc6": ("heldout", 0, [
        ("units of 444 us, one to three together, the header 6, then a gap", "l0*", "l0*",
         [about(n * 444.4 * US, .1) for n in (1, 2, 3, 6)] + [(6 * 444.4 * US, EVER)])]),
    "cec": ("heldout", 0, [
        ("low for 0.4-0.8, 1.3-1.7 or 3.5-3.9 ms (HDMI CEC, sigrok)", "l0-", "l0+", [(.4 * MS, .8 * MS), (1.3 * MS, 1.7 * MS), (3.5 * MS, 3.9 * MS)]),
        ("bit 2.05-2.75 ms, start 4.3-4.7 ms, or 7 bits of silence", "l0-", "l0-", [(2.05 * MS, 2.75 * MS), (4.3 * MS, 4.7 * MS), (16.8 * MS, EVER)])]),
    "cec follower": ("heldout", 1, [("an acknowledge is low for 1.3-1.7 ms, less the wait for the edge", "l0-", "l0+", [(1.1 * MS, 1.7 * MS)])]),
    "wiegand": ("heldout", 0, [
        ("pulses of 20-100 us", "l0-", "l0+", [(20 * US, 100 * US)]),
        ("0.2-4 ms between bits, 20 ms between cards", "l0-", "l0-", [(.2 * MS, EVER)])]),
    "am230x host": ("heldout", 0, [("asks with 0.8-20 ms low", "l0-", "l0+", [(.8 * MS, 20 * MS)])]),
    "am230x sensor": ("heldout", 1, [
        ("low 45-90 us, the last one too", "l0-", "l0+", [(45 * US, 90 * US)]),
        ("high 20-35 us is a 0, 65-80 us a 1, 80 us the answer", "l0+", "l0-", [(20 * US, 35 * US), (65 * US, 81 * US)])]),
    "dcf77": ("heldout", 0, [       # a thousand times faster than real time
        ("high for 100 or 200 ms", "l0+", "l0-", [about(100 * US, .05), about(200 * US, .05)])]),
    "i2s": ("heldout", 0, [
        ("data stands 50 ns before the clock rises", "l1*", "l0+", [(50, EVER)]),
        ("and 50 ns after it", "l0+", "l1*", [(50, EVER)]),
        ("word select stands 50 ns before the clock rises", "l2*", "l0+", [(50, EVER)]),
        ("half clocks of 0.35 of a period or more", "l0*", "l0*", [(.35 * 1e9 / (48000 * 32), EVER)])]),
    "sda2506": ("heldout", 0, [
        ("data stands before the clock rises", "l1*", "l0+", [(4 * US, EVER)]),
        ("and does not move while it is high", "l0+", "l1*", [(9 * US, EVER)])]),
    "tlc5620": ("heldout", 0, [
        ("data stands 50 ns before the clock falls", "l1*", "l0-", [(50, EVER)]),
        ("and 50 ns after it", "l0-", "l1*", [(50, EVER)]),
        ("LOAD is low for 250 ns", "l2-", "l2+", [(250, EVER)]),
        ("clock pulses of 250 ns", "l0*", "l0*", [(250, EVER)])]),
    "flexray": ("heldout", 0, [("bits of 100 ns", "l0*", "l0*", cells(100, 12, 1))]),
    "ps2 device": (("test_ps2.py", "DEVICE_BITS", 480, dict(tx_bits=11, rx_bits=16, tx_lsb=True, rx_lsb=True, autopull=False, autopush=False), {0: {"od"}, 1: {"od"}}, 0), 0, [
        ("clock low for 30-50 us", "l0-", "l0+", [(30 * US, 50 * US)]),
        ("clock high for 30-50 us, or a rest", "l0+", "l0-", [(30 * US, EVER)]),
        ("data moves 5 us before the clock falls", "l1*", "l0-", [(5 * US, EVER)]),
        ("and 5 us after it rose", "l0+", "l1*", [(5 * US, EVER)])]),
    "uart": (("test.py", "UART_TX", 30, dict(tx_bits=8, rx_bits=8), {0: {"oe"}}, 0), 0, [("1 Mbaud, bits of 1 us", "l0*", "l0*", cells(1e3, 9, 1))]),
}


class Got(Exception):
    pass


class Catcher:
    """Stands in for the bench up to the point where the programs run."""
    def __init__(self):
        self.engines, self.rng = {}, random.Random(0)

    def __getattr__(self, _):
        return lambda *a, **k: None

    def engine(self, e, text, tick, out={}, read={}, od=(), inv=(), bits=16, rx_bits=16, lsb=False, autopull=True, autopush=False, start={}, **code):
        ss = code.pop("ss", 0)
        far = [i for i in range(4) if read.get(i, out.get(i)) != out.get(i, -1)]
        self.engines[e] = lambda t=text: Program(
            t, tick / CLOCK, R.shift_cfg(bits, rx_bits, lsb, lsb, autopull, autopush), R.code_cfg(**code),
            R.lane_cfg({i: {"od"} if i in od else {"oe", "inv_out"} if i in inv else {"oe"} for i in out}), ss,
            sum(start.get(i, 1) << i for i in range(4)), reads=far, reflex=(0,))
        self.engines[e].text = text

    def record(self):
        raise Got


def program(name):
    """A function that makes the checker's `Program`, for this text or another; `.text` is the text."""
    where, e, _ = RULES[name]
    if where == "heldout":
        import run
        c = Catcher()
        try:
            run.HAVE[name.split()[0]](c)
        except Got:
            pass
        return c.engines[e]
    file, var, div, shift, lanes, ss = where
    for n in ast.parse(open(os.path.join(HERE, "../../test", file)).read()).body:
        if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == var:
            text = ast.literal_eval(n.value)
    make = lambda t=text: Program(t, div, R.shift_cfg(**shift), 0, R.lane_cfg(lanes), ss)  # noqa: E731
    make.text = text
    return make


def verdicts(name, make, text=None):
    out = []
    for what, first, then, allowed in RULES[name][2]:
        p = make(text) if text else make()
        try:
            v, times, bad = check(p, first, then, allowed, limit=2000000)
        except TooBig:
            v, times, bad = "too big", {}, {}
        out.append((what, v, times, bad, p))
    return out


def ranges(times):
    """The times as text, equal kinds next to each other put together."""
    out = []
    for k in sorted(times, key=lambda k: (k[1] & 3, k[0])):
        t = times[k]
        if out and out[-1][3] == t.late and k[0] - out[-1][2] <= 1:
            out[-1][1:3] = max(out[-1][1], t.hi), k[0]
        else:
            out.append([t.lo, t.hi, k[0], t.late])
    show = lambda x: "any" if x == EVER else f"{x / 1e3:.4g}"  # noqa: E731
    return ", ".join((show(a) if abs(a - b) < 20 else f"{show(a)}-{show(b)}") + (f" ({late} late)" if late else "") for a, b, _, late in out[:12])


if __name__ == "__main__":
    names = [n for n in sys.argv[1:] if n != "-v"] or list(RULES)
    for name in names:
        for what, v, times, bad, p in verdicts(name, program(name)):
            print(f"{name:14} {v:8} {what}" + (f"\n{'':24}all, in us: {ranges(times)}" if "-v" in sys.argv else "")
                  + (f"\n{'':24}not allowed, in us: {ranges(bad)}" if bad else ""), flush=True)
