"""Does a listening program hear every message that a device may send?

`check(protocol, lesson)` says "proved", or "refuted" with a message that is heard wrongly, bit by bit and edge by edge. See hear.cpp for how."""

import hashlib
import os
import subprocess
import sys
import tempfile
from collections import namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "../teach")]

from lesson import Lesson  # noqa: E402,F401  (first: it sets the paths)
from lib.board import CLOCK_NS, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from model.engine import Config, Engine, Fifos, State  # noqa: E402

FAMILIES = "async", "nrz", "manch", "pwm", "ppm", "sync", "sync2"
Verdict = namedtuple("Verdict", "word why off nodes path")      # path: see `replay`


def program():
    source = os.path.join(HERE, "hear.cpp")
    out = os.path.join(tempfile.gettempdir(), "verify-hear-" + hashlib.sha256(open(source, "rb").read()).hexdigest()[:16])
    if not os.path.exists(out):
        subprocess.run(["g++", "-O2", "-std=c++17", "-o", f"{out}.{os.getpid()}", source], check=True)
        os.replace(f"{out}.{os.getpid()}", out)
    return out


def check(p, lesson, speeds=9, limit=60, probe=0):
    """For a sender at any of so many speeds within what the protocol allows. `probe`: with the way to some situation, even if all is well"""
    t, prog, f = (lambda ns: ns / CLOCK_NS), assemble("\n".join(lesson.lines)), round(lesson.tick * 256)
    zero, one = getattr(p, "zero", 0), getattr(p, "one", 0)
    far = 0.03 if p.family in ("pwm", "ppm") else 0.015
    code = R.code_cfg(**lesson.code)
    numbers = [FAMILIES.index(p.family), p.idle, p.width, p.size, getattr(p, "run", 0), getattr(p, "polarity", 0), int(getattr(p, "first", 0)),
               t(p.pulse), t(p.period), t(zero), t(one), t(getattr(p, "mark", 0)), t(getattr(p, "delay", 0)), t(0.05 * p.pulse),
               lesson.flip, int(bool(lesson.listen)), prog.wrap, prog.wrap_target, f >> 8, f & 255, lesson.side >> 3 & 1, code >> 11 & 1, code >> 12 & 3,
               len(prog.words), *prog.words, -far, far, speeds, probe]
    try:
        r = subprocess.run([program()], input=" ".join(map(str, numbers)), capture_output=True, text=True, timeout=limit)
    except subprocess.TimeoutExpired:
        return Verdict("unknown", "too long", 0, 0, [])
    if r.returncode:
        raise RuntimeError(r.stderr)
    head, *rest = r.stdout.splitlines()
    word, why, off, nodes = head.split("|")
    return Verdict(word, why, float(off), int(nodes), [tuple(map(int, x.split())) for x in rest])


def replay(p, lesson, v):
    """The same wires for the golden model of the engine. Stops with an error where it is not where the search has been; returns the bits taken"""
    path = v.path
    prog = assemble("\n".join(lesson.lines))
    code = prog.words + [0xE000] * (64 - len(prog.words))
    f = round(lesson.tick * 256)
    cfg = Config(wrap_top=prog.wrap, wrap_bot=prog.wrap_target, div_int=f >> 8, div_frac=f & 255, shift=R.shift_cfg(tx_bits=0, rx_bits=0, tx_lsb=False, rx_lsb=False, autopull=False, autopush=False), code=R.code_cfg(**lesson.code), ss=lesson.side)
    e, fifo, size = Engine(True, cfg, State(run=1, lin_d=path[0][1])), Fifos(), p.width if p.family == "async" else p.size
    out, message, taken, gap, fresh = [], [], size, True, True

    def clock(wires):
        nonlocal taken, fresh
        was = e.s.rx_cnt
        w = code[e.s.pc]
        level = wires >> (w >> 6 & 3) & 1
        e.step(w, wires, fifo)
        if e.s.rx_cnt != was:
            message.append(level ^ lesson.flip)
            taken, e.s.rx_cnt = taken + (taken < size or not lesson.listen), 0
        if gap and taken == size and lesson.listen and not fresh:
            e.s, fresh = State(run=1, lin_d=wires), True         # (as the byte-engine does it)

    for _ in range(6000):
        clock(path[0][1])
    assert e.s.pc == path[0][5] and not message, "at rest"
    fresh = False
    for n, (k, wires, want, chosen, rest, pc, delay, x, div, frac) in enumerate(path[1:], 1):
        if gap and not rest:
            if message:
                out.append(message)
            message, taken, gap, fresh = [], 0, False, False
        gap = gap or rest > 0
        for _ in range(k):
            clock(wires)
        s = e.s
        if v.word == "refuted" and n == len(path) - 1:
            break                                                # (where the search stopped, in the middle of a clock)
        assert (taken, s.pc, s.delay, s.x, s.div, s.frac) == (want, pc, delay, x, div, frac), (n, len(path))
    return out + [message]


class Following(Lesson):
    """Other recipes for the same protocols: a sender's every edge sets the clock right again, also inside an asynchronous word"""

    def rx_async(self):
        p, self.code, self.side = self.p, dict(dpll=True), R.SS_DPLL_HALF
        return [".wrap_target", f"wait {self.edge} l0 resync", "nop", *["in l0"] * p.width, ".wrap"], p.period / CLOCK_NS


def settings(p, tries):
    """Lessons for a protocol: the one that our recipe gives, then others, nearest first"""
    for recipe in (Lesson, Following) if p.family == "async" else (Lesson,):
        u = recipe(p).tick * 256
        step = max(1, round(u / (100 if p.family in ("pwm", "ppm") else 400)))     # (a moment to look may be far off, a speed not)
        todo = [u, 256 * int(u / 256), 256 * int(u / 256) + 256] + [round(u) + s * k * step for k in range(1, 40) for s in (1, -1)]
        if p.family == "ppm" and not recipe(p).listen:
            todo.insert(1, round(u * 5 / 5.5))                   # (in the middle of the time in which it may look and has to be back again)
        for q in todo[:1 if p.family in ("sync", "sync2") else tries]:
            if q >= 256:
                lesson = recipe(p)
                lesson.tick = q / 256
                lesson.words = lesson.pack()
                yield lesson


def certain(p, limit=30, tries=60):
    """(the first lesson that hears every message, or None; how many were tried)"""
    n = 0
    for n, lesson in enumerate(settings(p, tries), 1):
        if check(p, lesson, 2, limit).word == "proved" and check(p, lesson, 9, limit).word == "proved":
            return lesson, n
    return None, n
