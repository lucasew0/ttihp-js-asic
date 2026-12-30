"""Does the chip hear a device that speaks again so soon?

  python soon/pause.py nfc|sing|shout|screen SEED 0 4 20 x0.5 x1        pauses in us, or shares of what soon.py works out

The chip is brought into its busiest time: a phone reads the tag, the song is worked out, the wire is shouted on, the picture is drawn. Its state is kept
every few us. From each of them on the device says two messages, and it is judged whether the chip has the second one."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, *(os.path.join(HERE, x) for x in ("../broken", "../nfc", "../hear"))]

import soon  # noqa: E402  (first: it sets the paths)
import broken  # noqa: E402
import nfctag  # noqa: E402
from lib.board import CLOCK_NS  # noqa: E402
from reader import Reader, crc, frame  # noqa: E402
from screen import Screen  # noqa: E402


class Bench(broken.Bench):
    def __init__(self, kind, seed, i, change=None, **k):
        if kind != "screen":
            super().__init__(kind, seed, i, change, **k)
            return
        self.p, self.lesson, self.kind = *broken.talker(seed, i), kind
        self.r = random.Random(f"pause/{seed}/{i}")
        self.b = Screen(self.lesson, change=(change or {}).get(kind, ()), **k)

    def heard(self):
        """The last message, as the program has it"""
        n, count, b = self.b.names, self.p.count, self.b
        at = b.read(n["FULL"]) if self.kind == "screen" else 0
        if self.kind == "sing":
            head, ring = b.read(n["HEAD"]), b.read(n["RING"], 16)
            ws = [ring[head - count + k & 15] for k in range(count)]
        else:
            ws = b.read(at or self.place, count)
        return self.lesson.got(ws if isinstance(ws, list) else [ws])


def limit(kind, lesson):
    """The pause in clocks that is always long enough"""
    return dict(soon.programs(lesson))[kind].longest(lesson.p.count)[0]


def rest(p, bits):
    """How long a message still lasts after its last edge (ns): its last bits may look like silence"""
    if p.family not in ("async", "nrz"):
        return p.period
    same = next((k for k, b in enumerate(reversed(bits[-p.width:] if p.family == "async" else bits)) if b != p.idle), p.width)
    return (same + 2) * p.period * 1.03


class Moments:
    """The chip in one situation, and all its states on the way through it, every `step` clocks: a device can begin to speak at any of them"""

    def __init__(self, kind, seed, i, change=None, step=397, **k):
        self.t = t = Bench(kind, seed, i, change, **k)
        b, self.states = t.b, []
        long = dict(sing=1500000, nfc=30000, screen=60000, shout=40000)[kind]
        t.play(t.p.wave(t.p.message(t.r), t.r))
        if kind == "sing":                                      # until the song begins
            t.idle(40000)
        elif kind == "nfc":                                     # the phone has asked for the page, and has the answer
            phone = Reader(b, nfctag.FIELD, nfctag.LOAD, seed=f"{seed}/{i}")
            phone.rest(11000)
            phone.find()
            data = bytes([0x30, 4])
            phone.run(phone.send(frame(data + crc(data))) + 1000)
        end = b.n + long
        while b.n < end and not (kind == "sing" and self.states and b.sim.uio_out >> 7 & 1):
            self.states.append((b.n, b.sim.snapshot(), b.sim.uio_in, b.sim.ui_in))
            t.idle(t.r.randint(step // 2, step * 3 // 2))

    def twice(self, k, pause):
        """From the k-th moment on the device says two messages. Is the second one heard?"""
        t, b = self.t, self.t.b
        b.n, state, b.sim.uio_in, b.sim.ui_in = self.states[k]
        b.sim.restore(state)
        ms = [t.p.message(t.r) for _ in range(2)]
        w = [[(max(0, x), v) for x, v in t.p.wave(m, t.r)] for m in ms]
        later = w[0][-1][0] + rest(t.p, ms[0]) + max(2 * t.p.period, pause)
        t.play(w[0] + [(later + x, v) for x, v in w[1]], more=20000 if t.kind == "sing" else 7000 * t.p.count if t.kind == "nfc" else 3000)
        return t.heard() == ms[1]


if __name__ == "__main__":
    kind, seed, a, b, *pauses = sys.argv[1:]
    for i in range(int(a), int(b)):
        at = Moments(kind, seed, i)
        p, lesson = at.t.p, at.t.lesson
        clocks = limit(kind, lesson)
        out = []
        for x in pauses:
            pause = clocks * CLOCK_NS * float(x[1:]) if x[0] == "x" else float(x) * 1000
            wrong = sum(not at.twice(k, pause) for k in range(len(at.states)))
            out.append(f"{pause / 1000:.0f} us: {wrong}")
        print(kind, i, p.family, p.count, "again" if lesson.listen else "goes on", f"limit {clocks / 60:.0f} us, wrong of {len(at.states)}:", ", ".join(out), flush=True)
