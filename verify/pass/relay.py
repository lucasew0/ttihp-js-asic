"""Two chips on a bench: chip A has learned a device (idea 58), chip B is blank. Raise A's pass pin and A puts the lesson out on one wire into B;
B then speaks the device, having never seen it. No computer. See pass.py for the chip, reference.py for the waveform it makes."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "teach"), os.path.join(HERE, "..")]

import pass_fw as P                     # noqa: E402  (pass is a keyword; see loader below)
from plug import R, Socket        # noqa: E402
from lesson import Lesson               # noqa: E402
from lib.board import CLOCK_NS          # noqa: E402

GO = R.uio(4)
OUT = R.uio(5)
UNIT = P.UNIT


class Teacher(Socket):
    """A chip that can also hand on what it learned, on uio5, when uio4 is raised."""

    def __init__(self):
        super().__init__()
        self.names = P.start(self)      # re-flash with the teacher firmware
        self.go = False
        self.emit = []                  # (ns, level) driven on uio5
        self.every_clock.append(self._pass)

    def _pass(self, s):
        if self.go:
            s.uio_in |= 1 << GO
        else:
            s.uio_in &= ~(1 << GO)
        lvl = (s.uio_out >> OUT & 1) if (s.uio_oe >> OUT & 1) else 0
        if not self.emit or self.emit[-1][1] != lvl:
            self.emit.append((self.ns, lvl))

    def words(self):
        end = self.read(R.SRAM_BASE + self.names["END"])
        buf = P.teach_ports()["BUF"]
        return self.read(R.SRAM_BASE + buf, end)

    def cells(self, clocks):
        """The uio5 waveform sampled once per UNIT, as one-unit cells."""
        start = self.emit[0][0]
        lvl, out, j = 0, [], 0
        edges = self.emit
        for k in range(clocks // UNIT):
            t = start + (k + 0.5) * UNIT * CLOCK_NS
            while j < len(edges) and edges[j][0] <= t:
                lvl = edges[j][1]
                j += 1
            out.append(lvl)
        return out


def trim(cells):
    """Drop leading and trailing lows, so two cell lists can be lined up at the first high."""
    lo = next((i for i, v in enumerate(cells) if v), len(cells))
    hi = next((i for i in range(len(cells) - 1, -1, -1) if cells[i]), -1)
    return cells[lo:hi + 1]


def hand_on(t, cap=240000):
    """Press the pass pin of chip t and return the edge list it drives on uio5, cut at the lesson's end."""
    t.emit = []
    t.go = True
    t.clock(4)
    n, prev = 0, -1
    while n < cap:
        t.clock(20000)
        n += 20000
        if t.read(R.SRAM_BASE + t.names["NPACK"]) and len(t.emit) == prev:
            break
        prev = len(t.emit)
    e = t.emit
    s = next(i for i in range(len(e)) if e[i][1] == 1)
    u = UNIT * CLOCK_NS
    t0 = e[s][0] - 6 * u                                  # six lead lows before the first high
    raw = [(x - t0, lvl) for x, lvl in e if x >= t0]
    end = len(raw) - 1                                   # the lesson ends at the first long low; the rest is the pin being let go
    for i in range(1, len(raw)):
        if raw[i - 1][1] == 0 and raw[i][0] - raw[i - 1][0] > 8 * u:
            end = i - 1
            break
    return raw[:end + 1]


def teacher_wave(seed, kind="hand", span=(100, 1000), cap=240000):
    """Teach chip A a made-up device, press its pass pin, and return (protocol, lesson, the edge list A drove on uio5)."""
    from made_up import Protocol
    t = Teacher()
    p = Protocol(kind, seed, span)
    les = Lesson(p)
    t.teach(les.words, p.rest)
    return p, les, hand_on(t, cap)


def next_in_row(p, wave):
    """A chip that learns from that waveform and then teaches: the waveform it drives in turn."""
    return hand_on(blank_learns(p, wave, Teacher()))


def blank_learns(p, wave, b=None):
    """A fresh chip taught only by that waveform on W0, exactly as a device would teach it (idea 58)."""
    b = b or Socket()
    b.allowed = 0xE
    b.play([(t, (v, 0, 0)) for t, v in wave], 3 * p.period)   # the lesson rides on W0, as from a device
    b.clock(int(40000 / CLOCK_NS))
    b.play([(0, p.rest)])                                     # let the wires settle at the protocol's rest before it speaks
    b.clock(50)
    return b


def matches_lesson(les, wave):
    """True if the edges A drove are, unit for unit, the lesson idea 58 would put on the wire (lesson.pulses)."""
    from lesson import pulses
    u = UNIT * CLOCK_NS
    want, _ = pulses(les.words)

    def norm(edges):
        edges = [(x, l) for x, l in edges]
        fh = next(i for i, (x, l) in enumerate(edges) if l == 1)
        base = edges[fh][0]
        return [(round((x - base) / u, 1), l) for x, l in edges[fh:]]
    return norm(wave) == norm(want)
