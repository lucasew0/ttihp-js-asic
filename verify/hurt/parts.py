"""Which part of this chip is broken, and which are still good? Checks that say after every answer which parts it depends on.

`silicon/` tells a whole chip from a broken one. Here the engines test each other: one does something random, another one watches its pins
and a CRC unit makes a number of what it sees, for all twelve pairs. A wrong number accuses both, and the pin, and the CRC unit. An answer
that nobody but one engine can spoil accuses that one alone. What all wrong answers have in common is broken; `good` says what is left.

Parts: E0 to E3 (engines), B (byte-engine with its memory), C0, C1 (CRC units), M (mailbox and timer), P0 to P13 (outputs and what leads to
them) and P16 to P20 (inputs). What belongs to none of them (host port, clock, buses) is needed by all.

Every program here comes to its end by itself, so the host may take as long as it likes."""

import random

from braavos import regs as R
from braavos.byteasm import assemble
from selfcheck import CTL, ENGINE_REGS, IN, JMP, LD, NOP, OUT, POLY, SET, WAIT, Tester, byte_program, engine

E, C, P = "E{}".format, "C{}".format, "P{}".format
PARTS = [E(e) for e in range(4)] + ["B", "C0", "C1", "M"] + [P(p) for p in (*range(14), *range(16, 21))]
CRC = R.CRC0, R.CRC1
HALT = CTL << 13 | 6 << 4
WATCH = [LD << 13 | 1 << 12 | 63] + [IN << 13 | lane << 6 | 0x10 for lane in range(4)] + [JMP << 13 | 2 << 8 | 1, HALT]


def forward(r, n=26):
    """Random instructions that only go on or jump ahead, with one loop that ends: whatever happens, they halt or wait for ever."""
    out, at = [], r.randrange(4, n - 6)
    for k in range(n):
        w = engine(r)[0][0]
        if w >> 13 == WAIT and r.randrange(4):
            w = OUT << 13 | w & 0x1FCF
        if w >> 13 == JMP:
            w = w & ~31 | min(k + r.randrange(1, 5), at if k < at else n)
        out.append(w)
    out[at] = LD << 13 | 1 << 12 | r.randrange(2, 9)
    for k in range(at + 1, at + 5):                                     # nothing in the loop loads Y or leaves it backwards
        while out[k] >> 13 in (JMP, LD, WAIT):
            out[k] = engine(r)[0][0]
    out[at + 5] = JMP << 13 | 2 << 8 | at + 1
    for k, w in enumerate(out):                                         # one that waits for a queue would toggle its side lane for ever
        if w >> 11 & 3 == 3 and (w >> 13 == OUT and not w & 0x30 or w >> 13 == CTL and w >> 4 & 15 < 2):
            out[k] = w ^ 1 << 11
    return out + [HALT]


class Parts(Tester):
    """`log(needs, words)` takes what the host reads, with the parts that the answer depends on."""

    def ask(self, needs, addr, n=1):
        return self.read(addr, n, frozenset(needs))

    def reset(self):
        self.b.clock(8, rst_n=0)
        self.b.clock(8)

    def queues(self, e, needs):
        for _ in range(self.ask(needs, R.eng(e, R.E_STATUS))[0] >> 11 & 7):
            self.ask(needs, R.eng(e, R.E_RXFIFO))

    def state(self, e, needs):
        self.ask(needs, R.eng(e, R.E_FLAGS), 2)
        self.ask(needs, R.eng(e, R.E_YCNT), 2)
        self.queues(e, needs)

    def start(self, bits):
        self.write(R.glob(R.G_CTRL), 0x400)
        self.write(R.glob(R.G_CTRL), bits)

    def quiet(self, r):
        self.b.uio, self.b.ui = r.randrange(256), r.randrange(32)

    def fill(self, e, program, regs, sources, words=()):
        if not regs[R.E_CODE] & 0x70:                                    # a stuffed bit after every single bit would need one itself, for ever
            regs = {**regs, R.E_CODE: regs[R.E_CODE] | 0x20}
        self.write(R.BANK_BASE + 32 * e, *program)
        for a, v in {**regs, R.E_START: 0, R.E_WRAP: 63}.items():
            self.write(R.eng(e, a), v)
        self.write(R.eng(e, R.E_LANEIN0), sources[0] | sources[1] << 8, sources[2] | sources[3] << 8)
        for w in words:
            self.write(R.eng(e, R.E_TXFIFO), w)

    # ---- the checks

    def keeps(self, r):
        """Everything that keeps what is written, asked part by part"""
        self.reset()
        seed = r.random()
        self.ask((), R.glob(R.G_ID))
        for flip in (0, 0xFFFF):
            r2 = random.Random(seed)
            some = lambda mask=0xFFFF: (r2.randrange(1 << 16) ^ flip) & mask
            for e in range(4):
                for a, mask in ENGINE_REGS.items():
                    self.write(R.eng(e, a), some(mask))
            self.write(R.glob(R.G_PINSEL), *[some(31) for _ in range(14)])
            for c in CRC:
                self.write(R.glob(c), *[some(0x7FF if i == 0 else 0xFFFF) for i in range(7)])
            self.write(R.BANK_BASE, *[some() for _ in range(128)])
            for e in range(4):
                for a in ENGINE_REGS:
                    self.ask([E(e)], R.eng(e, a))
                self.ask([E(e)], R.BANK_BASE + 32 * e, 32)
            for p in range(14):
                self.ask([P(p)], R.glob(R.G_PINSEL + p))
            for k, c in enumerate(CRC):
                self.ask([C(k)], R.glob(c), 7)
        self.write(0, *[some() for _ in range(512)])
        self.ask("B", 0, 512)

    def pins(self, r):
        """Every engine sets every output and sees every input, one pin at a time"""
        self.reset()
        for e in range(4):
            for turn, p in enumerate((*range(14), *range(16, 21))):
                lane, sees = r.randrange(4), r.randrange(4)
                self.write(R.eng(e, R.E_LANECFG), 8 << 4 * lane, *[p << 8 * (sees & 1) if sees >> 1 == h else 0 for h in (0, 1)])
                self.b.uio = 255
                self.write(R.eng(e, R.E_SHIFT), 0xC40)                               # a word of four bits
                if p < 14:
                    self.write(R.glob(R.G_PINSEL + p), R.pinsel(e, lane))
                    at = [SET << 13 | 1 << 4 + lane | (k & 1) << lane | 3 << 8 for k in (1, 0, 1, 0)]
                    self.write(R.BANK_BASE + 32 * e, *[w for a in at for w in (a, IN << 13 | sees << 6)], HALT)
                    for how in (8, 1, 10)[:3 if p < 8 else 1]:                          # driven both ways, only pulled low, upside down
                        self.write(R.eng(e, R.E_LANECFG), how << 4 * lane)
                        self.start(1 << e)
                        self.b.clock(120)
                        self.queues(e, [E(e), P(p)])
                    self.write(R.glob(R.G_PINSEL + p), 0)
                if not 8 <= p < 14:                                                 # as an input
                    self.write(R.BANK_BASE + 32 * e, *[IN << 13 | sees << 6 | 0x10] * 4, HALT)
                    for level in (0, 1):
                        self.b.uio, self.b.ui = (255 * level, 0) if p < 8 else (0, 31 * level)
                        self.start(1 << e)
                        self.b.clock(60)
                        self.queues(e, [E(e), P(p)])

    def alone(self, r, e):
        """One engine runs something random and sees its own pins. Answers: its flags, counters and queue."""
        self.reset()
        self.quiet(r)
        pins = r.sample(range(14), 4)
        select = [0] * 14
        for lane, p in enumerate(pins):
            select[p] = R.pinsel(e, lane)
        self.write(R.glob(R.G_PINSEL), *select)
        self.fill(e, forward(r), engine(r)[1], [r.choice(pins) for _ in range(4)], [r.randrange(1 << 16) for _ in range(r.randrange(2, 5))])
        self.start(1 << e)
        self.b.clock(2500)
        self.state(e, [E(e), *map(P, pins)])

    def words(self, r, e):
        """One engine sends itself full queues over a pin, every bit once as 0 and once as 1"""
        self.reset()
        self.quiet(r)
        pin, lane, lsb = r.randrange(14), r.randrange(4), r.randrange(2)
        self.write(R.glob(R.G_PINSEL + pin), R.pinsel(e, lane))
        self.fill(e, [OUT << 13 | lane << 6 | 4 << 8, IN << 13 | lane << 6, JMP << 13], {R.E_DIV_INT: 1, R.E_DIV_FRAC: 0, R.E_SHIFT: 0xC00 | lsb * 0x300, R.E_CODE: 0,
                                                                                    R.E_LANECFG: 8 << 4 * lane, R.E_SSCFG: 0}, [pin] * 4)
        words = [r.randrange(1 << 16) for _ in range(4)]
        for flip, rest in ((0, 1), (0xFFFF, 1), (r.randrange(1 << 16), 0)):
            if rest:
                self.write(R.glob(R.G_CTRL), 0x10 << e)                             # an engine that runs would empty the queue faster than a host fills it
                self.ask([E(e)], R.eng(e, R.E_TXFIFO))                              # reads how many words wait: 0, 1, 2, 3, 4
            for w in words:
                self.write(R.eng(e, R.E_TXFIFO), w ^ flip)                          # the last time it does run and waits for every word: late gates show there
                if rest:
                    self.ask([E(e)], R.eng(e, R.E_TXFIFO))
            if rest:
                self.start(1 << e)
            self.b.clock(900)
            self.state(e, [E(e), P(pin)])

    def loops(self, r, e):
        """X and Y count and the program jumps all over its store. A CRC unit counts the steps."""
        k = r.randrange(2)
        step = IN << 13 | 0x10
        for x, y in ((0xFF, 0x00), (0x55, 0xAA), (r.randrange(256), r.randrange(256))):
            self.reset()
            self.quiet(r)
            way = r.sample(range(2, 32, 3), 10)                                     # places of three words each, in any order
            store = [JMP << 13 | way[0], HALT] + [HALT] * 30
            for n, at in enumerate(way[:9]):
                store[at:at + 3] = step, step, JMP << 13 | way[n + 1]
            store[way[1]], store[way[4]] = LD << 13 | x, LD << 13 | 1 << 12 | y
            store[way[5]] = step | 1 << 6                                           # the other lane, upside down: X and Y count different bits
            store[way[2] + 1], store[way[5] + 1] = JMP << 13 | 1 << 8 | way[2], JMP << 13 | 2 << 8 | way[5]
            self.write(R.glob(CRC[k]), 31 | 1 << 6 | e << 7 | 1 << 9, POLY & 0xFFFF, POLY >> 16, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF)
            self.fill(e, store, {R.E_DIV_INT: 1, R.E_DIV_FRAC: 0, R.E_SHIFT: 0, R.E_CODE: 0, R.E_LANECFG: 4 << 4, R.E_SSCFG: 0}, [16, 16, 16, 16])
            self.start(1 << e)
            self.b.clock(5000)
            self.ask([E(e), C(k), "P16"], R.glob(CRC[k] + 5), 2)
            self.ask([E(e), "P16"], R.eng(e, R.E_FLAGS), 2)

    def watch(self, r, a, b):
        """Engine a runs something random, b sees its four pins, one a clock, and a CRC unit makes a number of them."""
        self.reset()
        self.quiet(r)
        pins, k = r.sample(range(14), 4), r.randrange(2)
        select = [0] * 14
        for lane, p in enumerate(pins):
            select[p] = R.pinsel(a, lane)
        self.write(R.glob(R.G_PINSEL), *select)
        self.fill(a, forward(r), {**engine(r)[1], R.E_DIV_INT: r.choice([1, 1, 2, 3])}, [r.choice(pins) for _ in range(4)],
                  [r.randrange(1 << 16) for _ in range(r.randrange(2, 5))])
        self.fill(b, WATCH, {R.E_DIV_INT: 1, R.E_DIV_FRAC: 0, R.E_SHIFT: 0, R.E_CODE: 0, R.E_LANECFG: 0}, pins)
        self.write(R.glob(CRC[k]), 31 | 1 << 6 | b << 7 | 1 << 9, POLY & 0xFFFF, POLY >> 16, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF)
        self.start(1 << a | 1 << b)
        self.b.clock(2500)
        self.ask([E(a), E(b), C(k), *map(P, pins)], R.glob(CRC[k] + 5), 2)
        self.state(a, [E(a), *map(P, pins)])

    def talk(self, r, a, b):
        """a sends four words, b receives them and compares the last bits with its reflex slots."""
        self.reset()
        self.quiet(r)
        pin, clocks, lsb = r.randrange(14), r.choice([5, 6, 7]), r.randrange(2)
        self.write(R.glob(R.G_PINSEL + pin), R.pinsel(a, 0))
        words = [r.randrange(1 << 16) for _ in range(4)]
        regs = {R.E_DIV_FRAC: 0, R.E_SHIFT: 0xC00 | lsb * 0x300, R.E_CODE: 0, R.E_LANECFG: 8, R.E_SSCFG: 0}
        count = r.randrange(8, 17)
        bits = [words[-1] >> (i if lsb else 15 - i) & 1 for i in range(count)][-8:]
        byte, good = sum(x << (i if lsb else 7 - i) for i, x in enumerate(bits)), r.randrange(5)
        for slot in range(4):
            miss = 0 if slot == good else 1 << r.randrange(8)
            mask = r.choice([255, 255, 1 << r.randrange(8), r.randrange(256)]) | miss
            self.write(R.eng(b, R.E_REFLEX + 2 * slot), mask << 8 | (byte ^ miss) & mask, 0x80 | r.randrange(4) << 5 | count)
        self.fill(a, [OUT << 13, JMP << 13 | 0], {**regs, R.E_DIV_INT: 2 * clocks}, [pin] * 4)
        self.fill(b, [LD << 13 | 1 << 12 | 63, IN << 13 | r.randrange(4) << 6, JMP << 13 | 2 << 8 | 1, OUT << 13 | 1 << 6 | 3 << 4,
                      JMP << 13 | 4 << 8 | 1 << 12 | 6, CTL << 13 | 2 << 4, HALT], {**regs, R.E_DIV_INT: clocks}, [pin] * 4)
        for w in words:
            self.write(R.eng(a, R.E_TXFIFO), w)
        self.start(1 << a | 1 << b)
        self.b.clock(2500)
        self.state(b, [E(a), E(b), P(pin)])

    def slow(self, r, e, turn):
        """Long ticks: the upper bits of the divider and the counters"""
        self.reset()
        self.quiet(r)
        low, high = [(1 << 12, 1 << 13), (1 << 8, 1 << 10), (16, 64)][turn % 3]
        program = [LD << 13 | r.randrange(256), OUT << 13 | r.randrange(1, 3) << 4, OUT << 13 | r.randrange(1, 3) << 8, IN << 13 | 0x20, NOP << 13, HALT]
        self.fill(e, program, {R.E_DIV_INT: r.randrange(low, high), R.E_DIV_FRAC: r.randrange(256), R.E_SHIFT: 0xC00, R.E_CODE: 0x300 | r.randrange(1, 8) << 4,
                               R.E_LANECFG: 0x8888, R.E_SSCFG: 0}, [16, 16, 16, 16], [r.randrange(1 << 16)])
        self.start(1 << e)
        for _ in range(4):                                      # does not hang on when the host asks: X and Y stand still
            self.b.clock(high * 3)
        self.state(e, [E(e), P(16)])

    def counts(self, r):
        """The byte-engine alone: random arithmetic, memory and branches"""
        self.reset()
        program = byte_program(r, [0], 50)
        for k, w in enumerate(program[:-13]):
            if w >> 12 in (6, 7):
                program[k] = w & 0xFC0 | r.randrange(8)
        self.write(256, *[r.randrange(1 << 16) for _ in range(40)])
        self.write(0, *program)
        self.start(0x100)
        self.b.clock(2200)
        self.ask("B", 256, 40)
        self.ask("B", R.glob(R.BE_STAT))

    def serves(self, r, e):
        """The byte-engine and one engine that runs something random"""
        self.reset()
        self.wash()                                                                 # it may read an empty queue, which shows what was in it before
        self.quiet(r)
        pins = r.sample(range(14), 4)
        select = [0] * 14
        for lane, p in enumerate(pins):
            select[p] = R.pinsel(e, lane)
        self.write(R.glob(R.G_PINSEL), *select)
        self.fill(e, forward(r), engine(r)[1], [r.choice(pins) for _ in range(4)], [r.randrange(1 << 16)])
        self.write(256, *[0] * 40)
        self.write(0, *byte_program(r, [e], 1600))
        self.start(0x100 | 1 << e)
        self.b.clock(3500)
        needs = [E(e), "B", *map(P, pins)]
        self.ask(needs, 256, 40)
        self.state(e, needs)

    def events(self, r, e):
        """The byte-engine sleeps until the engine has something to say, rings and answers"""
        self.reset()
        self.quiet(r)
        self.fill(e, [WAIT << 13 | 1 << 7 | 3, IN << 13, IN << 13 | 0x40, CTL << 13 | 2 << 4, CTL << 13 | 1 << 4, WAIT << 13 | 2 | 1 << 7, CTL << 13, OUT << 13 | 0x40,
                      IN << 13 | 0x80, CTL << 13 | 1 << 4, HALT],
                  {R.E_DIV_INT: r.randrange(1, 9), R.E_DIV_FRAC: 0, R.E_SHIFT: 0, R.E_CODE: 0, R.E_LANECFG: 0x8, R.E_SSCFG: 0}, [16, 17, 18, 19])
        port = 32 * e
        text = f"""li r7, 256
            li r1, 256
            nop
            out r1, {port + R.E_FLAGS}
            waitev 0x40
            in r2, {port + R.E_STATUS}
            waitev {1 << e}
            in r3, {port + R.E_RXFIFO}
            st r3, [r7]
            waitev 0x10
            li r4, {r.randrange(1 << 16)}
            out r4, {port + R.E_TXFIFO}
            waitev {1 << e}
            in r5, {port + R.E_RXFIFO}
            st r5, [r7+1]
            in r5, {port + R.E_FLAGS}
            st r5, [r7+2]
            halt"""
        self.write(256, 0, 0, 0)
        self.write(0, *assemble(text)[0])
        self.start(0x100 | 1 << e)
        self.b.clock(1500)
        needs = [E(e), "B", "P16", "P17", "P18"]
        self.ask(needs, 256, 3)
        self.state(e, needs)

    def post(self, r):
        """The mailbox both ways, the timer and the line to the host"""
        self.reset()
        self.ask("M", R.glob(R.MBOX_STAT))
        for _ in range(4):
            self.write(R.glob(R.MBOX), r.randrange(1 << 16))
        self.ask("M", R.glob(R.MBOX_STAT))
        text = "li r7, 256\n" + "".join(f"waitev 0x20\nin r1, {R.MBOX}\nst r1, [r7+{k}]\nin r2, {R.MBOX_STAT}\nst r2, [r7+{k + 4}]\nout r1, {R.MBOX}\n" for k in range(4))
        for k, v in enumerate((r.choice([0x0FF0, 0x7FF0, 0x00F0]), 0xFFC0)):
            text += f"li r1, {v}\nout r1, {R.TIMER}\nnop\nnop\nin r2, {R.TIMER}\nst r2, [r7+{k + 8}]\n"
        text += f"waitev 0x80\nin r2, {R.TIMER}\nst r2, [r7+10]\nldi r1, 1\nout r1, {R.HOST_IRQ}\nhalt"
        self.write(0, *assemble(text)[0])
        self.start(0x100)
        self.b.clock(1500)
        self.ask("BM", 256, 11)
        self.ask("BM", R.glob(R.MBOX_STAT), 2)
        for _ in range(4):
            self.ask("BM", R.glob(R.MBOX))

    def sums(self, r, k):
        """A CRC unit as a calculator, fed by the host and by the byte-engine"""
        self.reset()
        for by_host in (1, 0):
            self.write(R.glob(CRC[k]), r.randrange(32) | r.randrange(2) << 5 | r.randrange(2) << 10, *[r.randrange(1 << 16) for _ in range(6)])
            if by_host:
                for _ in range(4):
                    self.write(R.glob(CRC[k] + 7), r.randrange(1 << 16))
            else:
                text = "\n".join(f"li r1, {r.randrange(1 << 16)}\nout r1, {CRC[k] + 7}\nnop\nnop" for _ in range(4))
                self.write(0, *assemble(text + "\nhalt")[0])
                self.start(0x100)
            self.b.clock(400)
            self.ask([C(k)] + ["B"] * (not by_host), R.glob(CRC[k] + 5), 2)


def plan(rounds=4):
    """(name of the check, its arguments), the shortest list that asks everything `rounds` times"""
    yield "keeps", ()
    yield "pins", ()
    yield "post", ()
    for n in range(rounds):
        yield "counts", ()
        for k in (0, 1):
            yield "sums", (k,)
        for a in range(4):
            yield "alone", (a,)
            yield "serves", (a,)
            yield "words", (a,)
            if n < 3:
                yield "slow", (a, n)
                yield "events", (a,)
                yield "loops", (a,)
            for b in range(4):
                if a != b:
                    yield "watch", (a, b)
                    if n < 2:
                        yield "talk", (a, b)


def go(board, log, seed="hurt", rounds=4, share=slice(None)):
    t = Parts(board, log)
    for n, (name, a) in list(enumerate(plan(rounds)))[share]:
        getattr(t, name)(random.Random(f"{seed} {n}"), *a)


def good(wrong):
    """(parts that may be used, parts under suspicion). `wrong`: the sets of needs of all wrong answers.

    Under suspicion is what all wrong answers need. If they have nothing in common, everything that any of them needs is. If an answer that
    needs no part at all was wrong, the host port or a bus is broken, and nothing is good."""
    wrong = [frozenset(w) for w in wrong]
    if frozenset() in wrong:
        return set(), set(PARTS)
    out = set(wrong and (frozenset.intersection(*wrong) or frozenset.union(*wrong)))
    return set(PARTS) - out, out
