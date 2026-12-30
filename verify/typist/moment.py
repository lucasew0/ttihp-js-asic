"""Does the chip answer in time, and hear everything, whatever the unknown device does at that moment?

  python typist/moment.py SEED 0 4 [pause ns] [step ns]

The computer reads a descriptor (or asks for keys) once for every moment at which the device may begin; two messages come, as close to each other as `pause`
allows. A third time each question follows a keep-alive at once. Every answer must begin within 6.5 bit times and both messages must lie in the queue."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import typist  # noqa: E402
from computer import PAUSE, Computer, Trouble, end, need, partner, talker  # noqa: E402



def keep(c):
    return c.b.sim.snapshot(), dict(vars(c)), c.b.n, c.b.ui, c.b.device, list(c.line)


def back(c, s):
    c.b.sim.restore(s[0])
    vars(c).update(s[1])
    c.b.n, c.b.ui, c.b.device, c.line = s[2], s[3], s[4], list(s[5])
    c.turnaround = []


def heard(c, lesson):
    """The messages in the chip's queue. (Typing them is the business of computer.py and takes a hundred times longer)"""
    n = lesson.p.count
    new = c.b.read(typist.R.SRAM_BASE + typist.VAR["NEW"])
    ws = c.b.read(typist.R.SRAM_BASE + typist.RING, 2 * n)
    return new - typist.RING, [lesson.got(ws[:n]), lesson.got(ws[n:])]


def sweep(seed, i, pause=PAUSE, step=700, only=("read", "keys", "frame"), **k):
    """[(what the computer did, moment, slowest answer in bits, what went wrong or None)]"""
    p, lesson = talker(seed, i)
    c, r, out = Computer(lesson, **k), random.Random(f"{seed}/{i}"), []
    c.gaps = random.Random(f"gaps/{seed}/{i}")
    c.plug_in()
    c.idle_pulse()
    now = keep(c)

    def read():
        need(c.read(partner.descriptor(1, 18)) == typist.DEVICE_DESC, "descriptor")

    def keys():
        for _ in range(6):
            c.ask()
            c.wait(10)

    def frame():
        """What a real port does: the keep-alive, and at once the question"""
        for rest in (0, 8, 0):
            c.idle_pulse(rest)
            c.ask()
            c.wait(10)
    jobs = dict(read=read, keys=keys, frame=frame)
    for what, job in ((n, jobs[n]) for n in only):
        back(c, now)
        t0 = c.b.ns
        job()
        length = c.b.ns - t0
        t = -20_000.0
        while t < length:
            back(c, now)
            c.wait(30)                                          # so that the device can also be earlier
            m1, m2 = p.message(r), p.message(r)
            a = [(max(0, x), v) for x, v in p.wave(m1, r)]
            b = [(end(p, m1, a) + max(pause, 3 * p.period) + max(0, x), v) for x, v in p.wave(m2, r)]
            start = c.b.ns + 20_000 + t + r.random() * step
            c.b.plan, c.b.at = [(start + x, v[0] << 2 | v[1] << 3 | v[2] << 4) for x, v in a + b], 0
            wrong = None
            try:
                job()
                while c.b.at < len(c.b.plan):
                    c.wait(20)
                    c.ask()
                c.wait(60)
                c.ask()
                got = heard(c, lesson)
                need(got == (2 * p.count, [m1, m2]), f"heard {got}")
            except (Trouble, AssertionError) as e:
                wrong = str(e) or "?"
            out.append((what, t, max(c.turnaround, default=0), wrong))
            t += step
    return p, out


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    pause, step = (float(x) for x in (sys.argv[4:] + [str(PAUSE), "700"][len(sys.argv) - 4:]))
    for i in range(a, b):
        p, out = sweep(seed, i, pause, step)
        bad = [x for x in out if x[3]]
        print(p.name, p.family, f"{p.count} x {p.width} bits, {p.pulse:.0f} ns:", len(out), "moments,", len(bad), "wrong, slowest answer", {w: round(max(x[2] for x in out if x[0] == w), 2) for w in ("read", "keys", "frame")}, {w: sum(x[0] == w for x in bad) for w in ("read", "keys", "frame")}, [(x[0], x[1], x[3][:40]) for x in bad[:3]], flush=True)
