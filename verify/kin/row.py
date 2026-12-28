"""Several chips in a row or in a ring, and somebody who talks to each of them in its two made-up protocols"""

import os
import random
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../bruise")]

from kin import image  # noqa: E402  (first: it sets the paths)
import flip  # noqa: E402
from design import CHIP  # noqa: E402
from lesson import Lesson  # noqa: E402
from lib.board import CLOCK_NS, CSN, MOSI, SCK, Host, R, run  # noqa: E402
from lib.sim import Sim  # noqa: E402
from made_up import Protocol  # noqa: E402


def bench(count, needle=None):
    """Verilog files and name of the top. `needle`: the chip in which stored bits can be turned over"""
    text = open(os.path.join(HERE, "kin.v")).read()
    for a, b in (("COUNT", count), ("CHIPS", count), ("WIRES", 3 * count)):
        text = text.replace(a, str(b))
    folder = os.path.join(tempfile.gettempdir(), f"verify-kin-{count}-{os.getuid()}")
    os.makedirs(folder, exist_ok=True)
    f = os.path.join(folder, "kin.v")
    if not os.path.exists(f) or open(f).read() != text:
        with open(f"{f}.{os.getpid()}", "w") as g:
            g.write(text)
        os.replace(f"{f}.{os.getpid()}", f)
    return (CHIP + [f], "kin_top") if needle is None else (flip.files([f], "kin_top", f"dut.c[{needle}].u."), flip.TOP)


def pair(seed, i, slowest=1000):
    """The i-th job of a chip: (what it hears, what it says, their lessons, four answers as bits). Only messages that fit into a queue"""
    r = random.Random(f"kin {seed} {i}")
    while True:
        ps = [Protocol(f"kin/{seed}/{r.random()}", r.randrange(7) + 8 * way, (40, slowest)) for way in (0, 1)]
        ps[0].name = ps[1].name = f"{seed}/{i}"
        try:
            hear, say = map(Lesson, ps)
        except ValueError:
            continue
        answers = [ps[1].message(r) for _ in range(4)]
        if len({tuple(a) for a in answers}) == 4 and len(say.send(answers[0])) <= 4:
            return ps[0], ps[1], hear, say, answers


def chosen(words):
    """Which of the four answers belongs to a message"""
    x = 0
    for w in words:
        x ^= w
    for n in (8, 4, 2):
        x ^= x >> n
    return x & 3


class Row:
    half = 5

    def __init__(self, count, job, needle=None, trust=False, skip=0):
        self.count, self.needle = count, needle
        self.hear, self.say, self.a, self.b, self.answers = job
        self.sim, self.n = Sim(*bench(count, needle)), 0
        self.code, self.names = image(self.a, self.b, [self.b.send(x) for x in self.answers], trust)
        s = self.sim
        s.skip, s.host, s.closed, s.plugged, s.rst_n = skip, CSN, 0, (1 << count) - 1, 0
        if needle is not None:
            s.put = 0
        self.levels = 0
        for k in range(count):
            self.rest(k, self.hear.rest)
        self.clock(10)
        s.rst_n = (1 << count) - 1
        self.clock(10)
        self.host = Host(self)

    # ------------------------------------------------------------------------------- the computer at the first chip
    def clock(self, n=1):
        self.sim.clocks(n)
        self.n += n

    def transfer(self, data):
        s, out = self.sim, []
        s.host = 0
        self.clock(self.half)
        for byte in data:
            v = 0
            for i in range(7, -1, -1):
                bit = MOSI if byte >> i & 1 else 0
                s.host = bit
                self.clock(self.half)
                v = v << 1 | s.host_miso
                s.host = bit | SCK
                self.clock(self.half)
            out.append(v)
        s.host = 0
        self.clock(self.half)
        s.host = CSN
        self.clock(self.half)
        return out

    def write(self, addr, words):
        run(self.host.write(addr, words))

    def read(self, addr, n=1):
        return run(self.host.read(addr, n))

    def load(self):
        """All that a computer ever does"""
        self.write(0, self.code)
        self.write(R.glob(R.G_CTRL), [0x500])

    # ------------------------------------------------------------------------------- the device at chip k
    def rest(self, k, levels):
        for i, v in enumerate(levels):
            self.levels = self.levels & ~(1 << 3 * k + i) | v << 3 * k + i
        self.sim.heard = self.levels

    def talk(self, chips, r, patience=None):
        """A message to each of these chips at once, and what is wrong with their answers: {chip: None or a complaint}"""
        p, q, s, t0 = self.hear, self.say, self.sim, self.n
        bits, events = {}, []
        for k in chips:
            bits[k] = p.message(r)
            events += [(t0 + int((t + 3 * p.period) / CLOCK_NS) + 1, k, v) for t, v in p.wave(bits[k], r)]
        events.sort(key=lambda e: e[0])
        last = events[-1][0]
        slow = max((q.wave(a, r)[-1][0] for a in self.answers)) * 1.5 + 12 * q.period
        end = last + int(slow / CLOCK_NS) + (patience or 12000)
        before, now, waves = s.said, s.said, []
        while self.n < end:
            while events and events[0][0] <= self.n:
                self.rest(*events.pop(0)[1:])
            stop = events[0][0] if events else end
            self.n += s.quiet(stop - self.n)
            if s.said != now:
                now = s.said
                waves.append((self.n * CLOCK_NS, now))
        return {k: self.judge(k, bits[k], before, waves) for k in chips}

    def judge(self, k, bits, before, waves):
        q, wires = self.say, []
        for i in range(3):
            last, w = before >> 3 * k + i & 1, []
            for t, v in waves:
                if v >> 3 * k + i & 1 != last:
                    last ^= 1
                    w.append((t, last))
            wires.append(w)
        levels = [before >> 3 * k + i & 1 for i in range(3)]
        two = q.lanes > 1
        if levels[two] != q.rest[two]:
            return "not at rest"
        if two:
            wires[0].insert(0, (0.0, levels[0]))
            wires[2].insert(0, (0.0, levels[2]))
        ws = [sum((b ^ self.a.flip) << i for i, b in enumerate(bits[j:j + self.hear.width])) for j in range(0, len(bits), self.hear.width)]
        return q.judge(self.answers[chosen(ws)], *wires)
