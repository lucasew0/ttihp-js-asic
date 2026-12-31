"""A second protocol beside a finished program that nobody has touched.

  python aside/beside.py SEED 0 4 [mouse keyboard ethernet i2c]

The programs of our contest tests (USB mouse, PS/2 keyboard, Ethernet listener, I2C bus with many devices) run with their own benches. When the bench starts the first
byte-engine, bit-engine 3 gets the driver of a device that nobody has heard of (teach/), and the second byte-engine a listener of 18 words that writes down
what the device says. Everything runs twice with the same random numbers: once the second byte-engine is started, once it is not. Then

  - all wires of the finished program must be the same in both runs, clock for clock, and its bench must be content,
  - and in the first run every message of the device must have been written down."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in (".", "../fuzz", "../cores", "../errata", "../arrivals", "../partner", "../teach", "../hear", "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
import test_cores  # noqa: E402,F401  (first: it sets the paths)
from braavos.byteasm import assemble  # noqa: E402
from hear import check  # noqa: E402
from lesson import Lesson  # noqa: E402
from lib import board  # noqa: E402
from arrivals.watch import Eye  # noqa: E402
from design import CHIP, TOP  # noqa: E402
from lib.board import CLOCK_NS, R  # noqa: E402
from made_up import Protocol  # noqa: E402

E, SECOND = 3, R.glob(0xB4)                                     # its engine, its start register
OWN, STORE = R.eng(E, 0), R.BANK_BASE + 32 * E
PINS = 2, 3, 4                                                  # of ui: data, clock, second data
LISTENER = """
begin:  li   r6, NOTES
        ldi  r5, COUNT
        ldi  r4, 3
word:   waitev 0x08
        in   r2, 0x6D               ; the engine's queue
        addi r5, r5, -1
        bne  keep
again:  b    load                   ; "nop" for a driver that has to be started again after each message, before another
        out  r4, 0x60               ; word's time is over
load:   ldi  r5, COUNT
keep:   mov  r1, r3                 ; the last four words, one place after the other
        andi r1, 3
        add  r1, r6
        st   r2, [r1]
        addi r3, r3, 1
        st   r3, [r6+4]             ; and how many there were
        b    word
"""
CODE, NOTES = 18, 4                                             # words. Then one that counts


def listener(lesson, at):
    text = LISTENER.replace("again:  b    load", "again:  nop") if lesson.words[7] >> 12 else LISTENER
    return assemble(text, origin=at, consts=dict(NOTES=at + CODE, COUNT=lesson.p.count))[0]


def ranges(places):
    out = []
    for a in sorted(places):
        if out and out[-1][1] == a - 1:
            out[-1][1] = a
        else:
            out.append([a, a])
    return [f"{a:x}-{b:x}" for a, b in out]


class Lab:
    """Watches the boards that a bench makes. In the first one, as soon as its byte-engine is started, an unknown device moves in"""

    def __init__(self, p, seed, on, at, pause=20_000):
        self.at, self.log, self.end = at, at + CODE, at + CODE + NOTES
        self.p, self.on, self.pause, self.r = p, on, pause, random.Random(f"device/{seed}")
        self.lesson = Lesson(p)
        self.b, self.trace, self.said, self.heard, self.count, self.used = None, [], [], [], 0, set()
        self.level = self.pins(p.rest)

    @staticmethod
    def pins(v):
        return sum(x << pin for x, pin in zip(v, PINS))

    def move_in(self, b):
        self.b = b
        assert not any(self.at <= a <= self.end or 0x8060 <= a < 0x8080 or STORE <= a < STORE + 32 for a in self.used), f"the finished program needs that itself: {ranges(self.used)}"
        w = self.lesson.words
        n, own = w[0] & 0xFF, [R.ui(i) for i in PINS] + [31] * 5
        see = [own[w[8] >> 4 * i & 7] for i in range(4)]
        self.share(b)
        write(b, STORE, w[10:10 + n])
        write(b, OWN + R.E_START, [0, *w[1:7], R.lane_in(*see[:2]), R.lane_in(*see[2:]), w[7] >> 4 & 15])
        write(b, OWN + R.E_PC, [w[7] & 15])
        text = listener(self.lesson, self.at)
        assert len(text) == CODE
        write(b, self.at, text)
        write(b, self.end, [0])
        write(b, OWN, [1])
        write(b, SECOND, [0x8000 | self.at if self.on else self.at])
        self.plan, self.next = [], b.ns + 30_000
        self.outs = [(n, 0x7F if n == "uo_out" else 0xFFFF) for n in b.sim.__dict__["_get"] if n not in b.sim.__dict__["_set"] and n != "miso"]
        self.ram = Eye(b.sim, lambda: board.Board(CHIP, TOP, uio_in=0xFF, ena=1)).ram
        b.every_clock.append(self.step)

    def share(self, b):
        """The bench may set the other inputs whenever it likes, ours stay as the device wants them"""
        lab, own = self, sum(1 << pin for pin in PINS)

        class Shared(type(b)):
            @property
            def ui(self):
                return self.others & ~own | lab.level

            @ui.setter
            def ui(self, v):
                self.others = v
        b.others = b.__dict__.pop("ui")
        b.__class__ = Shared

    def step(self, s):
        b = self.b
        now = b.ns
        if not self.plan and now >= self.next and self.r is not None:
            m, t = self.p.message(self.r), now + self.r.uniform(100, 60_000)
            self.said.append(m)
            self.plan = [(t + max(0, x), self.pins(v)) for x, v in self.p.wave(m, self.r)]
            self.over = self.plan[-1][0] + (2 * self.p.period * (1 + self.p.width) if self.p.lanes == 1 else 0)
        while self.plan and self.plan[0][0] <= now:
            self.level = self.plan.pop(0)[1]
            if not self.plan:
                self.next = self.over + max(self.pause, 3 * self.p.period)
        if self.ram[self.end] != self.count:
            self.heard.append(self.ram[self.log + self.count % NOTES])
            self.count = self.ram[self.end]
        out = tuple(getattr(s, n) & m for n, m in self.outs)
        if not self.trace or self.trace[-1][1] != out:
            self.trace.append((b.n, out))

    def result(self):
        """(the wires, how many messages, what is wrong with them)"""
        b, p = self.b, self.p
        trace, self.trace = self.trace, []
        while self.plan:
            b.clock(50)
        self.r = None
        b.clock(int(max(20_000, 3 * p.period) / CLOCK_NS) + 600)
        if not self.on:
            return trace, len(self.said), None
        got = [self.lesson.got(self.heard[k:k + p.count]) for k in range(0, len(self.heard), p.count)]
        if got != self.said:
            return trace, len(self.said), f"{len(got)} messages, not {len(self.said)}" if len(got) != len(self.said) else "a wrong message"
        return trace, len(self.said), None


lab = None
write, init, hosts, read = board.Board.write, board.Board.__init__, board.Host.write, board.Board.read


async def noted(self, addr, words):
    """Every write of a bench comes through here"""
    many = words if isinstance(words, (list, tuple)) else [words]
    if lab and not lab.b and not getattr(self, "quiet", False):
        if addr <= R.glob(R.G_CTRL) < addr + len(many) and many[R.glob(R.G_CTRL) - addr] & 0x100:
            self.quiet = True
            lab.move_in(self.board)
            self.quiet = False
        else:
            lab.used |= {addr + k for k, x in enumerate(many) if x or addr >= 0x4000}
    return await hosts(self, addr, words)


board.Host.write = noted


# ------------------------------------------------------------------------------------------------------------------------------ the finished programs
def mouse(seed):
    import moves
    *_, wrong = moves.trial(seed, 0, movements=15)
    return wrong


def keyboard(seed):
    import keys
    *_, wrong = keys.trial(seed, 0, keys=4)
    return wrong


def ethernet(seed):
    from kind.kind import eth_listen
    return None if eth_listen(int(seed.split("/")[1]), jitter=7, ppm=200, gap_us=4.7) else "a frame is missing"


def i2c(seed):
    from crowd import study
    from crowd.bus import scaled
    return study.run(seed, scaled(1), how_many=5)


LAST = 0x200 - CODE - NOTES - 1                                 # the last words of the memory. The mouse keeps the report there, but it has 23 words left in front of that
JOBS = dict(mouse=(mouse, 500 - CODE - NOTES - 1), keyboard=(keyboard, LAST), ethernet=(ethernet, LAST), i2c=(i2c, LAST))     # what, and where the second program goes


def device(seed, i):
    """The i-th protocol in which a device talks, without those of which the proof (hear/) says that their driver can mishear them, and without
    those that are started again after each message and leave less than 60 clocks a word for it: the second engine may come too late"""
    k = 16 * (i // 7) + i % 7
    while True:
        p = Protocol(seed, k)
        soon = Lesson(p).words[7] >> 12 and p.width * p.pulse < 60 * CLOCK_NS
        if not soon and check(p, Lesson(p), limit=5).word != "refuted":
            return p
        seed += "+"


def trial(job, seed, i):
    """(device, messages, what is wrong)"""
    global lab
    p, wires = device(seed, i), []
    for on in (True, False):
        lab = Lab(p, f"{seed}/{i}", on, JOBS[job][1])
        try:
            bad = JOBS[job][0](f"{seed}/{i}")
            assert lab.b, "the byte-engine never started"
            b, (trace, n, wrong) = lab.b, lab.result()
        finally:
            lab = None
        wires.append(trace)
        if bad or wrong:
            return p, n, f"{job}: {bad}, device: {wrong}, second {'on' if on else 'off'} {hex(read(b, SECOND))}"
    if wires[0] != wires[1]:
        k = next((k for k, (x, y) in enumerate(zip(*wires)) if x != y), -1)
        return p, n, f"the wires differ from clock {wires[0][k][0]} on"
    return p, n, None


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for i in range(a, b):
        for job in sys.argv[4:] or JOBS:
            p, n, wrong = trial(job, seed, i)
            print(f"{job:8} beside {p.name} {p.family} {p.count} x {p.width} bits, {p.pulse:.0f} ns:", wrong or f"the same wires, {n} messages right", flush=True)
