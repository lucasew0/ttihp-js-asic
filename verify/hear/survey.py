"""python hear/survey.py SEED FROM TO SHORTEST LONGEST [once]

For random made-up protocols that a device may speak (pulses in ns): does our recipe's listener hear every message? If not: do 20 random messages on the
chip notice that, and is there another setting that does it for certain? `once`: also the refused message on the chip itself"""

import random
import sys

from hear import Following, Lesson, certain, check, replay  # noqa: F401
from lib.board import CLOCK_NS
from made_up import Protocol
from plug import Loaded, talk


def chip(p, lesson, r, messages=20):
    """How many of so many random messages the chip gets wrong"""
    b = Loaded()
    b.teach(lesson.words, p.rest)
    wrong = 0
    for _ in range(messages):
        b.fresh()
        wrong += talk(b, p, lesson, r) is not None
    return wrong


def refused(p, lesson, v, after=None):
    """The message of the search on the Verilog, its edges in the middle of a clock: the bits heard up to the one that was wrong.
    `after`: the level of W0 from then on"""
    b = Loaded()
    b.teach(lesson.words, p.rest)
    b.fresh()
    b.clock(200)
    t, plan = 0, []
    for k, wires, *_ in v.path:
        plan.append(((t + 0.5) * CLOCK_NS, (wires & 1, wires >> 1 & 1, wires >> 2 & 1)))
        t += k
    if after is not None:
        plan.append(((t + 0.5) * CLOCK_NS, (after, *plan[-1][1][1:])))
    if p.lanes > 1:                                             # clock pulses until the word is complete, or else nothing comes out of the chip
        t0, (d, c, e) = plan[-1]
        plan += [(t0 + (k + 1) * p.pulse, (d, c ^ (k + 1 & 1), e)) for k in range(2 * p.width)]
    if p.family in ("pwm", "ppm"):                              # and here whole pulses
        t0 = plan[-1][0] + p.period
        for _ in range(p.width):
            plan += [(t0, (p.active, 0, 0)), (t0 + p.pulse, (p.idle, 0, 0))]
            t0 += 3 * p.pulse
    b.play(plan)
    b.clock(int(p.width * p.period / CLOCK_NS * 2) + 100)
    return lesson.got(b.heard())


if __name__ == "__main__":
    seed, a, z, lo, hi = sys.argv[1], *map(int, sys.argv[2:6])
    for i in range(a, z):
        p = Protocol(seed, i, (lo, hi))
        if p.dir != "rx":
            continue
        try:
            lesson = Lesson(p)
        except ValueError:
            continue
        v = check(p, lesson, 9)
        print(i, p.family, round(p.pulse / CLOCK_NS, 2), v.word, v.nodes, end="")
        if v.word == "refuted":
            better, n = certain(p)
            r = random.Random(f"hear {seed} {i}")
            print(f" ({v.why}, {100 * v.off:+.1f} %)", "| wrong of 20:", chip(p, lesson, r), "|", f"certain at {better.tick:.3f}, wrong of 20: {chip(p, better, r)}" if better else "nothing certain", end="")
        print(flush=True)
