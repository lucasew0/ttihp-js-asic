"""Four made-up protocols at the same moment, one on each bit-engine.

A group is four protocols drawn at random by `teach/made_up.py`: line code, timing, word size, polarity and length. The programs come from
`teach/lesson.py`, as they are there. The host loads everything, starts it, and then stays away until all four messages are over: words to be sent
wait in the chip's memory and the feeder brings them to the engines. The byte-engine starts each sender so that the middle of its message falls into
the messages of the other three. The four devices put their messages on wires of their own, a little off in
frequency and shaky, and `made_up.py` judges every edge that the chip sends and every bit that it reads. It knows nothing about the chip."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../teach", "../fuzz")]

from design import CHIP, TOP  # noqa: E402  (first: it sets the paths)
from lesson import Lesson  # noqa: E402
from lib.board import CLOCK_NS, Board, R  # noqa: E402
from braavos.bitasm import AsmError  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402
from made_up import FAMILIES, Protocol  # noqa: E402,F401

FEED, RUN = 0xC0, 0x80
WORDS = 128                                     # where the words to be sent lie in memory, 16 for each engine; the byte-engine's program is before them


def starter(when, busy):
    """A program for the byte-engine that starts these engines at these clocks. An instruction takes 5 clocks, OUT 6. `busy`: leave the others out"""
    code, now = [f"ldi r{e + 2}, {1 << e if e in busy else 0}" for e in when], None
    for e, t in sorted(when.items(), key=lambda z: z[1]):
        n = round((t - (now or 0) - 6) / 5) if now is not None else round(t / 5)
        if n >= 5:
            code += [f"li r1, {(n - 2) // 2}", f"a{e}: addi r1, r1, -1", f"bne a{e}"]
        code += ["nop"] * (n % 2 if n >= 5 else max(0, n))
        code.append(f"out r{e + 2}, 0x80")
        now = t
    return basm("\n".join(code + ["halt"]))[0]


class Lane:
    """One protocol, its program, and the wires that it gets"""

    def __init__(self, p, engine):
        self.p, self.e, self.sees, self.drives, self.why = p, engine, {}, {}, None
        try:
            self.lesson = Lesson(p)
        except (ValueError, AsmError) as x:                      # AsmError: longer than 32 instructions
            self.lesson, self.why = None, f"no program: {x}"
        r = random.Random(p.name + " message")
        self.bits, self.answer = p.message(r), p.message(r)
        self.wave = p.wave(self.bits, r) if p.dir != "tx" else []
        self.long = p.wave(self.bits, random.Random(0))[-1][0]


def wire(lanes):
    """Pins for everybody: inputs from ui0 on and then uio7 down, outputs from uo0 on and then uio0 up. A lane that its own engine reads back needs a uo"""
    ins, outs = [16, 17, 18, 19, 20, 7, 6, 5, 4, 3, 2, 1, 0], [8, 9, 10, 11, 12, 13, 0, 1, 2, 3, 4, 5, 6, 7]
    for x in sorted((x for x in lanes if x.lesson), key=lambda x: "own" not in x.lesson.drive):
        if x.p.dir != "tx":
            x.sees = {w: ins.pop(0) for w in range(x.p.lanes)}
        for w, lane in sorted(x.lesson.drive.items(), key=str, reverse=True):       # "own" first
            x.drives[w] = outs.pop(0), lane
    used = [p for x in lanes for p in x.sees.values()] + [p for x in lanes for p, _ in x.drives.values()]
    assert len(used) == len(set(used))


class Group(Board):
    """The chip with four devices on it. Their wires change, and the chip's are looked at, on both edges of the clock"""

    def __init__(self, lanes):
        self.lanes, self.plan, self.out, self.last, self.low = lanes, [], [], None, 0
        super().__init__(CHIP, TOP, uio_in=0xFF, ena=1)

    def uio(self, pin, v):
        self.low = self.low & ~(1 << pin) | (1 - v) << pin
        return 0xFF & ~self.low

    def clock(self, n=1):
        s = self.sim
        for _ in range(n):
            for level in (1, 0):
                now = self.ns + (0 if level else CLOCK_NS / 2)
                while self.plan and self.plan[0][0] <= now:
                    _, pin, v = self.plan.pop(0)
                    if pin >= 16:
                        self.ui = self.ui & ~(1 << pin - 16) | v << pin - 16
                    else:
                        s.uio_in = self.uio(pin, v)
                s.ui_in = self.spi | self.ui
                s.edge(level)
                seen = s.uio_out | s.uo_out << 8
                if seen != self.last:
                    self.last = seen
                    self.out.append((now, seen))
            self.n += 1

    def load(self, x):
        w, e, n = x.lesson.words, x.e, x.lesson.words[0] & 0xFF
        see = [x.drives["own"][0] if v == 4 else x.sees.get(v, 16) for v in x.lesson.see]
        self.write(R.BANK_BASE + R.STORE_WORDS * e, w[10:10 + n])
        self.write(R.eng(e, R.E_START), [0, *w[1:7], R.lane_in(*see[:2]), R.lane_in(*see[2:]), w[7] >> 4 & 15])
        self.write(R.eng(e, R.E_PC), w[7] & 15)
        for pin, lane in x.drives.values():
            self.write(R.glob(R.G_PINSEL) + pin, R.pinsel(e, lane))
        if x.p.dir != "rx":
            words = x.lesson.send(x.answer if x.p.dir == "both" else x.bits)
            self.write(R.SRAM_BASE + WORDS + 16 * e, words)
            self.write(R.glob(FEED + 4 * e + 1), [WORDS + 16 * e, len(words)])
            self.write(R.glob(FEED + 4 * e), RUN | e)


def sends(x):
    """When a sending program that is started at 0 makes its first and its last edge, in clocks: found by letting it send"""
    b = Group([x])
    b.load(x)
    b.clock(200)
    b.write(R.glob(R.G_CTRL), 1 << x.e)
    t = b.ns
    b.clock(int((8 + 2 * x.p.width) * x.p.period / CLOCK_NS + 1.5 * x.long / CLOCK_NS + 600 + 20 * x.lesson.tick))
    pins = [pin for w, (pin, _) in x.drives.items() if w != "own"]
    edges = [u for (_, was), (u, now) in zip(b.out, b.out[1:]) if u > t and any((was ^ now) >> pin & 1 for pin in pins)]
    return ((edges[0] - t) / CLOCK_NS, (edges[-1] - t) / CLOCK_NS) if edges else (0, 0)


def play(lanes, only=None, spoil=None):
    """Runs a group, or one lane of it alone at the very same times. `spoil`: a pulse on this lane's wires gets lost.
    Returns for each lane (what is wrong or None, what the chip did)"""
    r = random.Random(lanes[0].p.name + " start")
    busy = [x for x in lanes if x.lesson and only in (None, x.e)]
    for x in lanes:
        if x.lesson and x.p.dir == "tx" and not hasattr(x, "edges"):
            x.edges = sends(x)
    senders = {x.e: x for x in lanes if x.lesson and x.p.dir == "tx"}
    b = Group(lanes)
    for x in lanes:                                             # every wire rests, also the ones of the lanes that are left out
        for w, pin in x.sees.items():
            b.plan.append((0, pin, x.p.rest[w]))
    b.clock(4)
    start = [r.uniform(0, 1) for _ in lanes]
    for x in lanes:                                             # a lane alone differs from its group in one thing only: the others are not started
        if x.lesson:
            b.load(x)
    # `meet` is a moment, in clocks after the start, that lies in all four messages: in the middle of what the chip sends, anywhere
    # in the middle part of what it hears
    meet = max([sum(x.edges) / 2 for x in senders.values()] + [0.8 * x.long / CLOCK_NS + 20 for x in lanes if x.p.dir != "tx"])
    b.write(R.SRAM_BASE, starter({e: meet - sum(x.edges) / 2 for e, x in senders.items()}, [x.e for x in busy]))
    b.clock(200)
    since = b.ns
    b.write(R.glob(R.G_CTRL), 0x100 | sum(1 << x.e for x in busy if x.e not in senders))
    begin = b.ns
    for x in busy:
        after = begin + meet * CLOCK_NS - (0.2 + 0.6 * start[x.e]) * x.long
        edges, was = x.wave, list(x.p.rest)
        x.span = after, after + x.long
        for t, now in edges:
            for w, pin in x.sees.items():
                if now[w] != was[w]:
                    b.plan.append((after + t, pin, now[w]))
            was = now
        if x.e == spoil and x.p.dir == "rx":
            pin = x.sees[1 if x.p.lanes > 1 else 0]
            mine = [i for i, (_, p, _) in enumerate(b.plan) if p == pin]
            k = r.randrange(len(mine) - 1)
            for i in sorted(mine[k:k + 2], reverse=True):
                del b.plan[i]
    b.plan.sort(key=lambda z: z[0])
    tail = max([0] + [(8 + 2 * x.p.width) * x.p.period + 1.5 * x.long + 600 * CLOCK_NS + 20 * x.lesson.tick * CLOCK_NS for x in busy])
    b.clock(int(meet + tail / CLOCK_NS) + 100)
    out = []
    for x in lanes:
        if x not in busy:
            out.append((x.why, None))
            continue
        out.append(judge(b, x, since, x.e == spoil))
    return out


def judge(b, x, since, spoiled):
    p, words, why, waves = x.p, [], None, None
    if p.dir != "tx":
        most = x.lesson.listen or 99
        while len(words) < most and b.read(R.eng(x.e, R.E_STATUS)) & 0x20:
            words.append(b.read(R.eng(x.e, R.E_RXFIFO)))
        got = x.lesson.got(words)
        if got != x.bits:
            why = "read: " + (f"{len(got)} bits, want {len(x.bits)}" if len(got) != len(x.bits) else "wrong bits")
    if p.dir != "rx":
        before = [v for t, v in b.out if t <= since][-1]
        waves = []
        for w in (1, 2, 3):
            pin = x.drives.get(w, (None,))[0]
            wave, last = [], before >> pin & 1 if pin is not None else 0
            waves.append(wave)
            first = last
            for t, v in b.out if pin is not None else ():
                if t > since and v >> pin & 1 != last:
                    last ^= 1
                    wave.append((t - since, last))
            if p.lanes > 1 and w != 2:
                wave.insert(0, (0.0, first))
            elif first != p.rest[w - 1]:
                why = why or "not at rest before the message"
        edges = waves[1 if p.lanes > 1 else 0]
        if p.dir == "tx" and edges:
            x.span = since + edges[0][0], since + edges[-1][0]
        if spoiled:
            k = int(len(edges) > 2)
            del edges[k:k + 2]
        why = why or (lambda bad: bad and "sent: " + bad)(p.judge(x.answer if p.dir == "both" else x.bits, *waves))
    return why, (words, waves and [[(round(2 * t / CLOCK_NS), v) for t, v in w] for w in waves])


def together(lanes):
    """Was there a moment when all four messages were on the wires?"""
    return all(x.lesson for x in lanes) and max(x.span[0] for x in lanes) < min(x.span[1] for x in lanes)


def draw(seed, i, shortest):
    """Group i: four protocols from the first 960 of its own list"""
    r = random.Random(f"{seed}/{i}")
    lanes = [Lane(Protocol(f"{seed}/{i}", r.randrange(960), shortest), e) for e in range(4)]
    wire(lanes)
    return lanes
