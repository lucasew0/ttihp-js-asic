"""Two chips on three wires with pull-ups, each with its own crystal; somebody may sit in between."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import format as fmt  # noqa: E402
from never import FAST, SLOT, R, image  # noqa: E402
from design import CHIP, TOP  # noqa: E402
from lib.board import Board  # noqa: E402

KEYS = [0x1918, 0x1110, 0x0908, 0x0100], [0x0B0A, 0x3130, 0x2928, 0x7776]


class End(Board):
    """A chip whose clocks also run the rest of the link"""
    link = None

    def clock(self, n=1):
        if self.link:
            self.link.run(n)
        else:
            super().clock(n)

    def load(self, *a, **k):
        ram, spare, self.names, self.size = image(*a, **k)
        self.write(R.SRAM_BASE, ram)
        self.write(0x4040, spare)
        self.write(R.eng(3, R.E_START), [16 + 0])
        self.write(R.eng(3, R.E_DIV_INT), [4])
        self.write(R.eng(3, R.E_LANEIN0), [R.lane_in(R.uio(0), R.uio(1)), R.lane_in(R.uio(2))])
        self.write(0x4000 + 13, [spare[-1]])                    # the halt behind the longest listener

    def go(self):
        self.write(R.glob(R.G_CTRL), 0x100 | 0x800 * FAST)

    def var(self, name):
        return self.read(R.SRAM_BASE + self.names[name])

    def say(self, word):
        """True if there was room"""
        if self.read(R.glob(R.MBOX_STAT)) & 7 > 3:
            return False
        self.write(R.glob(R.MBOX), word)
        return True

    def heard(self):
        out = []
        while self.read(R.glob(R.MBOX_STAT)) & 0x80:
            out.append(self.read(R.glob(R.MBOX)))
        return out


class Link:
    def __init__(self, keys=KEYS, keys_b=None, slot=0, ahead=64, ppm=0, fixed=None, between=None):
        """`ahead`: how many slots later than the master's first the slave begins to wait. `ppm`: how much faster the slave's crystal is.
        `between(clock, level)`: what master and slave see instead of the three wires, two numbers."""
        self.keys = keys
        self.a, self.b = End(CHIP, TOP, uio_in=0xFF, ena=1), End(CHIP, TOP, uio_in=0xFF, ena=1)
        self.n, self.fights, self.wave, self.level = 0, 0, [(0, 7)], 7
        self.skip, self.debt, self.between = ppm / 1e6, 0.0, between
        self.a.load(*keys, False, slot, fixed=fixed)
        self.b.load(*(keys_b or keys), True, slot + ahead, camp=True, fixed=fixed)
        self.a.link = self.b.link = self
        self.b.go()
        self.a.go()
        self.begin = self.n

    def run(self, n):
        a, b = self.a, self.b
        sa, sb = a.sim, b.sim
        ga, gb = sa._get, sb._get
        oa, ea, ob, eb = ga["uio_out"], ga["uio_oe"], gb["uio_out"], gb["uio_oe"]
        ia, ib, ca, cb = sa._set["uio_in"], sb._set["uio_in"], sa._lib.clock_, sb._lib.clock_
        pa, pb = sa._p, sb._p
        sa.ui_in, sb.ui_in = a.spi | a.ui, b.spi | b.ui
        between = self.between
        for _ in range(n):
            x, dx, y, dy = oa(pa), ea(pa) & 7, ob(pb), eb(pb) & 7
            if dx & dy & (x ^ y):
                self.fights += 1
            level = (x | ~dx) & (y | ~dy) & 7
            if level != self.level:
                self.level = level
                self.wave.append((self.n, level))
            la, lb = between(self.n, level) if between else (level, level)
            ia(pa, 0xF8 | la)
            ib(pb, 0xF8 | lb)
            ca(pa)
            self.debt += self.skip
            if self.debt < 1 and self.debt > -1:
                cb(pb)
            elif self.debt >= 1:
                cb(pb)
                cb(pb)
                self.debt -= 1
            else:
                self.debt += 1
            self.n += 1

    def slots(self, k=1):
        self.run(k * SLOT)


def split(wave, since=0):
    """The recording cut at the marks: [(clock of the mark, [(clock, wire, level)])]. A mark is all wires low after 2,000 clocks of rest."""
    out, last, before = [], -10 ** 9, 7
    for t, v in wave:
        if t < since:
            before = v
            continue
        if v == 0 and t - last > 2000:
            out.append((t, []))
        if out:
            out[-1][1].extend((t, w, v >> w & 1) for w in range(3) if (v ^ before) >> w & 1)
        last, before = t, v
    return out


class Alone:
    """The slave by itself; the master, or whoever says so, is a waveform. Much faster than two chips."""
    def __init__(self, keys=KEYS, slot=0, fixed=None, believe=False):
        """`believe`: control, a slave that does not look at the tag"""
        self.b = b = End(CHIP, TOP, uio_in=0xFF, ena=1)
        self.key, self.fixed, self.n, self.slot = fmt.Key(*keys), fixed and fmt.describe(*fixed), 0, slot
        self.heard = []
        b.load(*keys, True, slot, camp=True, fixed=fixed, believe=believe)
        b.go()
        b.sim.uio_in = 0xFF
        b.sim.clocks(14336)                                 # it works out its first format and waits for silence

    def formats(self, slot):
        return self.fixed or self.key.formats(slot)

    def play(self, wave=(), look=False):
        """A slot of the master with this waveform (clocks from the mark), and the slave's slot after it: (accepted?, the words that the engine
        has read, if somebody looks)"""
        b, s, now, level, words = self.b, self.b.sim, 0, 7, None
        for t, w, v in sorted(wave, key=lambda e: e[0]):
            if t > now:
                s.uio_in = 0xF8 | level
                s.clocks(t - now)
                now = t
            level = level & ~(1 << w) | v << w
        s.uio_in = 0xF8 | level
        end, wait = (3800, 3200) if FAST else (5000, SLOT)
        s.clocks(end - now)
        s.uio_in = 0xFF
        if look:
            state, n = s.snapshot(), b.n
            b.write(R.glob(R.G_CTRL), 0x200)                    # or the firmware takes them before the host has
            words = [b.read(R.eng(0, R.E_RXFIFO)) for _ in range(b.read(R.eng(0, R.E_STATUS)) >> 11 & 7)]
            s.restore(state)
            b.n = n
        s.clocks(wait)
        n = b.n
        good = b.var("MISS") == 0
        self.heard += b.heard()
        s.clocks(2 * SLOT - end - wait - (b.n - n))
        self.slot += 2
        return good, words

    def real(self, header=0, word=0, slot=None):
        """What the master would send"""
        n = self.slot if slot is None else slot
        return fmt.draw(self.formats(n)[0], self.key.seal(n, header, word))
