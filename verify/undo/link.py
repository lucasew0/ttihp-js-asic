"""python undo/link.py [--seeds N] [--first S] [--by undo|after|during]: made-up links on which every message has a checksum and an answer.

A message is a start bit, 1 to 8 words of 16 bits and a checksum. The receiver answers on a wire of its own, a given number of bits after
the last one: 0 1 if the checksum is right, 0 0 if it is not, and then the same message comes again. The chip receives on one such link
and sends on another, both at once; the other ends are a few lines of Python that damage every third message or refuse it.

`undo`    the engine checks the checksum itself, and keeps or undoes the message; two feeder channels move the words; the byte-engine stops
`after`   merged v0.1: the byte-engine moves the words, reads the CRC unit after the last bit and rings the doorbell
`during`  merged v0.1: it reads the CRC unit after the last word and tells the reflex table what checksum to expect"""

import argparse
import multiprocessing
import os
import random
import sys
from dataclasses import dataclass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz")]

from design import CHIP, TOP  # noqa: E402
from lib.board import CLOCK_NS, Board, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

FEED, HOLD, RUN, ENDLESS, TO_MEMORY = 0xC0, 0x2000, 0x80, 8, 4
OUT, IN = 128, 256                                      # places in memory: messages to send, messages received
UIO = dict(data_in=0, answer_out=1, data_out=2, answer_in=3)


@dataclass
class Link:
    bit: float                                          # ns
    words: int
    lsb: bool
    width: int
    poly: int
    init: int
    invert: bool
    gap: float                                          # from the last bit to the answer, in bits

    @property
    def mask(self):
        return (1 << self.width) - 1

    def crc(self, bits):
        """The checksum as it goes over the wire, first bit first"""
        c = self.init
        for b in bits:
            top = c & 1 if self.lsb else c >> self.width - 1
            c = c >> 1 if self.lsb else c << 1 & self.mask
            c ^= self.poly * (top ^ b)
        order = range(self.width) if self.lsb else range(self.width - 1, -1, -1)
        return [c >> i & 1 ^ self.invert for i in order]

    def bits(self, words):
        data = [w >> (i if self.lsb else 15 - i) & 1 for w in words for i in range(16)]
        return data + self.crc(data)

    @property
    def cfg(self):
        return self.width - 1 | self.lsb << 5 | 0x40 | self.invert << 12


def draw(rng, bits=(4, 24), width=(5, 16)):
    lsb, w = rng.random() < 0.5, rng.randint(*width)
    poly = rng.getrandbits(w) | (1 << w - 1 if lsb else 1)
    return Link(rng.uniform(*bits) * CLOCK_NS, rng.randint(1, 8), lsb, w, poly, rng.choice((0, (1 << w) - 1, rng.getrandbits(w))),
                rng.random() < 0.5, rng.choice((1, 1.5, 2, 3)))


def pace(link):
    """(ticks to a bit, DIV_INT, DIV_FRAC)"""
    ticks = 4 if link.bit >= 8 * CLOCK_NS else 2
    clocks = round(link.bit / CLOCK_NS / ticks * 256)
    return ticks, clocks >> 8, clocks & 255


def nops(n):
    out = ""
    while n > 0:
        k = min(n, 8)
        out, n = out + f"nop [{k - 1}]\n", n - k
    return out


# ---- receiving: l0 the message, l1 the answer. Samples are in the middle of a bit, the start bit gives the time
def receiver(link, by):
    q, *_ = pace(link)
    n, hold = 16 * link.words, f"[{q - 2}]" if q > 2 else ""
    wait = round((link.gap - 0.5) * q) - 1              # ticks to the answer after the one that decides
    zero, no, one = f"set l1=0 [{q - 1}]\n", f"set l1=0 [{2 * q - 1}]\n", f"set l1=1 [{q - 1}]\n"
    head = f"wait fall l0 resync\ncrcinit rx\n{nops(q * 3 // 2 - 2)}"
    if by == "undo":
        return assemble(f"""
        .wrap_target
start:  ld x {n - 1}
        ld y {link.width - 1}
        {head}
a:      in l0 crc {hold}
        jmp x-- a
c:      in l0 sum {hold}
        jmp y-- c
        jmp badsum bad
        {nops(wait)}
        {zero}
        {one}
        keep rx
        irq
        jmp start
bad:    {nops(wait)}
        {no}
        set l1=1
        undo rx
        .wrap""")
    if by == "after":
        return assemble(f"""
        .wrap_target
start:  ld x {n + link.width - 2}
        {head}
a:      in l0 crc {hold}
        jmp x-- a
        in l0 crc
        irq
        {nops(q - 2 + wait)}
        jmp doorbell good
        {no}
        set l1=1
        jmp more
good:   {zero}
        {one}
more:   clr rx
        .wrap""")
    if link.width <= 8:
        return assemble(f"""
        .wrap_target
start:  ld x {n - 2}
        ld y {link.width - 1}
        {head}
a:      in l0 crc {hold}
        jmp x-- a
        in l0 crc
        irq {f"[{q - 2}]" if q > 2 else ""}
c:      in l0 {hold}
        jmp y-- c
        {nops(wait)}
        jmp reflex good
        {no}
        set l1=1
        jmp more
good:   {zero}
        {one}
more:   clr rx reflex
        .wrap""")
    if q == 2:
        return None                                     # no time between two bits to look at the first half
    return second_half(link, head, hold, n, wait, zero, no, one)


def second_half(link, head, hold, n, wait, zero, no, one):
    """A checksum of 9 to 16 bits: the reflex table sees 8 at a time"""
    return assemble(f"""
        .wrap_target
start:  ld x {n - 2}
        ld y 6
        {head}
a:      in l0 crc {hold}
        jmp x-- a
        in l0 crc
        irq [2]
c:      in l0 {hold}
        jmp y-- c
        in l0
        ld y {link.width - 9}
        jmp !reflex bad
        clr {"rx " * link.lsb}reflex
d:      in l0 {hold}
        jmp y-- d
e:      {nops(wait)}
        jmp reflex good
        {no}
        set l1=1
        jmp more
bad:    nop [2]                         ; as long as the other half would take
        jmp y-- bad
        jmp e
good:   {zero}
        {one}
more:   clr rx reflex
        .wrap""")


def residue(link):
    """What the CRC unit holds after a good message with its checksum"""
    c, bits = link.init, link.bits([0] * link.words)
    for b in bits:
        top = c & 1 if link.lsb else c >> link.width - 1
        c = (c >> 1 if link.lsb else c << 1 & link.mask) ^ link.poly * (top ^ b)
    return c


E1 = 32                                                 # registers of the receiving engine


def reading(link, by):
    """The byte-engine puts the words into memory and has its say about the checksum. Which messages count it does not even note down."""
    crc, flags = R.CRC1 + 5, E1 + R.E_FLAGS
    if by == "after":
        setup = f"li r6, {residue(link)}\nli r7, 0x100\nli r2, 0x200"
        decide = f"in r5, {crc}\nsub r5, r6\nbne no\nout r7, {flags}\nno:"
    else:
        low, slot = min(link.width, 8), E1 + R.E_REFLEX
        rest = link.width - low
        setup = f"li r6, {link.mask}\nli r7, {(1 << low) - 1 << 8}\nli r3, {((1 << rest) - 1 if link.lsb else 255) << 8}\nldi r2, 255"   # r2: matches nothing, so that no data byte is taken for the checksum
        first, second = ("andi r5, 255", "shri r4, 8") if link.lsb else (f"shri r5, {rest}", f"andi r4, {(1 << rest) - 1}")
        if not link.lsb:                                # the last 8 bits, whether they were looked at before or not
            second = "andi r4, 255"
        both = f"mov r4, r5\n{first}\nor r5, r7\nout r5, {slot}\n{second}\nor r4, r3\nout r4, {slot + 2}"
        decide = f"in r5, {crc}\n{'xor r5, r6' * link.invert}\n{both if rest else f'or r5, r7{chr(10)}out r5, {slot}'}"
    return basm(f"""
        {setup}
        li r1, {IN}
loop:   waitev 0x42
        in r4, {flags}
        andi r4, 8
        bne end
        in r4, {E1 + R.E_RXFIFO}
        st r4, [r1+0]
        addi r1, r1, 1
        {f"out r2, {flags}" if by == "after" else f"out r2, {E1 + R.E_REFLEX}{chr(10)}out r2, {E1 + R.E_REFLEX + 2}"}
        b loop
end:    {decide}
        ldi r4, 8
        out r4, {flags}
        li r1, {IN}
        b loop""")[0]


# ---- sending: l0 the message, l1 the answer
def sender(link):
    q, *_ = pace(link)
    hold = f"[{q - 2}]" if q > 2 else ""
    return assemble(f"""
        .wrap_target
start:  ld x {16 * link.words - 1}
        ld y {link.width - 1}
        crcinit tx
        wait txavail
        out l0 0 [{q - 1}]
a:      out l0 tsr crc {hold}
        jmp x-- a
c:      out l0 sum {hold}
        jmp y-- c
        set l0=1
        wait fall l1 resync
        nop [{q * 3 // 2 - 2}]
        jmp pin l1 good
        undo tx
        jmp start
good:   keep tx
        .wrap""")


def firmware_sender(link, count):
    """The checksum is in memory behind the words. IRQ: the next message please, a word: the same again."""
    q, *_ = pace(link)
    n = 16 * link.words + link.width
    engine = assemble(f"""
        .wrap_target
        ld x {n - 1}
        pull block
        out l0 0 [{q - 1}]
a:      out l0 tsr {f"[{q - 2}]" if q > 2 else ""}
        jmp x-- a
        set l0=1
        wait fall l1 resync
        nop [{q * 3 // 2 - 2}]
        jmp pin l1 good
        push
        jmp 0
good:   irq
        .wrap""")
    code = basm(f"""
        li r2, {OUT}
        ldi r6, {count}
next:   mov r1, r2
        ldi r3, {link.words + 1}
fill:   in r4, {R.E_STATUS}
        andi r4, 0x40
        bne fill
        ld r5, [r1+0]
        out r5, {R.E_TXFIFO}
        addi r1, r1, 1
        addi r3, r3, -1
        bne fill
hear:   in r4, {R.E_STATUS}
        andi r4, 0x28
        beq hear
        andi r4, 8
        beq bad
        out r4, {R.E_FLAGS}
        addi r2, r2, {link.words + 1}
        addi r6, r6, -1
        bne next
        halt
bad:    in r4, {R.E_RXFIFO}
        b next""")[0]
    return engine, code


BUSY = """
        li r1, 60
again:  ld r2, [r1+1]
        addi r2, r2, 1
        st r2, [r1+1]
        in r3, 0xB8
        out r3, 0xBF
        b again"""                                      # a byte-engine that wants the bus all the time


class Wrong(Exception):
    pass


# ---- the other ends: generators that yield the level of their wire and get (ns, level of the chip's wire) for the next clock
def talker(link, messages, rng, note, spoil=1 / 3):
    """Sends the messages, some of them damaged, and listens to the answers. The chip has 5 clocks for its flip-flops."""
    now, heard = yield 1
    T, start = link.bit, now + 700 * CLOCK_NS + 5 * link.bit      # the start of the engines takes the host 400 clocks
    for k, words in enumerate(messages):
        while True:
            bits = link.bits(words)
            if rng.random() < spoil:
                for i in rng.sample(range(len(bits)), rng.choice((1, 1, 2, 3))):
                    bits[i] ^= 1
            data = [sum(b << (i if link.lsb else 15 - i) for i, b in enumerate(bits[16 * w:16 * w + 16])) for w in range(link.words)]
            good = link.bits(data) == bits
            wave, end = [0] + bits, start + T * (1 + len(bits))
            while now < end:
                now, heard = yield wave[max(0, int((now - start) / T))] if now >= start else 1
                if not heard:
                    raise Wrong(f"message {k}: an answer before the end")
            due = end + link.gap * T
            while heard and now < due + T / 4 + 5 * CLOCK_NS:
                now, heard = yield 1
            if heard or now < due - T / 4:
                raise Wrong(f"message {k}: answer {'too late' if heard else 'too early'}")
            for at, level in ((0.5, 0), (1.5, int(good)), (2.5, 1)):
                while now < due + at * T + 2 * CLOCK_NS:
                    now, heard = yield 1
                if heard != level:
                    raise Wrong(f"message {k}: answered {'yes' if at == 1.5 and heard else 'no'} instead of {'yes' if good else 'no'}")
            note.append((data, good))
            start = now + rng.uniform(4, 9) * T
            if good:
                break
    while True:
        now, heard = yield 1


def listener(link, messages, rng, delays, refuse=1 / 3):
    """Takes the messages, refuses some of them, and looks at every bit three times."""
    T, answered = link.bit, None
    now, heard = yield 1
    for k, words in enumerate(messages):
        want = link.bits(words)
        while True:
            limit = now + 60 * T + 12000                # the first comes when the host has started the engines
            while heard:
                now, heard = yield 1
                if now > limit:
                    raise Wrong(f"sent message {k}: does not come")
            start = now
            if answered:
                delays.append((answered[1], start - answered[0]))
            for i, b in enumerate([0] + want + [1]):
                for part in (min(T / 2, max(T / 4, 2.1 * CLOCK_NS)), T / 2, T - min(T / 2, max(T / 4, 2.1 * CLOCK_NS))):    # an edge falls on a whole clock
                    while now < start + i * T + part:
                        now, heard = yield 1
                    if heard != b:
                        raise Wrong(f"sent message {k}: bit {i}")
            good = rng.random() >= refuse
            begin = now + rng.uniform(0.5, 3) * T
            while now < begin + 2 * T:
                now, heard = yield 1 if now < begin else 0 if now < begin + T else int(good)
                if not heard:
                    raise Wrong(f"sent message {k}: does not wait for the answer")
            answered = now, good
            if good:
                break
    limit = now + 40 * T
    while now < limit:
        now, heard = yield 1
        if not heard:
            raise Wrong("a message too many")
    delays.append("end")
    while True:
        now, heard = yield 1


def play(seed, by, bits=(4, 24), width=(5, 16), count=12, busy=True, roles=("in", "out"), hold=True):
    """Runs both links of one seed. Returns (link in, link out, delays before a repetition and before a new message, in ns)."""
    rng = random.Random(f"link {seed}")
    into, out = draw(rng, bits, width), draw(rng, bits, width)
    to_chip = [[rng.getrandbits(16) for _ in range(into.words)] for _ in range(count)]
    from_chip = [[rng.getrandbits(16) for _ in range(out.words)] for _ in range(min(count, 100 // (out.words + 1)))]
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    pins = lambda pin, engine, lane: b.write(R.glob(R.G_PINSEL) + R.uio(UIO[pin]), R.pinsel(engine, lane))
    lanes = R.lane_cfg({0: {"oe"}, 1: set()}), R.lane_cfg({0: set(), 1: {"oe"}})
    halves = lambda v: [v & 0xFFFF, v >> 16]
    flow, start = by == "undo", 0
    if "out" in roles:
        program, code = (sender(out), None) if flow else firmware_sender(out, len(from_chip))
        b.setup_engine(0, program, div=pace(out)[1], frac=pace(out)[2], shift=R.shift_cfg(tx_bits=0, rx_bits=0, tx_lsb=out.lsb, rx_lsb=out.lsb, autopush=False),
                       lanecfg=lanes[0], lanein0=R.lane_in(R.uio(UIO["data_out"]), R.uio(UIO["answer_in"])))
        pins("data_out", 0, 0)
        if flow:
            words = [w for m in from_chip for w in m]
            b.write(R.glob(R.CRC0), [out.cfg, *halves(out.poly), *halves(out.init)])
            b.write(R.glob(FEED + 1), [OUT, len(words)])
            b.write(R.SRAM_BASE + OUT, words)
            b.write(R.glob(FEED), RUN | (HOLD if hold else 0))
        else:
            words = []
            for m in from_chip:
                c = out.crc(out.bits(m)[:16 * out.words])
                words += m + [sum(x << (i if out.lsb else 15 - i) for i, x in enumerate(c))]
            b.write(R.SRAM_BASE + OUT, words)
        start |= 1
    if "in" in roles:
        program = receiver(into, by)
        if program is None:
            raise Wrong("no program")
        b.setup_engine(1, program, div=pace(into)[1], frac=pace(into)[2], shift=R.shift_cfg(tx_bits=0, rx_bits=0, tx_lsb=into.lsb, rx_lsb=into.lsb),
                       lanecfg=lanes[1], lanein0=R.lane_in(R.uio(UIO["data_in"]), R.uio(UIO["answer_out"])))
        b.write(R.eng(1, R.E_PC), 0b1111)
        pins("answer_out", 1, 1)
        b.write(R.glob(R.CRC1), [into.cfg | 0x200 | 1 << 7, *halves(into.poly), *halves(into.init)])
        if flow:
            b.write(R.glob(FEED + 5), IN)
            b.write(R.glob(FEED + 4), RUN | (HOLD if hold else 0) | ENDLESS | TO_MEMORY | 1 | 6 << 4)
        else:
            code = reading(into, by)
            low = min(into.width, 8)
            b.write(R.eng(1, R.E_REFLEX), [255, 0x80 | 32 | low, 255, (0x80 if into.width > 8 else 0) | 32 | (into.width - low if into.lsb else into.width & 31)])
        start |= 2
    code = basm(BUSY)[0] if flow else code
    b.write(R.SRAM_BASE, code)
    note, delays = [], []
    ends = [(talker(into, to_chip, rng, note), UIO["data_in"], UIO["answer_out"])] * ("in" in roles)
    ends += [(listener(out, from_chip, rng, delays), UIO["answer_in"], UIO["data_out"])] * ("out" in roles)
    levels = [0xFF]
    for g, *_ in ends:
        next(g)

    def clock(s):
        pads = (levels[0] & ~s.uio_oe | s.uio_out & s.uio_oe) & 255
        for g, mine, theirs in ends:
            levels[0] = levels[0] & ~(1 << mine) | g.send((b.ns, pads >> theirs & 1)) << mine
        s.uio_in = pads & s.uio_oe | levels[0] & ~s.uio_oe & 255
    b.clock(60)
    b.every_clock.append(clock)
    b.write(R.glob(R.G_CTRL), start | (0x100 if busy or not flow else 0))
    finished = lambda: sum(ok for _, ok in note) == (count if "in" in roles else 0) and ("out" not in roles or delays[-1:] == ["end"])
    while not finished():
        b.clock(100)
        if b.n > 3_000_000:
            raise Wrong("no end")
    b.clock(300)
    b.every_clock.clear()
    delays = delays[:-1]
    if "in" in roles and flow:
        good = [w for d, ok in note if ok for w in d]
        kept = b.read(R.glob(FEED + 7))
        if kept != IN + len(good) % 128 or b.read(R.SRAM_BASE + IN, 128)[:len(good)] != good:
            raise Wrong("the memory does not hold the good messages")
    return into, out, delays


def job(a):
    seed, by, roles, kw = a
    try:
        into, out, delays = play(seed, by, roles=roles, **kw)
        return seed, None, delays, into.bit, out.bit
    except Wrong as e:
        return seed, str(e), [], 0, 0


def many(seeds, by, roles=("in", "out"), jobs=4, **kw):
    with multiprocessing.Pool(jobs) as p:
        return p.map(job, [(s, by, roles, kw) for s in seeds], chunksize=1)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--seeds", type=int, default=20)
    a.add_argument("--first", default="A")
    a.add_argument("--by", default="undo", choices=("undo", "after", "during"))
    a.add_argument("--roles", default="in,out")
    a.add_argument("--width", default="5,16", help="of the checksum, from and to")
    a.add_argument("--no-hold", action="store_true", help="control: the feeder does not listen to KEEP and UNDO")
    a.add_argument("--bits", default="4,24", help="clocks to a bit, from and to")
    a = a.parse_args()
    lo, hi = map(float, a.bits.split(","))
    r = many([f"{a.first}{k}" for k in range(a.seeds)], a.by, tuple(a.roles.split(",")), bits=(lo, hi), hold=not a.no_hold,
             width=tuple(map(int, a.width.split(","))))
    for seed, why, *_ in r:
        if why:
            print(seed, why)
    wait = {good: sorted(d for x in r for g, d in x[2] if g == good) for good in (False, True)}
    print(a.by, sum(x[1] is None for x in r), "of", len(r))
    for good, v in wait.items():
        if v:
            print("next message" if good else "same message again", f"after {v[len(v) // 2]:.0f} ns, {v[0]:.0f} to {v[-1]:.0f}")
