"""The fields that check.py left in TODO or took as covered: each shown on the chip with a short bit- or byte-engine
program and levels at the pins, and read back over the host port. Every check works out what it expects on its own."""

from check import board, pc_of, route, running
from braavos import regs as R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm

DIV = 16
E = R.eng


def status(b, e=0):
    return b.read(E(e, R.E_STATUS))


def halted(b, text, e=0, **k):
    """Run a program that ends by itself."""
    b.setup_engine(e, assemble(text), div=k.pop("div", 1), **k)
    b.write(E(e, R.E_CTRL), [1])
    b.clock(300)


def rx_words(b, e=0):
    out = []
    while status(b, e) >> 5 & 1:
        out.append(b.read(E(e, R.E_RXFIFO)))
    return out


def take(levels, n, dec=True, **k):
    """One level of uio0 per tick, the first after uio1 has risen; `n` INs and then a halt (Manchester: two levels an IN)."""
    text = "wait rise l1\n" + "\n".join("in l0%s" % (" dec" if dec else "") for _ in range(n)) + "\nhalt"
    b = k.pop("b", None) or board()
    e, pin, clock = k.pop("e", 0), k.pop("pin", 0), k.pop("clock", 1)
    k.setdefault("lanein0", R.lane_in(pin, clock))
    b.setup_engine(e, assemble(text), div=DIV, **k)
    b.sim.uio_in = levels[0] << pin
    b.write(E(e, R.E_CTRL), [1])
    b.clock(200)
    b.sim.uio_in = levels[0] << pin | 1 << clock
    b.clock(DIV // 2)
    for v in levels:
        b.sim.uio_in = 1 << clock | v << pin
        b.clock(DIV)
    b.clock(300)
    assert running(b, e) == 0, "the receiver has not ended"
    return b


def bits(word, n, lsb):
    return [word >> (i if lsb else n - 1 - i) & 1 for i in range(n)]


def number(b, lsb):
    return sum(v << (i if lsb else len(b) - 1 - i) for i, v in enumerate(b))


def send(words, n, div=DIV, **k):
    """uio_out on every clock while an engine sends what is in its queue, one bit a tick, for `n` ticks and more."""
    b = board()
    k.setdefault("lanecfg", R.lane_cfg({i: {"oe"} for i in range(4)}))
    for i in range(4):
        route(b, i, 0, i)
    prog = assemble("pull block\nout l0 tsr")
    prog.wrap_target = 1
    b.setup_engine(0, prog, div=div, **k)
    b.write(E(0, R.E_PC), [1])
    for w in words:
        b.write(E(0, R.E_TXFIFO), [w])
    trace = []
    b.every_clock.append(lambda s: trace.append(s.uio_out))
    b.write(E(0, R.E_CTRL), [1])
    b.clock(n * div + 600)
    b.every_clock.pop()
    return b, trace


def sample(wave, n, pin=0, div=DIV, idle=1):
    """n ticks beginning with the first change of the pin away from `idle`, taken in the middle."""
    w = [v >> pin & 1 for v in wave]
    first = next(i for i, v in enumerate(w) if v != idle)
    return [w[first + div // 2 + i * div] for i in range(n)]


# ---- SHIFT, TXFIFO, RXFIFO, STATUS ----

def shift_tx():
    """TX_BITS, TX_LSB, AUTOPULL and that the word in the queue is the word on the wire."""
    good = True
    for n, lsb in ((8, 1), (8, 0), (5, 0), (5, 1), (0, 0), (0, 1)):
        m = n or 16
        words = [0x5A96 & (1 << m) - 1, 0x0F31 & (1 << m) - 1]
        want = sum((bits(w, m, lsb) for w in words), [])
        skip = want.index(0)                             # the line rests high: it begins with the first 0
        _, wave = send(words, 2 * m, shift=R.shift_cfg(n, 8, lsb, True, True, True))
        good &= sample(wave, 2 * m - skip) == want[skip:]
    return good


def autopull_off():
    """Without AUTOPULL the second word stays in the queue."""
    left = []
    for auto in (True, False):
        b, _ = send([0x5A, 0x31], 40, shift=R.shift_cfg(8, 8, True, True, auto, True))
        left.append(status(b) >> 8 & 7)
    return left == [0, 1]


def shift_rx():
    """RX_BITS, RX_LSB, AUTOPUSH, RXFIFO.DATA, STATUS.RX_READY and RX_LEVEL."""
    good = True
    for n, lsb in ((8, 1), (8, 0), (5, 0), (5, 1), (0, 0), (0, 1)):
        m = n or 16
        words = [0x5A96 & (1 << m) - 1, 0x0F31 & (1 << m) - 1][:1 if m == 16 else 2]
        line = sum((bits(w, m, lsb) for w in words), [])
        b = take(line, len(line), shift=R.shift_cfg(8, n, True, lsb, True, True))
        s = status(b)
        good &= s >> 5 & 1 == 1 and s >> 11 & 7 == len(words) and rx_words(b) == words
        s = status(b)
        good &= s >> 5 & 1 == 0 and s >> 11 & 7 == 0
    return good


def autopush_off():
    """Without AUTOPUSH nothing is handed over, and Y.RX_COUNT shows how many bits wait."""
    b = take([1, 0, 1, 1, 0, 0, 1, 0, 1, 1], 10, shift=R.shift_cfg(8, 8, True, True, True, False))
    c = take([1, 0, 1, 1, 0, 0, 1, 0, 1, 1], 10, shift=R.shift_cfg(8, 8, True, True, True, True))
    count = [b2.read(E(0, R.E_YCNT)) & 31 for b2 in (b, c)]
    return status(b) >> 5 & 1 == 0 and count == [10, 2] and rx_words(c) == [0x4D]


def counters():
    """PC.X, Y.Y and the instruction that PC shows; RX_COUNT back to 0 after a push and after a clear."""
    b = board()
    halted(b, "ld x 200\nld y 77\nnop\na: jmp a\nnop\nnop")
    x, y, pc = b.read(E(0, R.E_PC)) >> 8, b.read(E(0, R.E_YCNT)) >> 8, pc_of(b)
    halted(b, "ld x 3\na: jmp x-- a\nld y 9\njmp y-- b\nb: halt")
    good = (x, y, pc) == (200, 77, 3) and b.read(E(0, R.E_PC)) >> 8 == 0 and b.read(E(0, R.E_YCNT)) >> 8 == 8
    for end, n in (("nop", 3), ("push", 0), ("clr rx", 0)):
        b = board()
        halted(b, "in l0\nin l0\nin l0\n%s\nhalt" % end)
        good &= b.read(E(0, R.E_YCNT)) & 31 == n
    return good


# ---- CODE ----

def coded(data, code, thomas=False, last=1):
    """The line of a textbook sender: one level a tick (two a bit for Manchester)."""
    out = []
    for d in data:
        if code == "nrzi":
            last = last if d else 1 - last
            out.append(last)
        elif code == "manchester":
            first = d if thomas else 1 - d               # IEEE 802.3: a one rises in the middle
            out += [first, 1 - first]
        else:
            out.append(d)
    return out


def stuffed(data, n, ones):
    """CAN: a bit of the other level after n equal ones. USB: a zero after n ones. The counting begins with level 0."""
    out, run, last = [], 0, 0
    for d in data:
        if run == n:
            s = 0 if ones else 1 - last
            out.append(s)
            run = (0 if ones else 1)
            last = s
        out.append(d)
        run = (run + 1 if d else 0) if ones else (run + 1 if d == last else 1)
        last = d
    return out


DATA = [0, 1, 1, 0, 1, 0, 0, 0, 1, 1, 1, 0, 1, 1, 0, 1]
LONG = [0, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 1]


def code_tx():
    good = True
    for c, t in (("raw", 0), ("nrzi", 0), ("manchester", 0), ("manchester", 1)):
        want = coded(DATA, c, t)
        skip = want.index(0)
        _, wave = send([number(DATA, True)], len(want), shift=R.shift_cfg(0), code=R.code_cfg(tx=c, manchester_thomas=bool(t)))
        good &= sample(wave, len(want) - skip) == want[skip:]
    return good


def code_rx():
    good = True
    for c, t in (("raw", 0), ("nrzi", 0), ("manchester", 0), ("manchester", 1)):
        b = take(coded(DATA, c, t), 16, shift=R.shift_cfg(8, 0), code=R.code_cfg(rx=c, manchester_thomas=bool(t)))
        good &= rx_words(b) == [number(DATA, True)]
    return good


def stuff_tx():
    good = True
    for n, ones in ((5, False), (3, False), (6, True), (2, True)):
        for on in (True, False):
            want = stuffed(LONG, n, ones) if on else LONG
            skip = want.index(0)
            _, wave = send([number(LONG, True)], len(want), shift=R.shift_cfg(0),
                           code=R.code_cfg(stuff_n=n, ones_only=ones, tx_stuff=on))
            good &= sample(wave, len(want) - skip) == want[skip:]
    return good


def stuff_rx():
    good = True
    for n, ones in ((5, False), (3, False), (6, True), (2, True)):
        for on in (True, False):
            line = stuffed(LONG, n, ones) + [0, 0]
            b = take(line, 16, shift=R.shift_cfg(8, 0), code=R.code_cfg(stuff_n=n, ones_only=ones, rx_destuff=on))
            good &= rx_words(b) == [number((LONG if on else line)[:16], True)]
    return good


def mode_changes_stuffing():
    """The MODE instruction writes TX_STUFF and RX_DESTUFF too."""
    seen = []
    for m in ("txstuff", "rxdestuff", "txstuff rxdestuff", ""):
        b = board()
        halted(b, "mode %s\nhalt" % m, code=R.code_cfg(tx_stuff=True, rx_destuff=True))
        seen.append(b.read(E(0, R.E_CODE)) >> 8 & 3)
    return seen == [1, 2, 3, 0]


def after_edge(code, sscfg=0, lane=0, at=(37, 51, 70)):
    """Clocks from an edge at uio[lane] to the next toggle of an output that toggles once a tick of 200 clocks."""
    out = []
    for phase in at:
        b = board()
        route(b, 7, 0, 3)
        p = assemble("out l3 1\nout l3 0")
        b.setup_engine(0, p, div=200, code=code, sscfg=sscfg, lanecfg=R.lane_cfg({3: {"oe"}}), lanein0=R.lane_in(0, 1),
                       lanein1=R.lane_in(2, 3))
        b.sim.uio_in = 0
        b.write(E(0, R.E_CTRL), [1])
        get = lambda: b.sim.uio_out >> 7 & 1
        v = get()
        b.until(lambda s: get() != v, 1000)
        b.clock(phase)
        v = get()
        b.sim.uio_in = 1 << lane
        n = b.n
        b.until(lambda s: get() != v, 1000)
        out.append(b.n - n)
    return out


def dpll():
    """DPLL, DPLL_LANE and SSCFG.DPLL_HALF: the next tick comes a fixed time after the edge, a tick or half a tick;
    without DPLL, or at an edge of another lane, it comes when it was due."""
    free, good = after_edge(0), True
    good &= [a + p for a, p in zip(free, (37, 51, 70))] == [200] * 3
    for lane in range(4):
        on = R.code_cfg(dpll=True, dpll_lane=lane)
        for half, want in ((0, 200), (R.SS_DPLL_HALF, 100)):
            got = after_edge(on, half, lane)
            good &= len(set(got)) == 1 and want <= got[0] <= want + 4        # two synchronising flops and the edge itself
            good &= after_edge(on, half, (lane + 1) % 4) == free
    return good


def div_frac():
    """FRACTION: 1/256 clock a tick on top; 256 ticks of 5 and f/256 clocks take 1280 + f clocks."""
    good = True
    for f in (0, 1, 64, 77, 255):
        b = board()
        route(b, 0, 0, 0)
        b.setup_engine(0, assemble("out l0 1\nout l0 0"), div=5, frac=f, lanecfg=R.lane_cfg({0: {"oe"}}))
        b.write(E(0, R.E_CTRL), [1])
        rises, prev = [], 1
        for _ in range(3000):
            b.clock()
            v = b.sim.uio_out & 1
            if v and not prev:
                rises.append(b.n)
            prev = v
        good &= len(rises) > 128 and rises[128] - rises[0] == 1280 + f
    return good


# ---- lanes and pins ----

def every_lane(engines=(0, 1, 2, 3)):
    """LANECFG of each lane: open drain, inverted output, inverted input, output enable, seen at a pin of its own."""
    good = True
    for e in engines:
        for n in range(4):
            for cfg in range(16):
                for level in (0, 1):
                    b = board()
                    for i in range(4):
                        route(b, i, e, i)
                    b.write(E(e, R.E_PC), [level << n | (0xF & ~(1 << n)) * (1 - level)])
                    b.write(E(e, R.E_LANECFG), [cfg << 4 * n])
                    b.clock(3)
                    od, inv, oe = cfg & 1, cfg >> 1 & 1, cfg >> 3 & 1
                    want_oe, want = (1 - level, 0) if od else (oe, level ^ inv)
                    good &= b.sim.uio_oe >> n & 1 == want_oe and (not want_oe or b.sim.uio_out >> n & 1 == want)
                    good &= b.sim.uio_oe & 0xF & ~(1 << n) == 0
                if level and not good:
                    return False
            for inv in (0, 1):
                for v in (0, 1):
                    b = board()
                    b.sim.uio_in = v << n | (1 - v) * (0xF & ~(1 << n))
                    sel = R.lane_in(0, 1), R.lane_in(2, 3)
                    halted(b, "jmp pin l%d hi\nld x 1\nhalt\nhi: ld x 2\nhalt" % n, e=e, lanecfg=(4 * inv) << 4 * n, lanein0=sel[0], lanein1=sel[1])
                    good &= b.read(E(e, R.E_PC)) >> 8 == 1 + (v ^ inv)
    return good


def every_input():
    """LANEIN: each lane with each of its sources, by one that differs from all the others."""
    good = True
    for n in range(4):
        for src in [*range(14), *range(16, 21)]:
            for v in (0, 1):
                b = board()
                others = 1 - v
                b.sim.uio_in = 255 * others if src > 7 else (255 * others) ^ 1 << src
                b.ui = 31 * others if src < 16 else (31 * others) ^ 1 << src - 16
                for p in range(8, 14):                       # a pin that is enabled but not driven is high
                    level = v if p == src else others
                    if level:
                        b.write(R.glob(R.G_PINSEL) + p, [R.pinsel(3, 0)])
                # the lanes under test belong to engine 0, the levels at uo to engine 3 (not driven)
                sel = [0, 0, 0, 0]
                sel[n] = src
                halted(b, "jmp pin l%d hi\nld x 1\nhalt\nhi: ld x 2\nhalt" % n, lanein0=R.lane_in(*sel[:2]), lanein1=R.lane_in(*sel[2:]))
                good &= b.read(E(0, R.E_PC)) >> 8 == 1 + v
    return good


def every_pin():
    """PINSEL: each pin shows the lane and the engine it names, and nothing when it is not enabled."""
    good = True
    for p in range(14):
        for e in range(4):
            for n in range(4):
                b = board()
                for k in range(4):
                    b.write(E(k, R.E_LANECFG), [0x8888])
                    b.write(E(k, R.E_PC), [1 << n if k == e else 0])
                read = lambda: ((b.sim.uio_out | b.sim.uo_out << 8) >> p & 1)
                b.write(R.glob(R.G_PINSEL) + p, [R.pinsel(e, n)])
                b.clock(3)
                one = read()
                b.write(R.glob(R.G_PINSEL) + p, [R.pinsel(e, n) & 15])
                b.clock(3)
                off = read(), b.sim.uio_oe >> p & 1 if p < 8 else 0
                b.write(R.glob(R.G_PINSEL) + p, [R.pinsel(e, n)])
                b.write(E(e, R.E_PC), [15 & ~(1 << n)])
                b.clock(3)
                good &= (one, off, read()) == (1, (0, 0), 0)
    return good


def side_set():
    """SSCFG.LANE: the lane that a side-set drives, the others stay."""
    good = True
    for n in range(4):
        for side, want in ((0, 15 & ~(1 << n)), (1, 1 << n), ("~", 15 & ~(1 << n))):
            b = board()
            b.write(E(0, R.E_PC), [0 if side == 1 else 15])
            halted(b, "nop side %s\nhalt" % side, sscfg=n)
            good &= b.read(E(0, R.E_LANES)) == want
    return good


def diff(what="tsr"):
    """SSCFG.DIFF: OUT drives the neighbour lane with the opposite level. `what`: which OUT."""
    good = True
    for n in range(4):
        for v in (0, 1):
            for on in (0, 1):
                b = board()
                b.write(E(0, R.E_PC), [(15 if what == "tsr" else 0) ^ (v << n ^ v << (n ^ 1))])
                old = b.read(E(0, R.E_LANES))
                b.write(E(0, R.E_TXFIFO), [v])
                halted(b, "pull\nout l%d %s\nhalt" % (n, "tsr" if what == "tsr" else v), shift=R.shift_cfg(1), sscfg=4 * on)
                want = old & ~(1 << n) | v << n
                if on:
                    want = want & ~(1 << (n ^ 1)) | (1 - v) << (n ^ 1)
                good &= b.read(E(0, R.E_LANES)) == want
    return good


# ---- flags ----

def status_events():
    """STATUS.REFLEX, COLLISION, ERROR, IRQ follow their events, with what must not raise them; FLAGS clears each alone."""
    od, oe = R.lane_cfg({0: {"od"}}), R.lane_cfg({0: {"oe"}})
    good = True

    def flags(text, uio=0, before=None, **k):
        b = board()
        b.sim.uio_in = uio
        if before:
            before(b)
        halted(b, text, **k)
        return b, status(b) & 15
    hit = lambda b: b.write(E(0, R.E_REFLEX), R.reflex(2, 3, 0, 1))
    one = "in l0\nin l0\nhalt"
    for text, uio, before, cfg, want in (
            (one, 0, None, {}, 0), (one, 0, hit, {}, 1), (one, 1, hit, {}, 0),
            ("set l0=1\n" + one, 0, None, dict(lanecfg=od), 2), ("set l0=1\n" + one, 0, None, dict(lanecfg=oe), 2),
            ("set l0=1\n" + one, 1, None, dict(lanecfg=od), 0), ("set l0=0\n" + one, 0, None, dict(lanecfg=od), 0),
            ("set l0=1\n" + one, 0, None, {}, 0),
            ("irq\nhalt", 0, None, {}, 8), ("nop\nhalt", 0, None, {}, 0),
            ("in l0 dec\n" * 4 + "halt", 1, None, dict(code=R.code_cfg(stuff_n=3, ones_only=True, rx_destuff=True)), 4),
            ("in l0 dec\n" * 3 + "halt", 1, None, dict(code=R.code_cfg(stuff_n=3, ones_only=True, rx_destuff=True)), 0),
            ("in l0 dec\nhalt", 1, None, dict(code=R.code_cfg(rx="manchester")), 4),
            ("push\n" * 4 + "halt", 0, None, {}, 0), ("push\n" * 5 + "halt", 0, None, {}, 4),
            ("in l0\n" * 4 + "halt", 0, None, dict(shift=R.shift_cfg(8, 1)), 0),
            ("in l0\n" * 5 + "halt", 0, None, dict(shift=R.shift_cfg(8, 1)), 4)):
        b, got = flags(text, uio, before, **cfg)
        good &= got == want
        for i in range(4):                                   # one that is not set clears nothing; the one that is, goes
            b.write(E(0, R.E_FLAGS), [1 << i])
            want &= ~(1 << i)
            good &= status(b) & 15 == want == b.read(E(0, R.E_FLAGS)) & 15
    return good


def doorbell_and_events():
    """TX_LEVEL up to four, and DOORBELL lets a waiting program go on."""
    b = board()
    b.setup_engine(0, assemble("wait doorbell\nirq\nhalt"), div=1)
    b.write(E(0, R.E_CTRL), [1])
    b.clock(50)
    before = status(b)
    b.write(E(0, R.E_FLAGS), [1 << 8])
    b.clock(50)
    return before & 0x98 == 0x10 and status(b) & 0x98 == 0x88


# ---- the reflex table ----

def reflex():
    """MATCH, MASK, COUNT, VALUE, IRQ and ENABLE of all four slots; the lowest slot wins."""
    good = True
    line = [1, 0, 1, 1, 0, 1, 0, 1]
    byte = number(line, True)
    for slot in range(4):
        for name, words, hit, value, irq in (
                ("match", (0xFF00 | byte, 0x80 | 8), 1, 0, 0), ("value", (0xFF00 | byte, 0xA0 | 8), 1, 1, 0),
                ("irq", (0xFF00 | byte, 0xC0 | 8), 1, 0, 1), ("other", (0xFF00 | byte ^ 4, 0xC0 | 8), 0, 1, 0),
                ("mask", (0xFB00 | byte & ~4, 0x80 | 8), 1, 0, 0), ("count", (0xFF00 | byte, 0x80 | 7), 0, 1, 0),
                ("count 5", (0x1F00 | byte & 31, 0x80 | 5), 1, 0, 0), ("off", (0xFF00 | byte, 0x40 | 8), 0, 1, 0)):
            b = board()
            b.write(E(0, R.E_REFLEX + 2 * slot), list(words))
            b.write(E(0, R.E_PC), [0b1011 if value else 0b1111])
            b.sim.uio_in = line[0]
            b.setup_engine(0, assemble("wait rise l1\n" + "in l0\n" * 8 + "out l2 reflex\nhalt"), div=DIV, shift=R.shift_cfg(8, 0), lanein0=R.lane_in(0, 1))
            b.write(E(0, R.E_CTRL), [1])
            b.clock(100)
            b.sim.uio_in = 2 | line[0]
            b.clock(DIV // 2)
            for v in line:
                b.sim.uio_in = 2 | v
                b.clock(DIV)
            b.clock(200)
            s = status(b)
            good &= (s & 1, b.read(E(0, R.E_LANES)) >> 2 & 1, s >> 3 & 1) == (hit, value, irq)
    return good


# ---- the whole chip ----

def gctrl_stop():
    """STOP stops exactly the engines it names, ENGINES starts exactly those, both on one clock."""
    b = board()
    for e in range(4):
        b.setup_engine(e, assemble("a: jmp a"), div=1)
    good = True
    for start in range(16):
        b.write(R.glob(R.G_CTRL), [15 << 4])
        b.clock(5)
        good &= b.read(R.glob(R.G_CTRL)) == 0
        b.write(R.glob(R.G_CTRL), [start])
        b.clock(5)
        good &= b.read(R.glob(R.G_CTRL)) == start
        for stop in (1, 2, 4, 8):
            b.write(R.glob(R.G_CTRL), [stop << 4])
            b.clock(5)
            start &= ~stop
            good &= b.read(R.glob(R.G_CTRL)) == start
    return good


def run_again():
    """RUN: writing 1 to an engine that runs changes nothing; only a halted one starts at START."""
    b = board()
    b.setup_engine(0, assemble("ld x 9\nwait doorbell\na: jmp a"), div=1)
    b.write(E(0, R.E_CTRL), [1])
    b.write(E(0, R.E_FLAGS), [1 << 8])
    b.write(E(0, R.E_FLAGS), [1 << 9])
    at = pc_of(b)
    b.write(E(0, R.E_CTRL), [1])
    b.clock(20)
    still = pc_of(b)
    b.write(E(0, R.E_CTRL), [0])
    b.write(E(0, R.E_CTRL), [1])
    b.clock(20)
    return (at, still, pc_of(b)) == (2, 2, 1)


def same_clock():
    """Two engines started by one write change their pins on the same clock."""
    b = board()
    for e in range(4):
        b.setup_engine(e, assemble("out l0 0\nhalt"), div=1, lanecfg=8)
        route(b, e, e, 0)
    seen = set()
    b.every_clock.append(lambda s: seen.add(s.uio_out & 15))
    b.write(R.glob(R.G_CTRL), [15])
    b.clock(50)
    return seen == {15, 0}


def program(b, text):
    words, _ = basm(text)
    b.write(0, words)
    b.write(R.glob(R.G_CTRL), [1 << 10])
    b.write(R.glob(R.G_CTRL), [1 << 8])
    b.clock(200)


def byte_pc():
    """BYTE_STATUS.PC shows where the byte-engine stands, BYTE_RESET brings it back to address 0."""
    b = board()
    program(b, "ldi r1, 1\nnop\nnop\nnop\nnop\nnop\nnop\nhalt")
    stat = lambda: b.read(R.glob(R.BE_STAT))
    at = stat()
    b.write(R.glob(R.G_CTRL), [1 << 10])
    b.clock(5)
    back = stat()
    b.write(R.glob(R.G_CTRL), [1 << 8])
    b.clock(200)
    return at == 8 and back == 0 and stat() == 8


def mailbox():
    """DATA goes both ways, the levels count, the waiting bits follow."""
    b = board()
    st = lambda: b.read(R.glob(R.MBOX_STAT))
    good = st() == 0
    for i in range(4):
        b.write(R.glob(R.MBOX), [100 + i])
        good &= st() == (i + 1) | 1 << 6
    program(b, "\n".join(["in r1, 0xB0\naddi r1, r1, 7\nout r1, 0xB0"] * 3) + "\nhalt")
    good &= st() == 1 | 3 << 3 | 3 << 6
    for i in range(3):
        good &= b.read(R.glob(R.MBOX)) == 107 + i and st() >> 3 & 7 == 2 - i
    return good and st() == 1 | 1 << 6


# ---- checksums ----

def textbook(data, width, poly, crc, reflect):
    """A bit-serial CRC over the bits `data`; reflected: shifts right and takes the reflected polynomial."""
    for d in data:
        if reflect:
            crc = crc >> 1 ^ (poly if (crc ^ d) & 1 else 0)
        else:
            crc = (crc << 1 ^ (poly if (crc >> width - 1 ^ d) & 1 else 0)) & (1 << width) - 1
    return crc


CRCS = ((5, 0x14, 1, 0x1F), (8, 0x07, 0, 0), (15, 0x4599, 0, 0), (16, 0x1021, 0, 0xFFFF), (16, 0xA001, 1, 0xFFFF),
        (24, 0x864CFB, 0, 0xB704CE), (32, 0xEDB88320, 1, 0xFFFFFFFF), (32, 0x04C11DB7, 0, 0xFFFFFFFF))


def unit(b, base, width, poly, reflect, init, more=0, value=None):
    value = init if value is None else value
    b.write(0x8000 + base, [width - 1 | reflect << 5 | more, poly & 0xFFFF, poly >> 16, init & 0xFFFF, init >> 16, value & 0xFFFF, value >> 16])


def value(b, base):
    lo, hi = b.read(0x8000 + base + 5, 2)
    return hi << 16 | lo


def crc_fed():
    """WIDTH, REFLECT, FEED_LSB, POLY and VALUE (both halves) in both units."""
    good = True
    for base in (R.CRC0, R.CRC1):
        for width, poly, reflect, init in CRCS:
            for lsb in (0, 1):
                b = board()
                unit(b, base, width, poly, reflect, init, lsb << 10)
                want = init
                for byte in (0x31, 0xC5):
                    b.write(0x8000 + base + 7, [byte])
                    b.clock(20)
                    want = textbook(bits(byte, 8, lsb), width, poly, want, reflect)
                good &= value(b, base) == want
    return good


def crc_tapped():
    """TAP, ENGINE, TAP_RX, and INIT loaded by CRCINIT."""
    good = True
    word = 0xB38F
    for base in (R.CRC0, R.CRC1):
        for e in range(4):
            for rx in (0, 1):
                for tap in (0, 1):
                    for who in (e, (e + 1) % 4):
                        b = board()
                        unit(b, base, 16, 0x1021, 0, 0x1D0F, tap << 6 | who << 7 | rx << 9, value=0x5555)
                        b.write(E(e, R.E_TXFIFO), [word])
                        b.sim.uio_in = 1
                        halted(b, "crcinit tx rx\npull\n" + "out l1 tsr crc\nin l0 crc\n" * 9 + "halt", e=e, shift=R.shift_cfg(0))
                        sent = [1] * 9 if rx else bits(word, 9, 1)
                        want = textbook(sent, 16, 0x1021, 0x1D0F, 0) if tap and who == e else 0x5555
                        good &= value(b, base) == want
    return good


def crc_busy():
    """BUSY is up while a fed byte goes in, as the byte-engine sees it, and down afterwards."""
    good = True
    for base in (R.CRC0, R.CRC1):
        b = board()
        program(b, "ldi r1, 0x55\nout r1, %d\nin r2, %d\nnop\nnop\nnop\nin r3, %d\nout r2, 0xB0\nout r3, 0xB0\nhalt" % (base + 7, base, base))
        first, later = b.read(R.glob(R.MBOX)) >> 15, b.read(R.glob(R.MBOX)) >> 15
        good &= (first, later) == (1, 0)
    return good


def crc_search():
    """SEARCH_ON only in the second unit: VALUE steps with zeros until it equals INIT, reads give what is left."""
    good = True
    for base in (R.CRC0, R.CRC1):
        b = board()
        start, steps = 0x1021, 37
        unit(b, base, 16, 0x1021, 0, textbook([0] * steps, 16, 0x1021, start, 0), 1 << 11, value=start)
        on = b.read(0x8000 + base) >> 11 & 1
        b.write(0x8000 + base + 7, [100])
        b.clock(120)
        left = b.read(0x8000 + base + 7)
        good &= (on, left) == ((1, 100 - steps) if base == R.CRC1 else (0, 0))
    return good


MORE = {
    "SHIFT.TX_BITS SHIFT.TX_LSB SHIFT.AUTOPULL TXFIFO.DATA": shift_tx,
    "SHIFT.AUTOPULL STATUS.TX_LEVEL": autopull_off,
    "SHIFT.RX_BITS SHIFT.RX_LSB SHIFT.AUTOPUSH RXFIFO.DATA STATUS.RX_READY STATUS.RX_LEVEL": shift_rx,
    "SHIFT.AUTOPUSH Y.RX_COUNT": autopush_off,
    "PC.PC PC.X Y.Y Y.RX_COUNT": counters,
    "CODE.TX CODE.THOMAS": code_tx,
    "CODE.RX CODE.THOMAS": code_rx,
    "CODE.STUFF_N CODE.ONES_ONLY CODE.TX_STUFF": stuff_tx,
    "CODE.STUFF_N CODE.ONES_ONLY CODE.RX_DESTUFF": stuff_rx,
    "CODE.TX_STUFF CODE.RX_DESTUFF by MODE": mode_changes_stuffing,
    "CODE.DPLL CODE.DPLL_LANE SSCFG.DPLL_HALF": dpll,
    "DIV_FRAC.FRACTION": div_frac,
    "LANECFG.LANE0 LANECFG.LANE1 LANECFG.LANE2 LANECFG.LANE3": every_lane,
    "LANEIN0.LANE0 LANEIN0.LANE1 LANEIN1.LANE2 LANEIN1.LANE3": every_input,
    "PINSEL.LANE PINSEL.ENGINE PINSEL.ENABLE": every_pin,
    "SSCFG.LANE": side_set,
    "SSCFG.DIFF": diff,
    "STATUS.REFLEX STATUS.COLLISION STATUS.ERROR STATUS.IRQ": status_events,
    "STATUS.DOORBELL": doorbell_and_events,
    "REFLEX_MATCH.MATCH REFLEX_MATCH.MASK REFLEX_CTL.COUNT REFLEX_CTL.VALUE REFLEX_CTL.IRQ REFLEX_CTL.ENABLE": reflex,
    "GCTRL.STOP GCTRL.ENGINES": gctrl_stop,
    "CTRL.RUN on a running engine": run_again,
    "GCTRL.ENGINES on one clock": same_clock,
    "BYTE_STATUS.PC GCTRL.BYTE_RESET": byte_pc,
    "MAILBOX.DATA MAILBOX_STATUS.TO_BYTE_LEVEL MAILBOX_STATUS.TO_HOST_LEVEL MAILBOX_STATUS.TO_BYTE_WAITING MAILBOX_STATUS.TO_HOST_WAITING": mailbox,
    "CFG.WIDTH CFG.REFLECT CFG.FEED_LSB POLY.BITS VALUE.BITS": crc_fed,
    "CFG.TAP CFG.ENGINE CFG.TAP_RX INIT.BITS": crc_tapped,
    "CFG.BUSY": crc_busy,
    "CFG.SEARCH_ON": crc_search,
}
if __name__ == "__main__":
    import sys
    import time
    for k, f in MORE.items():
        if len(sys.argv) < 2 or f.__name__ in sys.argv[1:]:
            t = time.time()
            try:
                r = f()
            except Exception as x:
                r = repr(x)
            print("%-22s %6.2f s  %s" % (f.__name__, time.time() - t, r), flush=True)
