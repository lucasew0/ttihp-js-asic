"""docs/architecture.md, sections 4.2 to 4.5: line coding, open drain, reflexes, clock recovery"""

import random

from bench import OUTS, Chip, R, gaps, when
from braavos.bitasm import assemble
from quotes import leave, says

A = "architecture"
CODES = ("raw", "nrzi", "manchester")
LOOP = R.LOOP_UO(0)


def stuffed(bits, n, ones):
    """[(bit, is it a stuffed one)]; a stuffed bit comes only when another one follows"""
    out, run, last = [], 0, None
    for b in bits:
        if n and run == n:
            s = 0 if ones else 1 - last
            out.append((s, True))
            run, last = (0, s) if ones else (1, s)
        out.append((b, False))
        run = (run + 1 if b else 0) if ones else run + 1 if b == last else 1
        last = b
    return out


def line(bits, tx, manchester_thomas=False, stuff_n=0, ones_only=False):
    """Levels, two for each bit, on a wire that rests high"""
    out, level = [], 1
    for b, _ in stuffed(bits, stuff_n, ones_only):
        if tx == "manchester":
            out += [b, 1 - b] if manchester_thomas else [1 - b, b]
            continue
        level = b if tx == "raw" else level if b else 1 - level
        out += [level] * 2
    return out


def crc16(bits, v=0xFFFF, poly=0x1021):
    for b in bits:
        v = (v << 1 ^ poly * (v >> 15 ^ b)) & 0xFFFF
    return v


def to_bits(words):
    return [w >> i & 1 for w in words for i in range(15, -1, -1)]


def through(words, div=4, **code):
    """Sent by engine 0 with this code and heard by engine 1 over the loop: (levels at the middle of each half bit, words heard, both checksums, the receiver's flags)"""
    c = Chip()
    for u, rx in ((R.CRC0, 0), (R.CRC1, 1)):
        c.write(R.glob(u), [15 | 1 << 6 | rx << 7 | rx << 9, 0x1021, 0, 0xFFFF, 0, 0xFFFF, 0])
    man = code["tx"] == "manchester"
    n = 16 * len(words)
    body = "a: {} [2]\njmp x-- a"
    shift = R.shift_cfg(tx_bits=0, rx_bits=0, tx_lsb=False, rx_lsb=False)
    k = dict(div=div, shift=shift, code=R.code_cfg(rx=code["tx"], tx_stuff=bool(code.get("stuff_n")), rx_destuff=bool(code.get("stuff_n")), **code))
    if man:                                                         # two halves of 2 ticks each: a jump has no room between them
        c.engine(assemble("set l1=0\nnop\n" + "out l0 tsr crc [1]\n" * n + "halt").words, **k)
        c.engine(assemble("nop [2]\n" + "in l0 dec crc [1]\n" * n + "halt").words, 1, inputs=[LOOP, 31, 31, 31], **k)
    else:
        c.engine(assemble(f"set l1=0\nld x {n - 1}\n{body.format('out l0 tsr crc')}\nhalt").words, **k)
        c.engine(assemble(f"ld x {n - 1}\nnop [2]\n{body.format('in l0 dec crc')}\nhalt").words, 1, inputs=[LOOP, 31, 31, 31], **k)
    c.write(R.eng(0, R.E_TXFIFO), words[0])
    for w in words[1:]:
        c.write(R.eng(0, R.E_TXFIFO), w)
    c.write(R.eng(0, 0x0F), 15)
    levels = []
    c.every_clock.append(lambda s: levels.append(s.uo_out & 3))
    c.go(3)
    halves = len(line(to_bits(words), **code))
    c.clock(halves * 2 * div + 9 * div)
    t = [i for i, v in enumerate(levels) if not v & 2]
    c.every_clock.clear()
    sums = [c.read(R.glob(u) + 5) for u in (R.CRC0, R.CRC1)]
    flags = c.reg(R.E_FLAGS, 1) & 4
    assert not (c.reg(R.E_CTRL) | c.reg(R.E_CTRL, 1)) & 1
    heard = [c.reg(R.E_RXFIFO, 1) for _ in words]
    at = t[0] + 2 * div + div
    return [levels[at + 2 * div * i] & 1 for i in range(halves)], heard, sums, flags


@says(A, "### 4.2 Line coding (zero-cycle stream modifiers) TX path: `TSR bit -> CRC tap -> stuffer -> NRZI / Manchester -> lane`. "
         "RX path: `lane -> NRZI / Manchester decode -> destuffer -> CRC tap -> RSR`. "
         "Modes per engine: RAW, NRZI (transition on {0}, as USB), Manchester (selectable polarity), bit stuffing after N = {2}..{8} equal bits ({1} would stuff for ever), "
         "either \"ones only\" (USB) or \"either polarity\" (CAN). A stuffed bit **replays the instruction**: the stuff bit occupies the bit time and the same OUT/IN executes again, so "
         "loop counters count data bits, never wire bits.".replace("4.2 Line", "{4.2} Line"))
def test_line_codes(section, falls, least, most, forever):
    assert falls == 0 and section == 4.2 and least == forever + 1 and most == forever + 7
    r = random.Random(3)
    seen = 0
    for code in CODES:
        for n in (0, *range(least, most + 1)):
            for ones in (False, True) if n else (False,):
                for thomas in (False, True) if code == "manchester" else (False,):
                    words = [r.choice((0, 0xFFFF, r.getrandbits(16))) for _ in range(1 if code == "manchester" else 4)]
                    if code == "manchester" and n:
                        continue                                    # stuffing needs a loop whose bits follow each other: not together with these
                    k = dict(tx=code, manchester_thomas=thomas, **(dict(stuff_n=n, ones_only=ones) if n else {}))
                    bits = to_bits(words)
                    seen += sum(s for _, s in stuffed(bits, n, ones))
                    levels, heard, sums, flags = through(words, **k)
                    assert levels == line(bits, **k), (k, words)
                    assert heard == words and sums == [crc16(bits)] * 2 and not flags, (k, words, heard)
    assert seen > 50
    # after every bit: it never gets on
    for n, ends in ((forever, False), (least, True)):
        c = Chip()
        c.engine(assemble("ld x 9\na: out l0 tsr\njmp x-- a\nhalt").words, code=R.code_cfg(stuff_n=n, tx_stuff=True), shift=R.shift_cfg(tx_bits=0))
        c.put(R.E_TXFIFO, 0x5555)
        c.go(1)
        c.clock(3000)
        assert (not c.reg(R.E_CTRL) & 1) == ends


def lows(c, text, data, n=2, **k):
    """Lengths of the times at which lane 0 is low; stuffing after n ones"""
    c.engine(assemble(text).words, code=R.code_cfg(stuff_n=n, ones_only=True, tx_stuff=True), shift=R.shift_cfg(tx_bits=0, tx_lsb=False, autopull=False), **k)
    c.put(0x0F, 15)
    c.put(R.E_TXFIFO, data)
    got = []
    c.every_clock.append(lambda s: got.append(s.uo_out & 1))
    c.go(1)
    c.clock(4000)
    c.every_clock.clear()
    c.go(0x10)
    w = when(got)
    return [b[0] - a[0] for a, b in zip(w[::2], w[1::2])]


@says(A, "Only the OUT/IN repeats, but the stuffed bit lasts as long as a pass through the whole loop: the engine counts the ticks from one coded bit to the next, separately for OUT and "
         "IN, and waits that long. The count goes up to {32} ticks per bit; in a longer loop a stuffed bit still lasts {32}, so use a larger divider there.",
      "Every path through the loop must take the same number of ticks. A WAIT, a blocked PULL or PUSH and an OUT without data restart the count, and the last complete one stays in use. So "
      "let two coded bits follow each other without a stall before the first stuffed bit: until then, a stuffed bit lasts only as long as its OUT or IN. After a jump to a loop of another "
      "length, the first bit there still counts the ticks on the way in, and the second counts the new loop.")
def test_length_of_a_stuffed_bit(most, still):
    assert most == still
    c = Chip()
    for ticks in (2, 3, 9, most - 1, most, most + 1, most + 8):
        rest = ticks - 2
        nops = ""
        while rest:
            k = min(rest, 8)
            nops, rest = nops + f"nop [{k - 1}]\n", rest - k
        assert set(lows(c, f"pull\nld x 12\na: out l0 tsr\n{nops}jmp x-- a\nhalt", 0xFFFF)) == {min(ticks, still)}, ticks
    # with a stall in the loop: only as long as the OUT
    assert set(lows(c, "pull\nld x 12\na: out l0 tsr [1]\nwait low l2\nnop [5]\njmp x-- a\nhalt", 0xFFFF)) == {2}
    # two bits without a stall, 8 ticks apart: this count stays in use
    text = "pull\nout l0 tsr [1]\nnop [5]\nout l0 tsr [1]\nld x 10\na: wait low l2\nnop [5]\nout l0 tsr [1]\njmp x-- a\nhalt"
    assert set(lows(c, text, 0xFFFF)) == {8}
    # from a loop of 4 ticks into one of 12. The stuffed bit is the first one there, or the second
    text = "pull\nld x {}\na: out l0 tsr [2]\njmp x-- a\nld x 9\nb: out l0 tsr [2]\nnop [7]\njmp x-- b\nhalt"
    assert lows(c, text.format(1), 0xFFFF)[0] == 5 and lows(c, text.format(2), 0xFFFF)[:2] == [4, 12] and lows(c, text.format(0), 0xFFFF)[0] == 12


@says(A, "Stuff violations and Manchester errors set the error flag.",
      "With `autopull`/`autopush` the TSR/RSR refill from and spill to the mid-plane FIFOs at a programmable threshold ({1}..{16} bits, MSB or LSB first).")
def test_errors_and_thresholds(least, most):
    c = Chip()

    def hears(levels, samples, **code):
        return bool(c.play(levels, 20, ["in l0 dec"] * samples, code=R.code_cfg(**code)) & 4)
    for ones, good, bad in ((True, [1, 1, 1, 0, 0, 0, 0, 0], [1, 1, 1, 1, 0, 0]), (False, [0, 0, 0, 1, 1, 1, 0, 0], [0, 0, 0, 0, 1, 0])):
        for x, want in ((good, False), (bad, True)):
            assert hears(x, 5, rx_destuff=True, stuff_n=3, ones_only=ones) == want, (ones, x)
    for x, want in (([0, 1, 1, 0, 0, 1, 0, 1], False), ([0, 1, 1, 1, 0, 1], True)):
        assert hears(x, len(x) // 2, rx="manchester") == want, x
    r = random.Random(4)
    assert most - least == 15                                       # four bits of the register
    for bits in range(least, most + 1):
        for lsb in (False, True):
            c = Chip()
            shift = R.shift_cfg(tx_bits=bits % 16, rx_bits=bits % 16, tx_lsb=lsb, rx_lsb=lsb)
            c.engine(assemble("set l1=0\nout l0 tsr [3]").words, shift=shift, wrap=1 << 8 | 1)
            c.engine(assemble("nop [1]\nin l0 [3]").words, 1, shift=shift, inputs=[LOOP, 31, 31, 31], wrap=1 << 8 | 1)
            words = [r.getrandbits(bits) for _ in range(4)]
            for w in words:
                c.put(R.E_TXFIFO, w)
            levels = []
            c.every_clock.append(lambda s: levels.append(s.uo_out & 3))
            c.go(3)
            c.clock(4 * 4 * bits + 10)
            c.every_clock.clear()
            assert [c.reg(R.E_RXFIFO, 1) for _ in range(4)] == words, (bits, lsb)
            t = next(i for i, v in enumerate(levels) if not v & 2)
            sent = [levels[t + 2 + 4 * i] & 1 for i in range(4 * bits)]
            assert sent == [w >> (i if lsb else bits - 1 - i) & 1 for w in words for i in range(bits)]


@says(A, "A lane in open-drain mode never drives {1}: writing {1} releases the pin (oe = {0}).",
      "When an IN samples a lane that is driven or released high but reads {0}, the collision flag is set in that same cycle, at the sample point the program chose.")
def test_open_drain(high, high2, off, low):
    c = Chip()
    c.write(R.glob(R.G_PINSEL), [R.pinsel(0, i) for i in range(4)])
    for lane in range(4):
        for inverted in ({"od"}, {"od", "inv_out"}, {"od", "oe"}):
            c.put(R.E_LANECFG, R.lane_cfg({lane: inverted}))
            for v in (0, 1):
                c.put(0x0F, 15 * v)
                oe, out = c.sim.uio_oe >> lane & 1, c.sim.uio_out >> lane & 1
                assert not (oe and out) and oe == (off if v == high else 1 - off)
    # what is set in the clock of the IN can be used by the next instruction, one clock later
    for flags, drives in ({"od"}, 1), ({"oe"}, 1), (set(), 0):
        for level in (0, 1):
            for wire in (0, 1):
                c.engine(assemble(f"set l0={level} l3=1\nin l0\njmp coll a\nhalt\na: set l3=0\nhalt").words, lanes=R.lane_cfg({0: flags, 3: {"oe"}}))
                c.put(R.E_FLAGS, 0x20F)
                c.ui = wire
                c.go(1)
                c.clock(20)
                want = drives and level == high2 and wire == low
                assert (c.reg(R.E_LANES) >> 3 == 0) == want == bool(c.reg(R.E_FLAGS) & 2)


@says(A, "### 4.4 Reflex table ({4} slots) Slot: `en, count[{4}:{0}], mask[{7}:{0}], match[{7}:{0}], value, irq`. After every IN, a slot fires if `rx_count == count && "
         "(rx_data[{7}:{0}] & mask) == match`; the lowest firing slot latches `reflex_hit` and `reflex_value` (and optionally raises an IRQ to the byte-engine). The next `OUT src=reflex` "
         "drives it, one tick later.".replace("### 4.4", "### {4.4}"))
def test_reflexes(section, slots, c1, c0, m1, m0, t1, t0, d1, d0):
    assert R.E_REFLEX + 2 * slots == R.E_YCNT                       # the next register
    assert (section, c0, m0, t0, d0) == (4.4, 0, 0, 0, 0) and m1 == t1 == d1
    c = Chip()
    r = random.Random(5)
    counted = {"none": 0, "hit": 0, "two": 0, "late": 0}
    for i in range(120):
        n = r.choice((1, 3, 8, 9, 17, 2 ** c1, 2 ** (c1 + 1) - 1))
        bits = [r.getrandbits(1) for _ in range(n)]
        table = []
        for _ in range(slots):
            count = r.choice((n, n, r.randrange(1, 2 << c1)))
            data = int("".join(map(str, bits[:count])), 2) & (2 << d1) - 1
            mask = r.choice((0, 2 ** (m1 + 1) - 1, r.getrandbits(8)))
            table.append((r.random() < 0.8, count, mask, (data ^ (r.random() < 0.3)) & mask, r.getrandbits(1), r.getrandbits(1)))
        hit, value, irq = 0, 1, 0
        for k in range(1, n + 1):
            data = int("".join(map(str, bits[:k])), 2) & (2 << d1) - 1
            fires = [t for t in table if t[0] and t[1] == k and data & t[2] == t[3]]
            counted["two"] += len(fires) > 1
            if fires:
                hit, value, irq = 1, fires[0][4], irq | fires[0][5]
        counted["hit" if hit else "none"] += 1
        for s, (en, count, mask, match, v, q) in enumerate(table):
            word = R.reflex(count, mask, match, v, q)
            c.write(R.eng(0, R.E_REFLEX + 2 * s), [word[0], word[1] & ~(0 if en else 0x80)])
        ins = "\n".join(f"in l{0 if b else 1}" for b in bits[-20:])
        early = bits[:-20]
        text = "".join(f"in l{0 if b else 1}\n" for b in bits) if n <= 20 else f"ld x {len(early) - 1}\na: in l1\njmp x-- a\n{ins}"
        if n > 20:                                                  # more bits than the store has room for: zeros first, in a loop
            bits = [0] * len(early) + bits[-20:]
            hit, value, irq = 0, 1, 0
            for k in range(1, n + 1):
                data = int("".join(map(str, bits[:k])), 2) & (2 << d1) - 1
                fires = [t for t in table if t[0] and t[1] == k and data & t[2] == t[3]]
                if fires:
                    hit, value, irq = 1, fires[0][4], irq | fires[0][5]
        c.engine(assemble(f"set l2=0\n{text}\nout l3 reflex\nset l2=1\nhalt").words, lanes=R.lane_cfg({2: {"oe"}, 3: {"oe"}}))
        c.put(R.E_FLAGS, 0x20F)
        c.put(0x0F, 15)
        c.ui = 1
        c.go(1)
        c.clock(150)
        assert c.reg(R.E_LANES) >> 3 == (value if hit else 1) and c.reg(R.E_FLAGS) == hit | irq << 3, (bits, table)
    assert min(counted["none"], counted["hit"], counted["two"]) >= 5
    # one tick later: IN, OUT, and the wire has the answer in the next tick
    c.engine(assemble("set l2=0\nin l0\nout l3 reflex\nset l2=1\nhalt").words, div=10)
    c.write(R.eng(0, R.E_REFLEX), R.reflex(1, 0, 0, 0))
    c.put(R.E_FLAGS, 0x20F)
    c.put(0x0F, 15)
    c.go(1)
    w = []
    c.every_clock.append(lambda s: w.append(s.uo_out & 15))
    c.put(0x0F, 15)
    c.go(0x10)
    c.go(1)
    c.clock(60)
    c.every_clock.clear()
    start, answer = [t for t, v in when(w, 2) if not v][-1], [t for t, v in when(w, 3) if not v][-1]
    assert answer - start == 2 * 10                                 # the IN is done in the tick after the mark, the answer drives one tick after that


def edges_of(c, div, half, offset, period=None):
    """An engine that changes its lane at every tick; the wire of the clock recovery changes `offset` clocks after one of these changes. Times of the changes after that, from the edge on"""
    c.engine(assemble("set l0=0\nset l0=1").words, div=div, wrap=1, ss=R.SS_DPLL_HALF * half, code=R.code_cfg(dpll=True, dpll_lane=1))
    c.ui = 0
    c.go(1)
    old = c.sim.uo_out & 1
    c.until(lambda s: s.uo_out & 1 != old, 3 * div + 9)
    c.clock(offset)
    w = c.see(4 * div + 10, ui=lambda t: 2)
    c.go(0x10)
    return w


@says(A, "Besides WAIT resync, an engine can enable a simple DPLL: any edge on the selected lane restarts the divider's tick.",
      "- Whole mode (default): the edge loads a whole tick, for programs with two or more ticks per bit. An edge just before a tick postpones that tick, so such programs need divider "
      "settings that keep edges away from ticks. - Half mode (SSCFG bit {3}): the edge loads half a tick, for programs with one tick per sample. They then sample halfway between edges. An "
      "edge on the clock of a tick counts as late: that tick stands and the next comes one and a half ticks later. `WAIT ... resync` also loads half a tick.")
def test_clock_recovery(bit):
    c = Chip()
    assert R.SS_DPLL_HALF == 1 << bit
    div = 20
    for half in (0, 1):
        load = div // 2 if half else div
        kinds = {}
        for offset in range(div):
            w = edges_of(c, div, half, offset)
            kinds[offset] = [i for i, _ in when(w)][:3]
        # the edge needs `lag` clocks through the input stage; the tick comes `load` after it
        normal = [o for o, t in kinds.items() if t[0] == load + 2 and t[1] - t[0] == div]
        late = [o for o, t in kinds.items() if t[0] == 2 and t[1] - t[0] == (div + load if half else div)]
        before = [o for o, t in kinds.items() if t[0] < 2]
        assert len(late) == 1 and len(before) <= 2 and len(normal) == div - len(late) - len(before), (half, kinds)
        for o in before:                                            # a tick that was on its way before the edge got in
            assert kinds[o][1] == load + 2
    # both directions count, only this lane, and only when it is switched on
    for lane, ui, on, changed in ((1, 2, True, True), (1, 1, True, False), (0, 1, True, True), (1, 2, False, False)):
        for first in (0, ui):
            c.engine(assemble("set l0=0\nset l0=1").words, div=40, wrap=1, code=R.code_cfg(dpll=on, dpll_lane=lane))
            c.ui = first
            c.go(1)
            c.clock(100)
            w = c.see(200, ui=lambda t: first ^ (ui if t >= 90 else 0))
            assert (set(gaps(w)) != {40}) == changed, (lane, ui, on)
            c.go(0x10)


@says(A, "This works down to {3} clocks per sample ({10} Mbit/s Manchester at {60} MHz). DIV_INT must be at most {43690}: above that, one and a half ticks overflow the {16}-bit counter.")
def test_fastest_and_slowest(clocks, rate, mhz, most, bits):
    assert mhz / (2 * clocks) == rate
    r = random.Random(6)
    c = Chip()
    data = [r.getrandbits(1) for _ in range(64)]
    levels = [v for b in data for v in (1 - b, b)]
    c.engine(assemble("wait fall l0 resync\n.wrap_target\nin l0 dec\n.wrap").words, div=clocks, wrap=1 << 8 | 1, ss=R.SS_DPLL_HALF,
             code=R.code_cfg(rx="manchester", dpll=True), shift=R.shift_cfg(rx_bits=0, rx_lsb=False, autopush=True))
    c.ui = 1
    c.go(1)
    data[0] = 1                                                     # it begins with a fall: the first half of a 1
    levels = [v for b in data for v in (1 - b, b)]
    for drift in (0, 0.002, -0.002):
        c.go(0x10)
        while c.reg(R.E_STATUS) & 32:
            c.reg(R.E_RXFIFO)
        c.put(R.E_FLAGS, 0x20F)
        c.ui = 1
        c.clock(10)
        c.go(1)
        c.clock(20)
        c.see(int(clocks * 128 * 1.01) + 8, ui=lambda t: levels[min(127, int((t + 0.5) / (clocks * (1 + drift))))])
        assert [c.reg(R.E_RXFIFO) for _ in range(4)] == [int("".join(map(str, data[i:i + 16])), 2) for i in range(0, 64, 16)], drift
    # a late edge: the tick stands, and the next one comes one and a half ticks later, if the counter can hold it
    assert most + most // 2 == 2 ** bits - 1
    late = next(o for o in range(20) if (lambda t: t[0] == 2 and t[1] - t[0] == 30)([i for i, _ in when(edges_of(c, 20, 1, o))]))
    for div, right in ((most, True), (most + 1, False)):
        c.engine(assemble("set l0=0\nset l0=1").words, div=div, wrap=1, ss=R.SS_DPLL_HALF, code=R.code_cfg(dpll=True, dpll_lane=1))
        c.ui = 0
        c.go(1)
        old = c.sim.uo_out & 1
        c.until(lambda s: s.uo_out & 1 != old, 3 * div)
        c.clock(div - 20 + late)
        w = [i for i, _ in when(c.see(2 * div, ui=lambda t: 2))]
        assert w[0] == 2 and (w[1] - w[0] == div + div // 2) == right, (div, w[:3])
        c.go(0x10)


leave(A, "### 4.3 Open drain and collision", "a title")
leave(A, "This gives CAN/I2C arbitration loss and I2C clock stretching (WAIT on the SCL lane). Formal property: an OD lane never has `oe & out`.", "proved in prove/top.py; the protocols are "
      "played in test/ and heldout/")
leave(A, "The byte-engine writes the slots, for example its own I2C address, so ACK/NACK needs no byte-engine round trip. ### 4.5 Clock recovery", "test_reflexes writes them the same way")
leave(A, "With UART, CAN or USB this tracks ppm drift across a frame.", "margin/ measures how much for each protocol")
assert OUTS
